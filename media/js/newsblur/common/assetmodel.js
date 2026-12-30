NEWSBLUR.AssetModel = Backbone.Router.extend({

    // assetmodel.js translates the generic actions; service names stay as their brands.
    third_party_sharing_services: {
        "copyurl": gettext("Copy URL"),
        "copytext": gettext("Copy Text"),
        "print": gettext("Print"),
        "facebook": "Facebook",
        "twitter": "X / Twitter",
        "reddit": "Reddit",
        "readitlater": "Pocket",
        "tumblr": "Tumblr",
        "delicious": "Delicious",
        "blogger": "Blogger",
        "pinboard": "Pinboard",
        "raindrop": "Raindrop",
        "whatsapp": "WhatsApp",
        "bluesky": "Bluesky",
        "mastodon": "Mastodon",
        "pinterest": "Pinterest",
        "buffer": "Buffer",
        "diigo": "Diigo",
        "evernote": "Evernote",
        "instapaper": "Instapaper",
        "livejournal": "LiveJournal",
        "flipboard": "Flipboard",
        "lineme": "Line.me",
        "hackernews": "Hacker News",
        "telegram": "Telegram",
        "linkedin": "LinkedIn",
        "readwise": "Readwise",
        "wallabag": "Wallabag"
    },

    initialize: function () {
        this.defaults = {
            classifiers: {
                titles: {},
                title_regex: {},
                texts: {},
                text_regex: {},
                tags: {},
                authors: {},
                author_regex: {},
                feeds: {},
                urls: {},
                url_regex: {},
                prompts: {},
                image_prompts: {}
            }
        };
        this.feeds = new NEWSBLUR.Collections.Feeds();
        this.temp_feeds = new NEWSBLUR.Collections.Feeds();
        this.social_feeds = new NEWSBLUR.Collections.SocialSubscriptions();
        this.folders = new NEWSBLUR.Collections.Folders([]);
        this.favicons = {};
        this.stories = new NEWSBLUR.Collections.Stories();
        this.starred_feeds = new NEWSBLUR.Collections.StarredFeeds();
        this.briefing_section_feeds = new NEWSBLUR.Collections.BriefingSectionFeeds();
        this.searches_feeds = new NEWSBLUR.Collections.SearchesFeeds();
        this.queued_read_stories = {};
        this.pending_unread_requests = {};
        this.queued_realtime_stories = [];
        this.classifiers = {};
        this.friends = {};
        this.profile = {};
        this.user_profile = new NEWSBLUR.Models.User();
        this.social_services = {};
        this.user_profiles = new NEWSBLUR.Collections.Users();
        this.follower_profiles = new NEWSBLUR.Collections.Users();
        this.following_profiles = new NEWSBLUR.Collections.Users();
        this.dashboard_rivers = new NEWSBLUR.Collections.DashboardRivers();
        this.starred_stories = [];
        this.starred_count = 0;
        this.folder_icons = {};
        this.feed_icons = {};
        this.folder_auto_mark_read = {};
        this.playback_state = null;
        this.team_folders = null;
        this.team_sites = {};
        this.team_site_modes = null;
        this.team_site_readers = {};
        this.team_site_receivers = {};
        // assetmodel.js: Reading together state from the feed list and realtime updates (apps/team).
        this.team_saved = null;
        this.team_presence = {};
        this.team_presence_hidden = false;
        this.team_away_since = null;
        this.team_away_hours = 8;
        this.team_notices_unread = 0;
        // assetmodel.js: Coverage and schedules state from the feed list and realtime updates (apps/team).
        this.team_handoffs = {};
        this.team_time_off = [];
        // assetmodel.js: the usernames of readers of team stories who have left the team, by user id as a string, as
        // story lists name them (take_team_former_readers).
        this.team_former_readers = {};
        this.flags = {
            'favicons_fetching': false,
            'has_chosen_feeds': false
        };

        this.ajax = {};
        this.ajax['rapid'] = $.manageAjax.create('rapid', { queue: false });
        this.ajax['queue'] = $.manageAjax.create('queue', { queue: true });
        this.ajax['queue_clear'] = $.manageAjax.create('queue_clear', { queue: 'clear' });
        this.ajax['feed'] = $.manageAjax.create('feed', {
            queue: 'clear', abortOld: true,
            domCompleteTrigger: true
        });
        this.ajax['feed_page'] = $.manageAjax.create('feed_page', {
            queue: 'clear', abortOld: true,
            abortIsNoSuccess: false,
            domCompleteTrigger: true
        });
        this.ajax['statistics'] = $.manageAjax.create('statistics', { queue: 'clear', abortOld: true });
        this.ajax['interactions'] = $.manageAjax.create('interactions', { queue: 'clear', abortOld: true });
        this.ajax['dashboard'] = $.manageAjax.create('dashboard', { queue: false });
        $.ajaxSettings.traditional = true;
    },

    make_request: function (url, data, callback, error_callback, options) {
        var self = this;
        var options = $.extend({
            'ajax_group': 'queue',
            'traditional': true,
            'domSuccessTrigger': true,
            'preventDoubleRequests': false,
            'timeout': 15000,
            'retry': true
        }, options);
        var request_type = options.request_type || 'POST';
        var clear_queue = false;
        function may_retry() {
            return $.isFunction(options.retry) ? options.retry() : options.retry;
        }

        if (options['ajax_group'] == 'feed') {
            clear_queue = true;
        }
        if (options['ajax_group'] == 'statistics') {
            clear_queue = true;
        }
        if (options['ajax_group'] == 'interactions') {
            clear_queue = true;
        }

        if (clear_queue) {
            this.ajax[options['ajax_group']].clear(true);
        }
        if (request_type == 'GET') {
            var params = data && $.toJSON(data);
            if (params && params.length > 2000) {
                request_type = 'POST';
            }
        }

        var ajax_options = {
            url: url,
            type: request_type,
            cache: false,
            cacheResponse: false,
            beforeSend: function () {
                // NEWSBLUR.log(['beforeSend', options]);
                $.isFunction(options['beforeSend']) && options['beforeSend']();
                return true;
            },
            success: function (o) {
                // NEWSBLUR.log(['make_request 1', o]);

                var lost_authentication = o && self.check_authentication_lost(o);
                if (lost_authentication) {
                    if (may_retry()) {
                        console.log(['Retrying due to lost auth cookie', o]);
                        options.retry = false;
                        self.make_request(url, data, callback, error_callback, options);
                    } else {
                        console.log(['Woah! Lost auth cookie, letting user know...']);
                        if (options.on_abandon) options.on_abandon();
                        // NEWSBLUR.reader.show_authentication_lost();
                    }
                    return;
                }

                if (o && o.code < 0 && error_callback) {
                    error_callback(o, data);
                } else if ($.isFunction(callback)) {
                    callback(o, data);
                }

            },
            error: function (e, textStatus, errorThrown) {
                if (errorThrown == 'abort') {
                    if (options.on_abandon) options.on_abandon();
                    return;
                }
                // assetmodel.js: add_url can carry credentials in the address or the sign-in field.
                var adding_feed = url === '/reader/add_url/';
                if (adding_feed) {
                    NEWSBLUR.log(['AJAX Error', url, e.status, textStatus]);
                } else {
                    NEWSBLUR.log(['AJAX Error', e, e.status, textStatus, errorThrown,
                        !!error_callback, error_callback, $.isFunction(callback)]);
                }

                if (may_retry() && !NEWSBLUR.Globals.debug) {
                    NEWSBLUR.log(['Retrying...', url, adding_feed ? null : data, !!callback, !!error_callback, options]);
                    options.retry = false;
                    self.make_request(url, data, callback, error_callback, options);
                    return;
                }
                if (errorThrown == "timeout") textStatus = "NewsBlur timed out trying<br />to connect. Just try again.";
                if (error_callback && _.isFunction(error_callback)) {
                    error_callback(e, data, textStatus, errorThrown);
                } else if ($.isFunction(callback)) {
                    var message = "Please create an account. Not much<br />to do without an account.";
                    if (NEWSBLUR.Globals.is_authenticated) {
                        message = "Sorry, there was an unhandled error.";
                    }
                    callback({ 'message': message, status_code: e.status }, data);
                }
            }
        };

        // Handle JSON body requests
        if (options.request_body_type === 'json') {
            ajax_options.data = JSON.stringify(data);
            ajax_options.contentType = 'application/json';
        } else {
            ajax_options.data = data;
        }

        this.ajax[options['ajax_group']].add(_.extend(ajax_options, options));

    },

    // assetmodel.js: reader.js reset_feed calls this as a feed or folder opens. Every page after a feed's
    // first, and every page of a river, starred or read list, loads one at a time in the feed_page group,
    // whose 'clear' queue only drops requests that haven't started. Aborting the one in flight too means
    // its stories never join the new list (make_request ignores aborts) and the new first page starts now.
    cancel_story_pages: function () {
        this.ajax['feed_page'].clear(true);
    },

    // assetmodel.js: the theme in effect right now: light, sepia, gray or dark. Auto follows the system
    // between the reader's last light pick (light or sepia) and last dark pick (dark or gray), which
    // reader.js switch_theme keeps in theme_light and theme_dark. templates/reader/dashboard.xhtml
    // resolves the same way before first paint.
    theme: function () {
        var theme = this.preference('theme');
        var is_auto = theme == 'auto';

        if (is_auto) {
            // assetmodel.js: on unauthenticated pages (welcome/demo), honor the 6-hour theme_toggle.js
            // override in localStorage so reader.load_theme() does not clobber a visitor's toggle back
            // to OS dark mode (and keep welcome variant previews light by default).
            if (!NEWSBLUR.Globals.is_authenticated) {
                try {
                    var raw = localStorage.getItem('newsblur:theme');
                    if (raw) {
                        var obj = JSON.parse(raw);
                        if (obj && (obj.theme == 'light' || obj.theme == 'dark') && obj.ts && (Date.now() - obj.ts < 6 * 60 * 60 * 1000)) {
                            return obj.theme;
                        }
                    }
                } catch (e) {}
                if (document.body && document.body.classList.contains('NB-welcome-v')) {
                    return 'light';
                }
            }
            if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
                theme = this.preference('theme_dark') == 'gray' ? "gray" : "dark";
            } else {
                theme = this.preference('theme_light') == 'sepia' ? "sepia" : "light";
            }
        }

        return theme;
    },

    // assetmodel.js: gray is a dark theme and sepia a light one, for code that only needs to know
    // which side to draw for.
    is_dark_theme: function () {
        var theme = this.theme();
        return theme == 'dark' || theme == 'gray';
    },

    queue_read_time: function (story_hash, read_time_seconds) {
        // Queue read time to be sent with the next mark-as-read API call
        if (!('read_times' in this.queued_read_stories)) {
            this.queued_read_stories['read_times'] = {};
        }
        // Accumulate read time in case the same story is queued multiple times
        if (story_hash in this.queued_read_stories['read_times']) {
            this.queued_read_stories['read_times'][story_hash] += read_time_seconds;
        } else {
            this.queued_read_stories['read_times'][story_hash] = read_time_seconds;
        }
    },

    flush_read_times: function () {
        // Send any queued read times to the server immediately (e.g., when switching feeds)
        var self = this;
        if (!NEWSBLUR.Globals.is_authenticated) return;
        if (!this.queued_read_stories['read_times'] ||
            _.isEmpty(this.queued_read_stories['read_times'])) return;

        var data = {
            read_times: JSON.stringify(this.queued_read_stories['read_times'])
        };

        // Clear read_times before sending to avoid duplicates
        var read_times_to_send = this.queued_read_stories['read_times'];
        this.queued_read_stories['read_times'] = {};

        this.make_request('/reader/mark_story_hashes_as_read', data, null, function () {
            // On error, restore queued read times to retry later
            if (!self.queued_read_stories['read_times']) {
                self.queued_read_stories['read_times'] = {};
            }
            _.extend(self.queued_read_stories['read_times'], read_times_to_send);
        });
    },

    mark_story_hash_as_read: function (story, callback, error_callback, data) {
        var self = this;

        if (!story.get('read_status')) {
            delete this.pending_unread_requests[story.get('story_hash')];
            NEWSBLUR.reader.apply_story_read_status(story.get('story_hash'), 1);
            story.set('read_status', 1);

            if (NEWSBLUR.Globals.is_authenticated) {
                if (!('hashes' in this.queued_read_stories)) { this.queued_read_stories['hashes'] = []; }
                this.queued_read_stories['hashes'].push(story.get('story_hash'));
                // NEWSBLUR.log(['Marking Read', this.queued_read_stories, story.id]);

                data = _.extend({
                    story_hash: this.queued_read_stories['hashes']
                }, data);

                // Include read times for trending feeds feature
                if (this.queued_read_stories['read_times'] &&
                    !_.isEmpty(this.queued_read_stories['read_times'])) {
                    data.read_times = JSON.stringify(this.queued_read_stories['read_times']);
                }

                var original_hash = story.get('story_hash');
                var original_hashes = data.story_hash;
                this.make_request('/reader/mark_story_hashes_as_read', data, function (resp) {
                    // assetmodel.js: Mark cluster member stories as read on the client
                    if (resp && resp.story_hashes) {
                        var extra_hashes = _.difference(resp.story_hashes, original_hashes);
                        if (!self._cluster_read_hashes) self._cluster_read_hashes = {};
                        var cluster_feed_decrements = {};
                        _.each(extra_hashes, function (hash) {
                            var cluster_story = self.stories.get_by_story_hash(hash);
                            if (cluster_story && !cluster_story.get('read_status')) {
                                cluster_story.set('read_status', 1);
                                self.stories.sync_briefing_read_status(hash, 1);
                                self.stories.update_read_count(cluster_story, {});
                            }
                            // assetmodel.js: Track cluster feed_ids for count
                            // adjustment and pubsub suppression
                            var feed_id = parseInt(hash.split(':')[0], 10);
                            if (!cluster_feed_decrements[feed_id]) {
                                cluster_feed_decrements[feed_id] = 0;
                            }
                            if (!cluster_story && !self._cluster_read_hashes[hash]) {
                                cluster_feed_decrements[feed_id] += 1;
                                self._cluster_read_hashes[hash] = true;
                            }
                        });
                        // assetmodel.js: For cluster stories not in the collection,
                        // directly decrement the feed's neutral count
                        _.each(cluster_feed_decrements, function (count, feed_id) {
                            if (count <= 0) return;
                            var feed = self.feeds.get(parseInt(feed_id, 10));
                            if (feed) {
                                feed.set('nt', Math.max(0, feed.get('nt') - count), {instant: true});
                            }
                        });
                        // assetmodel.js: Suppress pubsub-triggered feed_unread_count
                        // for cluster feeds to prevent overriding the local decrement
                        var cluster_feed_ids = _.map(_.keys(cluster_feed_decrements), function (id) {
                            return parseInt(id, 10);
                        });
                        if (cluster_feed_ids.length) {
                            self.cluster_read_feed_ids = _.union(
                                self.cluster_read_feed_ids || [], cluster_feed_ids
                            );
                            clearTimeout(self.cluster_read_timeout);
                            self.cluster_read_timeout = setTimeout(function () {
                                self.cluster_read_feed_ids = [];
                                self._cluster_read_hashes = {};
                            }, 5000);
                        }
                        // Update cluster_stories metadata on representative story
                        var rep_story = self.stories.get_by_story_hash(original_hash);
                        if (rep_story && rep_story.get('cluster_stories')) {
                            var extra_set = {};
                            _.each(extra_hashes, function (h) { extra_set[h] = true; });
                            var cluster_stories = rep_story.get('cluster_stories');
                            _.each(cluster_stories, function (cs) {
                                if (extra_set[cs.story_hash]) {
                                    cs.read_status = 1;
                                }
                            });
                        }
                    }
                    if (callback) callback(resp);
                }, error_callback, {
                    'ajax_group': 'queue_clear',
                    'beforeSend': function () {
                        self.queued_read_stories = {};
                    }
                });
            }
        }
    },

    mark_social_story_as_read: function (story, social_feed, callback) {
        var self = this;
        var feed_id = story.get('story_feed_id');
        var social_user_id = social_feed && social_feed.get('user_id');
        if (!social_user_id) {
            social_user_id = story.get('friend_user_ids')[0];
        }
        if (!social_user_id) {
            social_user_id = story.get('public_user_ids')[0];
        }
        var read = story.get('read_status');

        if (!story.get('read_status')) {
            story.set('read_status', 1);

            if (NEWSBLUR.Globals.is_authenticated) {
                if (!(social_user_id in this.queued_read_stories)) {
                    this.queued_read_stories[social_user_id] = {};
                }
                if (!(feed_id in this.queued_read_stories[social_user_id])) {
                    this.queued_read_stories[social_user_id][feed_id] = [];
                }
                this.queued_read_stories[social_user_id][feed_id].push(story.id);
                // NEWSBLUR.log(['Marking Read', this.queued_read_stories, story.id]);

                this.make_request('/reader/mark_social_stories_as_read', {
                    users_feeds_stories: $.toJSON(this.queued_read_stories)
                }, null, null, {
                    'ajax_group': 'queue_clear',
                    'beforeSend': function () {
                        self.queued_read_stories = {};
                    }
                });
            }
        }

        $.isFunction(callback) && callback(read);
    },

    individual_read_context: function (data, source, requested_filter) {
        // assetmodel.js: Older responses omit this field. Only an explicit All request has known read rules there.
        if (data.read_context === undefined) return requested_filter === 'all' ? source : null;
        return data.read_context === source ? source : null;
    },

    story_read_context: function (story, fallback) {
        // assetmodel.js: Keep a displayed story's original filter until its replacement page actually loads.
        if (story && story.get('loaded_read_context') !== undefined) return story.get('loaded_read_context');
        if (story && story.collection && 'read_context' in story.collection) return story.collection.read_context;
        if (fallback !== undefined) return fallback;
        var reader = NEWSBLUR.reader, flags = reader.flags, source = String(reader.active_feed || '');
        if (flags.starred_view || flags.briefing_view || flags.trending_view || flags.timeless_view) return 'explicit';
        if (source === 'read' || source === 'river:blurblogs' || source === 'river:global') return null;
        if (/^social:[1-9]\d*$/.test(source)) return this.view_setting(source, 'read_filter') === 'all' ? source : null;
        if (flags.social_view) return null;
        var single_feed = /^\d+$/.test(source);
        if (!single_feed && !flags.river_view) return null;
        var filter = this.view_setting(reader.active_feed, 'read_filter');
        if (flags.classifier_filter) {
            filter = NEWSBLUR.classifier_filter_utils.read_filter_for_matching_view(filter, flags.classifier_filter);
        }
        if (single_feed) return filter === 'all' ? 'single_feed' : null;
        if (filter === 'starred') return flags.search ? null : 'explicit';
        return 'feed';
    },

    verify_story_read_status: function (hash, request, callback, initial_contexts) {
        var self = this;
        function contexts() {
            var present = NEWSBLUR.reader.story_read_contexts([hash], request.passive)[hash] || {};
            if (request.context) present[request.context] = 0;
            return _.keys(present);
        }
        function verify(wanted, results) {
            var remaining = wanted.length;
            if (!remaining) return callback(results);
            request.dirty = false;
            _.each(wanted, function (context) {
                function received(data) {
                    if (self.pending_unread_requests[hash] !== request) return;
                    var valid = data && data.story_hash === hash && (data.read_status === 0 || data.read_status === 1);
                    results[context] = valid ? data.read_status : null;
                    if (--remaining) return;
                    var present = contexts();
                    if (request.dirty) return verify(present, {});
                    // assetmodel.js: Navigation can introduce a new source for this hash while the GETs are in flight.
                    var added = _.difference(present, _.keys(results));
                    if (added.length) return verify(added, results);
                    callback(results);
                }
                var data = { story_hash: hash, read_context: context };
                self.make_request('/reader/story_read_status', data, received, received, {
                    request_type: 'GET', ajax_group: 'rapid', retry: false, on_abandon: received
                });
            });
        }
        verify(initial_contexts || contexts(), {});
    },

    mark_story_as_unread: function (story, callback, restore_read) {
        var story_hash = story.get('story_hash');

        if (NEWSBLUR.Globals.is_authenticated) {
            // assetmodel.js: A later read or unread action supersedes this request, even across a story list reset.
            var pending = this.pending_unread_requests;
            var context = this.story_read_context(story);
            var request = { confirmed_read: null, context: context };
            var self = this;
            pending[story_hash] = request;
            function is_current() {
                return pending[story_hash] === request;
            }
            function finish(read, error, statuses) {
                if (!is_current()) return;
                delete pending[story_hash];
                if (read || statuses) restore_read(error, statuses, read, context);
            }
            function accept() {
                settle(0);
            }
            function reject(error) {
                settle(1, error);
            }
            function settle(read, error) {
                if (!is_current()) return;
                if (!request.ambiguous && (request.confirmed_read === null || request.confirmed_read === read)) {
                    finish(read, error);
                    return;
                }
                self.verify_story_read_status(story_hash, request, function (statuses) {
                    finish(read, error, statuses);
                });
            }
            function abandon() {
                finish(request.confirmed_read === 1 ? 1 : 0);
            }
            this.make_request('/reader/mark_story_hash_as_unread', {
                story_hash: story_hash,
                story_id: story.id,
                feed_id: story.get('story_feed_id')
            }, accept, reject, { retry: is_current, on_abandon: abandon });
        }

        $.isFunction(callback) && callback();
    },

    mark_stories_as_unread: function (days, feed_id, folder, callback, error_callback) {
        var data = { days: days };
        if (feed_id) data.feed_id = feed_id;
        if (folder) data.folder = folder;
        this.make_request('/reader/mark_stories_as_unread', data, callback, error_callback);
    },

    mark_story_as_starred: function (story_id, callback) {
        var self = this;
        var story = this.get_story(story_id);
        var selected = this.starred_feeds.selected();

        var pre_callback = function (data) {
            if (data.starred_counts) {
                self.starred_feeds.reset(data.starred_counts, { parse: true });
                var feed = self.get_feed(story.get('story_feed_id'));
                if (feed && feed.views) _.invoke(feed.views, 'render');
            }

            if (selected && self.starred_feeds.get(selected)) {
                self.starred_feeds.get(selected).set('selected', true);
            }

            if (data.team_saved) {
                self.team_saved = data.team_saved;
                self.feeds.trigger('team:saved_changed');
            }
            if (callback) callback(data);
        };

        this.make_request('/reader/mark_story_hash_as_starred', {
            story_hash: story.get('story_hash'),
            user_tags: story.get('user_tags'),
            highlights: story.get('highlights'),
            user_notes: story.get('user_notes')
        }, pre_callback);
    },

    mark_story_as_unstarred: function (story_id, callback) {
        var self = this;
        var story = this.get_story(story_id);
        var selected = this.starred_feeds.selected();

        var pre_callback = function (data) {
            if (data.starred_counts) {
                self.starred_feeds.reset(data.starred_counts, { parse: true, update: true });
                var feed = self.get_feed(story.get('story_feed_id'));
                if (feed && feed.views) _.invoke(feed.views, 'render');
            }

            if (selected && self.starred_feeds.get(selected)) {
                self.starred_feeds.get(selected).set('selected', true);
            }

            if (data.team_saved) {
                self.team_saved = data.team_saved;
                self.feeds.trigger('team:saved_changed');
            }
            if (callback) callback(data);
        };

        this.make_request('/reader/mark_story_hash_as_unstarred', {
            story_hash: story.get('story_hash')
        }, pre_callback);
    },

    update_starred_counts: function (callback) {
        var pre_callback = _.bind(function (data) {
            this.starred_feeds.reset(data.starred_counts, { parse: true, update: true });
            this.starred_count = data.starred_count;
            if (data.team_saved) {
                this.team_saved = data.team_saved;
                this.feeds.trigger('team:saved_changed');
            }

            if (callback) callback(data);
        }, this);

        this.make_request('/reader/starred_counts', {}, pre_callback, pre_callback, { request_type: 'GET' });
    },

    rename_starred_tag: function (old_tag_name, new_tag_name, callback, error_callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/rename_starred_tag', {
                'old_tag_name': old_tag_name,
                'new_tag_name': new_tag_name
            }, callback, error_callback);
        } else {
            if ($.isFunction(callback)) callback({ code: -1, message: gettext('Not authenticated') });
        }
    },

    delete_starred_tag: function (tag_name, callback, error_callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/delete_starred_tag', {
                'tag_name': tag_name
            }, callback, error_callback);
        } else {
            if ($.isFunction(callback)) callback({ code: -1, message: gettext('Not authenticated') });
        }
    },

    mark_feed_as_read: function (feed_id, cutoff_timestamp, direction, options, callback) {
        var self = this;
        var feed_ids = _.isArray(feed_id)
            ? _.select(feed_id, function (f) { return f; })
            : [feed_id];

        this.stories.each(function (story) {
            if (!_.contains(feed_ids, story.get('story_feed_id'))) return;
            if (direction == "older" &&
                cutoff_timestamp &&
                story.get('story_timestamp') > cutoff_timestamp) {
                return;
            } else if (direction == "newer" &&
                cutoff_timestamp &&
                story.get('story_timestamp') < cutoff_timestamp) {
                return;
            }
            if (!story.get('read_status')) {
                story.set('read_status', true);
                var score = story.score();
                var feed = self.get_feed(story.get('story_feed_id'));
                if (!feed) return;
                if (score > 0) {
                    feed.set('ps', feed.get('ps') - 1);
                } else if (score == 0) {
                    feed.set('nt', feed.get('nt') - 1);
                } else if (score < 0) {
                    feed.set('ng', feed.get('ng') - 1);
                }
            }
        });

        if (!cutoff_timestamp) {
            _.each(feed_ids, function (feed_id) {
                var feed = self.get_feed(feed_id);
                if (!feed) return;

                feed.set({ 'ps': 0, 'nt': 0, 'ng': 0 });
            });
        }

        // assetmodel.js: the request names a direction only when the mark has one, 'older' or 'newer'. jQuery leaves
        // an undefined value out of a request but sends a null as an empty one, and callers pass either for none.
        var params = {
            feed_id: feed_ids,
            cutoff_timestamp: cutoff_timestamp
        };
        if (direction) params.direction = direction;
        options = $.extend(params, options);

        this.make_request('/reader/mark_feed_as_read', options, callback);
    },

    mark_story_as_shared: function (params, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            var story = this.get_story(params.story_id);
            story.set(data.story);
            callback(data);
        }, this);

        if (NEWSBLUR.Globals.is_authenticated) {
            var request_data = {
                story_id: params.story_id,
                feed_id: params.story_feed_id,
                comments: params.comments,
                source_user_id: params.source_user_id,
                relative_user_id: params.relative_user_id,
                post_to_services: params.post_to_services
            };
            // assetmodel.js: Send quote explicitly (including "" to clear) when provided.
            if (params.quote !== undefined) {
                request_data.quote = params.quote;
            }
            this.make_request('/social/share_story', request_data, pre_callback, error_callback);
        } else {
            error_callback();
        }
    },

    mark_story_as_unshared: function (params, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            var story = this.get_story(params.story_id);
            story.set(data.story);
            callback(data);
        }, this);

        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/social/unshare_story', {
                story_id: params.story_id,
                feed_id: params.story_feed_id,
                relative_user_id: params.relative_user_id
            }, pre_callback, error_callback);
        } else {
            error_callback();
        }
    },

    save_comment_reply: function (story_id, story_feed_id, comment_user_id, reply_comments, reply_id, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            callback(data);
        }, this);

        this.make_request('/social/save_comment_reply', {
            story_id: story_id,
            story_feed_id: story_feed_id,
            comment_user_id: comment_user_id,
            reply_comments: reply_comments,
            reply_id: reply_id
        }, pre_callback, error_callback);
    },

    delete_comment_reply: function (story_id, story_feed_id, comment_user_id, reply_id, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            callback(data);
        }, this);

        this.make_request('/social/remove_comment_reply', {
            story_id: story_id,
            story_feed_id: story_feed_id,
            comment_user_id: comment_user_id,
            reply_id: reply_id
        }, pre_callback, error_callback);
    },

    like_comment: function (story_id, story_feed_id, comment_user_id, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            callback && callback(data);
        }, this);

        this.make_request('/social/like_comment', {
            story_id: story_id,
            story_feed_id: story_feed_id,
            comment_user_id: comment_user_id
        }, pre_callback, error_callback);
    },

    remove_like_comment: function (story_id, story_feed_id, comment_user_id, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            callback && callback(data);
        }, this);

        this.make_request('/social/remove_like_comment', {
            story_id: story_id,
            story_feed_id: story_feed_id,
            comment_user_id: comment_user_id
        }, pre_callback, error_callback);
    },

    add_user_profiles: function (user_profiles) {
        var profiles = _.reject(user_profiles, _.bind(function (profile) {
            return profile.id in this.user_profiles._byId;
        }, this));
        this.user_profiles.add(profiles);
    },

    // assetmodel.js: views/feed_list_view.js asks with from_cache on page load, which draws the
    // feed list from the copy kept by common/feed_list_cache.js before the server answers. When
    // the server's list draws the same (feed_list_cache.js structure_signature), its data merges
    // in without redrawing, and the unread counts arrive from refresh_feeds, which the cached
    // draw already started. A different list redraws as before.
    load_feeds: function (callback, error_callback, options) {
        var self = this;
        options = options || {};
        var cache = NEWSBLUR.feed_list_cache;
        var user_id = NEWSBLUR.Globals.is_authenticated && NEWSBLUR.Globals.user_id;
        var cached = options.from_cache && cache && cache.read(user_id);

        // The selected feed, taken before a response's feeds (each parsed as unselected) merge in.
        var selected = this.feeds.selected();

        var apply_subscriptions = function (subscriptions) {
            self.flags['favicons_fetching'] = self.feeds.any(function (feed) { return feed.get('favicons_fetching'); });

            // assetmodel.js: before the folders, since models/folders.js sorts the team's folder first.
            self.set_team_folders(subscriptions);
            self.take_team_view_settings(subscriptions);
            self.folders.reset(_.compact(subscriptions.folders), { parse: true });
            self.starred_count = subscriptions.starred_count;
            self.starred_feeds.reset(subscriptions.starred_counts, { parse: true });
            self.social_feeds.reset(subscriptions.social_feeds, { parse: true });
            self.user_profile.set(subscriptions.social_profile);
            self.searches_feeds.reset(subscriptions.saved_searches, { parse: true });
            self.social_services = subscriptions.social_services;
            self.dashboard_rivers.reset(subscriptions.dashboard_rivers);
            self.folder_icons = subscriptions.folder_icons || {};
            self.feed_icons = subscriptions.feed_icons || {};
            self.folder_auto_mark_read = subscriptions.folder_auto_mark_read || {};
            self.playback_state = subscriptions.playback_state || null;

            if (selected && self.feeds.get(selected)) {
                self.feeds.get(selected).set('selected', true);
            }
            if (!_.isEqual(self.favicons, {})) {
                self.feeds.each(function (feed) {
                    if (self.favicons[feed.id]) {
                        feed.set('favicon', self.favicons[feed.id]);
                    }
                });
            }

            self.flags['has_chosen_feeds'] = self.feeds.has_chosen_feeds();

            self.feeds.trigger('reset');
        };

        // The server's list draws the same as the cached one, so only the models catch up, and a
        // row whose own data changed (a feed now fetched, a new favicon) redraws itself. Unread
        // counts and the selected feed stay as they are: refresh_feeds may already have brought
        // newer counts, and parsing either collection would mark every feed unselected. The saved
        // and search sections redraw on their own, cheaply.
        var merge_subscriptions = function (subscriptions) {
            self.feeds.set(cache.without_counts(subscriptions.feeds), { remove: false });
            self.social_feeds.set(cache.without_counts(subscriptions.social_feeds), { remove: false });
            self.starred_count = subscriptions.starred_count;
            self.starred_feeds.reset(subscriptions.starred_counts, { parse: true });
            self.searches_feeds.reset(subscriptions.saved_searches, { parse: true });
            self.user_profile.set(subscriptions.social_profile);
            self.social_services = subscriptions.social_services;
            self.folder_auto_mark_read = subscriptions.folder_auto_mark_read || {};
            self.playback_state = subscriptions.playback_state || null;
            self.set_team_folders(subscriptions);
            self.take_team_view_settings(subscriptions);
            self.flags['has_chosen_feeds'] = self.feeds.has_chosen_feeds();
            NEWSBLUR.reader.update_starred_count();
        };

        var loaded = function (subscriptions) {
            self.feed_list_subscriptions = subscriptions;
            self.feed_list_saved_counts = null;
            if (cache) {
                cache.clear(user_id);
                self.feed_list_uncacheable = !cache.write(user_id, subscriptions);
            }
            if (!cached) {
                apply_subscriptions(subscriptions);
            } else if (cache.structure_signature(cached) === cache.structure_signature(subscriptions)) {
                merge_subscriptions(subscriptions);
            } else {
                // The list changed since it was cached, so it redraws once the way it always has,
                // without repeating what the cached draw already did on page load.
                selected = self.feeds.selected();
                self.feeds.set(self.feeds.parse(subscriptions), { silent: true });
                self.flags['feed_list_refreshed_from_cache'] = true;
                try {
                    apply_subscriptions(subscriptions);
                } finally {
                    self.flags['feed_list_refreshed_from_cache'] = false;
                }
            }
            self.feeds.trigger('loaded_from_server');
            callback && callback();
        };

        if (!cached) {
            this.feeds.fetch({
                success: function (feeds, subscriptions) {
                    loaded(subscriptions);
                },
                error: error_callback
            });
            return;
        }

        // views/feed_list_view.js asks while reader.js init is still running, before the reader
        // binds its own feed list handlers (the intelligence filter, dashboard rivers), so the
        // cached list draws once init returns, as a server's answer always has.
        _.defer(function () {
            self.feed_list_subscriptions = cached;
            self.feeds.set(cached, { parse: true, silent: true });
            self.flags['feed_list_from_cache'] = true;
            try {
                apply_subscriptions(cached);
            } finally {
                self.flags['feed_list_from_cache'] = false;
            }
        });
        // Requested directly rather than with feeds.fetch, which would merge the server's stored
        // counts over newer ones, and alongside refresh_feeds rather than queued ahead of it.
        // A failed refresh leaves the cached list up instead of the feed list's load error and
        // tries again a little later. Its first failure triggers refresh_failed, so reader.js
        // restores the Listen player, which waits for this answer, from its own request.
        var retry_delays = [5000, 30000];
        var refresh_failed = false;
        var request_feeds = function () {
            self.make_request('/reader/feeds', { 'v': 2, 'update_counts': false }, loaded, function (error) {
                NEWSBLUR.log(['Feed list refresh failed, keeping the cached list', error]);
                if (!refresh_failed) {
                    refresh_failed = true;
                    self.feeds.trigger('refresh_failed');
                }
                var delay = retry_delays.shift();
                if (delay) _.delay(request_feeds, delay);
            }, {
                request_type: 'GET',
                ajax_group: 'rapid',
                timeout: 60000
            });
        };
        request_feeds();
    },

    // assetmodel.js: writes the unread counts on screen into the cached feed list as the page
    // hides, so the next page load starts from them (common/feed_list_cache.js). Hiding happens
    // on every tab switch, and twice as a tab closes, so the list is only written again once a
    // count has changed, and never again once storage has refused it for its size.
    save_feed_list_counts: function () {
        var cache = NEWSBLUR.feed_list_cache;
        var user_id = NEWSBLUR.Globals.is_authenticated && NEWSBLUR.Globals.user_id;
        if (!cache || !user_id || !this.feed_list_subscriptions || this.feed_list_uncacheable) return;
        var counts = {};
        var add_counts = function (feed) {
            counts[feed.id] = { ps: feed.get('ps'), nt: feed.get('nt'), ng: feed.get('ng') };
        };
        this.feeds.each(add_counts);
        this.social_feeds.each(add_counts);
        var signature = JSON.stringify(counts);
        if (signature === this.feed_list_saved_counts) return;
        this.feed_list_subscriptions = cache.with_counts(this.feed_list_subscriptions, counts);
        this.feed_list_uncacheable = !cache.write(user_id, this.feed_list_subscriptions);
        this.feed_list_saved_counts = signature;
    },

    load_feed_favicons: function (callback, loaded_once, load_all) {
        var pre_callback = _.bind(function (favicons) {
            this.favicons = favicons;
            if (!_.isEqual(this.feeds, {})) {
                this.feeds.each(function (feed) {
                    if (favicons[feed.id]) {
                        feed.set('favicon', favicons[feed.id]);
                    }
                });
            }
            callback();
        }, this);
        var data = {
            load_all: load_all
        };
        if (loaded_once) {
            data['feed_ids'] = _.compact(this.feeds.map(function (feed) {
                return !feed.get('favicon') && feed.id;
            }));
        }
        this.make_request('/reader/favicons', data, pre_callback, pre_callback, { request_type: 'GET' });
    },

    fetch_trending_feeds: function (days, limit, callback, error_callback) {
        this.make_request('/reader/trending_feeds', {
            days: days || 7,
            limit: limit || 50
        }, callback, error_callback, { request_type: 'GET' });
    },

    load_feed: function (feed_id, page, first_load, callback, error_callback) {
        var self = this;

        this.feed_id = feed_id;
        var feed = this.feeds.get(feed_id);

        if (feed_id && feed) {
            var cf = NEWSBLUR.reader.flags.classifier_filter;
            var filter = NEWSBLUR.classifier_filter_utils.read_filter_for_matching_view(
                this.view_setting(feed_id, 'read_filter'), cf
            );
            var order = this.view_setting(feed_id, 'order');
            var relevance = this.relevance_page_request(feed_id, order, page <= 1, this.stories);
            var pre_callback = function (data) {
                var context = self.individual_read_context(data, 'single_feed', filter);
                return self.load_feed_precallback(data, feed_id, callback, first_load, context, relevance && relevance.state);
            };
            var params = {
                page: page,
                feed_address: feed.get('feed_address'),
                order: order,
                read_filter: filter,
                date_filter_start: NEWSBLUR.reader.flags.date_filter_start,
                date_filter_end: NEWSBLUR.reader.flags.date_filter_end,
                query: NEWSBLUR.reader.flags.search,
                classifier_filter_type: cf ? cf.type : null,
                classifier_filter_value: cf ? cf.value : null,
                classifier_filter_scope: cf ? cf.scope : null,
                include_hidden: true
            };
            if (page <= 1 && this.team_root && this.team_root()) {
                var site_mode = this.team_site_mode(feed_id);
                params.team_place = (site_mode && site_mode !== 'personal') ? ('feed:' + feed_id) : 'none';
            }
            if (relevance && page <= 1) relevance.state.list = { url: '/reader/feed/' + feed_id, params: _.clone(params) };
            this.make_request('/reader/feed/' + feed_id,
                _.extend(params, relevance && relevance.params), pre_callback,
                this.relevance_error(relevance, pre_callback, error_callback),
                {
                    'ajax_group': (page > 1 ? 'feed_page' : 'feed'),
                    'request_type': 'GET'
                }
            );
        }
    },

    load_feed_precallback: function (data, feed_id, callback, first_load, read_context, relevance_state) {
        var self = this;

        if (data.dupe_feed_id && this.feed_id == data.dupe_feed_id) {
            feed_id = data.dupe_feed_id;
        }
        if (feed_id == this.feed_id) {
            if (read_context !== undefined) {
                _.each(data.stories, function (story) { story.loaded_read_context = read_context; });
            }
            var first_answer = !!relevance_state && !relevance_state.answered;
            var relevance = relevance_state && this.take_relevance_answer(this.stories, data, relevance_state);
            if (data.feeds) {
                var river = _.any(['river:', 'social:', 'trending:', 'timeless:'], function (prefix) {
                    return _.isString(feed_id) && _.string.startsWith(feed_id, prefix);
                });
                if (river) _.each(data.feeds, function (feed) { feed.temp = true; });
                this.feeds.add(data.feeds);
            }
            if (data.classifiers) {
                if (_.string.include(feed_id, ':')) { // is_river or is_social
                    _.extend(this.classifiers, data.classifiers);
                } else if (first_load || !this.classifiers[feed_id]) {
                    this.classifiers[feed_id] = _.extend({}, this.defaults['classifiers'], data.classifiers);
                }
            }

            if (data.user_profiles) {
                var profiles = _.reject(data.user_profiles, _.bind(function (profile) {
                    return profile.id in this.user_profiles._byId;
                }, this));
                this.user_profiles.add(profiles);
            }
            this.take_team_former_readers(data);

            if (data.updated) {
                var feed = this.get_feed(feed_id);
                feed.set('updated', data.updated);
            }

            if (data.stories && first_load) {
                // console.log(['first load river', data.stories.length, ' stories']);
                this.feed_tags = data.feed_tags || {};
                this.feed_authors = data.feed_authors || {};
                this.active_feed = this.get_feed(feed_id);
                if (this.active_feed) {
                    var feed_updates = {
                        feed_title: data.feed_title || this.active_feed.get('feed_title'),
                        updated: data.updated || this.active_feed.get('updated'),
                        feed_address: data.feed_address || this.active_feed.get('feed_address')
                    };
                    if ('not_yet_fetched' in data) {
                        feed_updates.not_yet_fetched = data.not_yet_fetched;
                        feed_updates.fetched_once = data.fetched_once;
                    }
                    this.active_feed.set(feed_updates);
                }
                this.feed_id = feed_id;
                this.starred_stories = data.starred_stories;
                if (relevance) this.note_relevance_stories(this.stories.relevance, data.stories);
                this.stories.reset(data.stories, { added: data.stories.length });
            } else if (data.stories) {
                // console.log(['adding to river', data.stories.length, ' stories']);
                if (relevance) data.stories = this.note_relevance_stories(this.stories.relevance, data.stories, this.stories);
                this.stories.add(data.stories, { silent: true });
                this.stories.trigger('add', { added: data.stories.length });
            }

            // assetmodel.js: a list in relevance order ends where its cursor does (common/relevance_order.js
            // take_answer), even on a page that brought stories, and never on a page that brought none while its
            // cursor leads on: that page asks for the next (follow).
            var follow = relevance && NEWSBLUR.relevance_order.follow(this.stories.relevance, data.stories ? data.stories.length : 0);
            if (relevance ? relevance.done : data.stories && !data.stories.length && !(data.has_more && data.next_scan_offset)) {
                this.stories.no_more_stories = true;
                this.stories.trigger('no_more_stories');
            }
            var attrs = {};
            var feed_attrs = ["num_subscribers", "is_push", "min_to_decay", "favicon_color", "favicon_border", "favicon_fade", "favicon_textg_color", "updated_seconds_ago"];
            for (var attr in feed_attrs) {
                var feed_attr = feed_attrs[attr];
                if (data[feed_attr] || !_.isUndefined(data[feed_attr])) {
                    attrs[feed_attr] = data[feed_attr];
                }
            }
            if (this.active_feed) this.active_feed.set(attrs);

            $.isFunction(callback) && callback(data, first_load);
            // assetmodel.js: the new stories announced while the first page was out go to the list now that its
            // stories are in (relevance_page_request).
            if (first_answer && relevance_state === this.stories.relevance_asked) this.settle_waiting_new_stories();
            // assetmodel.js: once the reader has taken the page, the next one is asked for at once, or, with nothing
            // loaded to scroll, even after the pages followed at once have run out.
            if (follow == 'next' || (follow == 'wait' && !this.stories.length)) {
                if (NEWSBLUR.reader && NEWSBLUR.reader.load_page_of_feed_stories) {
                    NEWSBLUR.reader.load_page_of_feed_stories({ scroll_to_loadbar: false });
                }
            }
        }
    },

    check_authentication_lost: function (data) {
        if (!NEWSBLUR.Globals.is_authenticated) return false;
        // assetmodel.js: an empty answer says nothing about the session, and its request still reaches its callback.
        if (!data || _.isUndefined(data.authenticated)) return false;
        if (NEWSBLUR.Globals.is_authenticated != data.authenticated && data.authenticated === false) {
            return true;
        }
        return false;
    },

    load_canonical_feed: function (feed_id, callback) {
        var pre_callback = _.bind(function (data) {
            var feed = this.feeds.get(data.id);
            if (feed) {
                // Statistics can omit the URL that feed_badge_view.js already has for Add.
                feed.set(data.feed_address ? data : _.omit(data, 'feed_address'));
            } else {
                this.feeds.add(data);
            }
            this.feed_tags = data.feed_tags || {};
            this.feed_authors = data.feed_authors || {};
            this.feed_id = feed_id;
            this.classifiers[feed_id] = data.classifiers || this.defaults['classifiers'];
            callback && callback();
        }, this);

        this.make_request('/rss_feeds/feed/' + feed_id, {}, pre_callback, $.noop, {
            request_type: 'GET'
        });
    },

    fetch_starred_stories: function (page, tag, highlights, callback, error_callback, first_load) {
        var self = this;

        var pre_callback = function (data) {
            return self.load_feed_precallback(data, 'starred', callback, first_load);
        };

        this.feed_id = 'starred';

        this.make_request('/reader/starred_stories', {
            page: page,
            query: NEWSBLUR.reader.flags.search,
            order: this.view_setting('starred', 'order'),
            tag: tag,
            highlights: highlights,
            date_filter_start: NEWSBLUR.reader.flags.date_filter_start,
            date_filter_end: NEWSBLUR.reader.flags.date_filter_end,
            v: 2
        }, pre_callback, error_callback, {
            'ajax_group': (page ? 'feed_page' : 'feed'),
            'request_type': 'GET'
        });
    },

    fetch_read_stories: function (page, callback, error_callback, first_load) {
        var self = this;

        var pre_callback = function (data) {
            if (!NEWSBLUR.Globals.is_premium && NEWSBLUR.Globals.is_authenticated) {
                if (first_load) {
                    data.stories = data.stories.splice(0, 3);
                } else {
                    data.stories = [];
                }
            }
            return self.load_feed_precallback(data, 'read', callback, first_load);
        };

        this.feed_id = 'read';

        this.make_request('/reader/read_stories', {
            page: page,
            query: NEWSBLUR.reader.flags.search,
            order: this.view_setting('read', 'order'),
            date_filter_start: NEWSBLUR.reader.flags.date_filter_start,
            date_filter_end: NEWSBLUR.reader.flags.date_filter_end
        }, pre_callback, error_callback, {
            'ajax_group': (page ? 'feed_page' : 'feed'),
            'request_type': 'GET'
        });
    },

    fetch_river_stories: function (feed_id, feeds, page, options, callback, error_callback, first_load) {
        var self = this;
        // media/js/newsblur/common/assetmodel.js — classifier_filter params come
        // from NEWSBLUR.reader.flags.classifier_filter (see reader.js:open_classifier_filter).
        // When set, the backend (apps/reader/views.py:load_river_stories__redis)
        // short-circuits the normal read-filter aggregation and returns only
        // stories matching the chosen classifier value.
        var cf = NEWSBLUR.reader.flags['classifier_filter'];
        options = $.extend({
            feeds: feeds,
            page: page,
            order: this.view_setting(feed_id, 'order'),
            read_filter: this.view_setting(feed_id, 'read_filter'),
            date_filter_start: NEWSBLUR.reader.flags.date_filter_start,
            date_filter_end: NEWSBLUR.reader.flags.date_filter_end,
            query: NEWSBLUR.reader.flags.search,
            classifier_filter_type: cf ? cf.type : null,
            classifier_filter_value: cf ? cf.value : null,
            classifier_filter_scope: cf ? cf.scope : null,
            classifier_filter_source_story: cf ? cf.story_hash : null,
            include_hidden: true,
            infrequent: false
        }, options);
        options.read_filter = NEWSBLUR.classifier_filter_utils.read_filter_for_matching_view(
            options.read_filter,
            cf
        );
        var relevance = this.relevance_page_request(feed_id, options.order, page <= 1, this.stories);
        if (page <= 1 && this.team_root && this.team_root() && !options.team_place) {
            var active_folder = NEWSBLUR.reader && NEWSBLUR.reader.active_folder;
            var folder_entry = active_folder && active_folder.team_folder && active_folder.team_folder();
            options.team_place = (folder_entry && folder_entry.id && folder_entry.read_mode !== 'personal') ?
                ('folder:' + folder_entry.id) : 'none';
        }
        if (relevance && page <= 1) relevance.state.list = { url: '/reader/river_stories', params: _.clone(options) };
        // assetmodel.js: every later page names the sites the first one did, since the snapshot is bound to them.
        if (relevance && page > 1 && relevance.state.list) options.feeds = relevance.state.list.params.feeds;
        if (relevance) _.extend(options, relevance.params);

        var pre_callback = function (data) {
            if (!NEWSBLUR.Globals.is_premium && NEWSBLUR.Globals.is_authenticated) {
                if (first_load) {
                    data.stories = data.stories.splice(0, 3);
                } else {
                    data.stories = [];
                }
            }

            self.load_feed_precallback(data, feed_id, callback, first_load, undefined, relevance && relevance.state);
        };

        this.feed_id = feed_id;

        this.make_request('/reader/river_stories', options, pre_callback,
            this.relevance_error(relevance, pre_callback, error_callback), {
            'ajax_group': (page ? 'feed_page' : 'feed'),
            'request_type': 'GET'
        });

    },

    fetch_briefing_stories: function (page, callback, error_callback) {
        var self = this;
        // assetmodel.js: Load the shared-story profiles before rendering so
        // ProfileThumb.create() can resolve briefing sharers/commenters into avatars.
        var pre_callback = function (data) {
            if (data.user_profiles) {
                self.add_user_profiles(data.user_profiles);
            }
            callback(data);
        };
        this.make_request('/briefing/stories', { page: page || 1 }, pre_callback, error_callback, {
            'ajax_group': 'feed',
            'request_type': 'GET'
        });
    },

    generate_briefing: function (callback, error_callback) {
        this.make_request('/briefing/generate', {}, callback, error_callback, {
            'request_type': 'POST'
        });
    },

    complete_river: function (feed_id, feeds, page, callback) {
        this.make_request('/reader/complete_river', {
            feeds: feeds,
            page: page,
            read_filter: this.view_setting(feed_id, 'read_filter')
        }, callback, callback, {
            'ajax_group': 'dashboard'
        });
    },

    dashboard_target_river_id: function (river_id) {
        if (!_.isString(river_id) || !_.string.startsWith(river_id, 'search:')) {
            return river_id;
        }
        var search_feed = this.get_feed(river_id);
        if (search_feed && search_feed.get('feed_id')) {
            return search_feed.get('feed_id');
        }
        var last_colon = river_id.lastIndexOf(':');
        if (last_colon > 'search:'.length) {
            return river_id.substring('search:'.length, last_colon);
        }
        return river_id;
    },

    is_starred_river_id: function (river_id) {
        var target_id = this.dashboard_target_river_id(river_id);
        return target_id == 'starred-highlights' ||
            target_id == 'starred' ||
            (_.isString(target_id) && _.string.startsWith(target_id, 'starred:'));
    },

    fetch_dashboard_stories: function (feed_id, feeds, page, dashboard_stories, options, callback, error_callback) {
        var self = this;
        options = $.extend({
            feeds: feeds,
            page: page,
            order: this.view_setting(feed_id, 'order'),
            read_filter: this.view_setting(feed_id, 'read_filter'),
            query: options.query,
            limit: 5,
            infrequent: false,
            include_hidden: false,
            dashboard: true,
            on_dashboard: true
        }, options);
        if (!options.date_filter_start) delete options.date_filter_start;
        if (!options.date_filter_end) delete options.date_filter_end;
        // assetmodel.js: a module in relevance order pages its own snapshot, with the sites it asked for first on every
        // page, since the snapshot is bound to them (common/relevance_order.js page_params).
        var relevance = this.relevance_page_request(feed_id, options.order, page <= 1, dashboard_stories);
        if (relevance) {
            if (page <= 1) _.extend(relevance.state, { feeds: options.feeds, flat: true });
            _.extend(options, relevance.params, { feeds: relevance.state.feeds || options.feeds });
        }

        var target_feed_id = this.dashboard_target_river_id(feed_id);
        var is_starred_river = this.is_starred_river_id(feed_id);
        var is_timeless_river = target_feed_id === 'trending:timeless_reads' ||
            (_.isString(target_feed_id) && _.string.startsWith(target_feed_id, 'timeless:'));
        dashboard_stories.comparator = function (a, b) {
            if (relevance) return NEWSBLUR.relevance_order.compare_ranks(a, b);
            var a_time = parseInt(is_starred_river ? (a.get('starred_timestamp') || a.get('story_timestamp')) : a.get('story_timestamp'), 10);
            var b_time = parseInt(is_starred_river ? (b.get('starred_timestamp') || b.get('story_timestamp')) : b.get('story_timestamp'), 10);
            if (options.order == "newest")
                return a_time < b_time ? 1 : (a_time == b_time) ? 0 : -1;
            else
                return a_time > b_time ? 1 : (a_time == b_time) ? 0 : -1;
        };

        var pre_callback = function (data) {
            if (relevance) self.take_relevance_answer(dashboard_stories, data, relevance.state);
            if (_.string.startsWith(feed_id, 'trending:') || is_timeless_river || is_starred_river) dashboard_stories.read_context = 'explicit';
            else if (feed_id === 'river:global') dashboard_stories.read_context = null;
            else if (/^social:[1-9]\d*$/.test(feed_id)) {
                dashboard_stories.read_context = self.individual_read_context(data, feed_id, options.read_filter);
                _.each(data.stories, function (story) { story.loaded_read_context = dashboard_stories.read_context; });
            } else if (options.read_filter === 'starred') dashboard_stories.read_context = options.query ? null : 'explicit';
            else dashboard_stories.read_context = 'feed';
            if (data.user_profiles) {
                self.add_user_profiles(data.user_profiles);
            }
            self.take_team_former_readers(data);
            if (!NEWSBLUR.Globals.is_premium && NEWSBLUR.Globals.is_authenticated) {
                data.stories = data.stories.splice(0, 3);
            }
            var count = parseInt(NEWSBLUR.assets.view_setting(feed_id, 'dashboard_count'), 10);
            if (page > 1) {
                dashboard_stories.add(data.stories, { silent: true });
                dashboard_stories.limit_visible_on_dashboard(count);
                // dashboard_stories.trigger('add', { added: data.stories.length });
                dashboard_stories.trigger('reset', { added: data.stories.length });
            } else {
                dashboard_stories.reset(data.stories, { added: data.stories.length, silent: true });
                dashboard_stories.limit_visible_on_dashboard(count);
                dashboard_stories.trigger('reset', { added: data.stories.length });
            }

            if (data.feeds) {
                var river = _.any(['river:', 'social:', 'trending:', 'timeless:'], function (prefix) {
                    return _.isString(target_feed_id) && _.string.startsWith(target_feed_id, prefix);
                });
                if (river) _.each(data.feeds, function (feed) { feed.temp = true; });
                self.feeds.add(data.feeds);
            }
            // self.load_feed_precallback(data, feed_id, callback);
            callback(data);
        };

        if (is_timeless_river) {
            // assetmodel.js: Route Timeless Reads dashboard modules (including saved searches) to /timeless/stories.
            var timeless_params = {
                page: page,
                limit: options.limit,
                theme: _.string.startsWith(target_feed_id, 'timeless:') ? target_feed_id.replace('timeless:', '') : '',
                read_filter: options.read_filter || 'all'
            };
            if (options.query) {
                timeless_params.query = options.query;
            }
            this.make_request('/timeless/stories', timeless_params, pre_callback, error_callback, {
                'ajax_group': 'dashboard',
                'request_type': 'GET'
            });
        } else if (_.string.startsWith(feed_id, 'trending:')) {
            options.trending_type = feed_id.replace('trending:', '');
            this.make_request('/reader/trending_stories', options, pre_callback, error_callback, {
                'ajax_group': 'dashboard',
                'request_type': 'GET'
            });
        } else if (_.string.startsWith(feed_id, 'river:global')) {
            this.make_request('/social/river_stories', options, pre_callback, error_callback, {
                'ajax_group': 'dashboard',
                'request_type': 'GET'
            });
        } else if (_.string.startsWith(feed_id, 'social:')) {
            var user_id = this.get_feed(feed_id).get('user_id');
            this.make_request('/social/stories/' + user_id + '/', options, pre_callback, error_callback, {
                'ajax_group': 'dashboard',
                'request_type': 'GET'
            });
        } else if (is_starred_river) {
            // assetmodel.js: iOS/Mac dashboards can save starred-highlights, starred:<tag>, or saved-search modules over them.
            var starred_options = {
                page: page,
                v: 2,
                order: options.order,
                query: options.query,
                date_filter_start: options.date_filter_start,
                date_filter_end: options.date_filter_end
            };
            var is_highlights = target_feed_id == 'starred-highlights' ||
                (target_feed_id == 'starred:highlights' && !this.starred_feeds.get('starred:highlights'));
            if (is_highlights) {
                starred_options.highlights = true;
            } else if (_.string.startsWith(target_feed_id, 'starred:')) {
                var tag_model = this.starred_feeds.get(target_feed_id);
                starred_options.tag = tag_model ? tag_model.get('tag') : target_feed_id.substring('starred:'.length);
            }
            this.make_request('/reader/starred_stories', starred_options, pre_callback, error_callback, {
                'ajax_group': 'dashboard',
                'request_type': 'GET'
            });
        } else if (_.string.startsWith(feed_id, 'river:') || _.string.startsWith(feed_id, 'feed:') || _.string.startsWith(feed_id, 'search:')) {
            this.make_request('/reader/river_stories', options, pre_callback,
                this.relevance_error(relevance, pre_callback, error_callback), {
                'ajax_group': 'dashboard',
                'request_type': 'GET'
            });
        }

    },

    add_dashboard_story: function (story_hash, dashboard_stories, dashboard_count) {
        var request = _.find(this.queued_realtime_stories, function (queued) {
            return queued.dashboard_stories == dashboard_stories;
        });
        if (!request) {
            request = { dashboard_stories: dashboard_stories, story_hashes: [] };
            this.queued_realtime_stories.push(request);
        }
        request.story_hashes.push(story_hash);
        request.dashboard_count = dashboard_count;
        // NEWSBLUR.log(['Marking real-time load', this.queued_realtime_stories, story_hash]);

        // assetmodel.js: Every dashboard module that shows the story's feed asks for it in the same turn, and
        // the throttle runs its first call at once, so the queue is read after the turn to fetch for them all.
        this.throttled_add_dashboard_story = this.throttled_add_dashboard_story || _.throttle(_.bind(function () {
            _.defer(_.bind(this.fetch_queued_dashboard_stories, this));
        }, this), 1000);
        this.throttled_add_dashboard_story();
    },

    // assetmodel.js: One fetch serves every dashboard module that queued a story, so the answer is split up:
    // each module's collection takes only the stories that module asked for.
    fetch_queued_dashboard_stories: function () {
        var requests = this.queued_realtime_stories;
        // NEWSBLUR.log(['Clearing realtime stories', requests]);
        this.queued_realtime_stories = [];
        if (!requests.length) return;

        var pre_callback = function (data) {
            // assetmodel.js: make_request answers a failed request with a message and no stories.
            var fetched_stories = data.stories || [];
            _.each(requests, function (request) {
                var stories = _.filter(fetched_stories, function (story) {
                    return _.contains(request.story_hashes, story.story_hash);
                });
                if (!stories.length) return;

                request.dashboard_stories.add(stories, { silent: true });
                request.dashboard_stories.limit_visible_on_dashboard(request.dashboard_count);
                request.dashboard_stories.trigger('reset', { added: stories.length });
            });
        };

        this.make_request('/reader/river_stories', {
            h: _.uniq(_.flatten(_.pluck(requests, 'story_hashes'))),
            dashboard: true
        }, pre_callback, null, {
            'ajax_group': 'dashboard',
            'request_type': 'GET'
        });
    },

    fetch_river_blurblogs_stories: function (feed_id, page, options, callback, error_callback, first_load) {
        var self = this;

        var pre_callback = function (data) {
            self.load_feed_precallback(data, feed_id, callback, first_load);
        };

        this.feed_id = feed_id;

        this.make_request('/social/river_stories', {
            page: page,
            order: this.view_setting(feed_id, 'order'),
            global_feed: options.global,
            read_filter: this.view_setting(feed_id, 'read_filter'),
            date_filter_start: NEWSBLUR.reader.flags.date_filter_start,
            date_filter_end: NEWSBLUR.reader.flags.date_filter_end
        }, pre_callback, error_callback, {
            'ajax_group': (page ? 'feed_page' : 'feed'),
            'request_type': 'GET'
        });
    },

    fetch_trending_stories: function (feed_id, page, options, callback, error_callback, first_load) {
        var self = this;

        var pre_callback = function (data) {
            self.load_feed_precallback(data, feed_id, callback, first_load);
        };

        this.feed_id = feed_id;

        this.make_request('/reader/trending_stories', {
            trending_type: options.trending_type,
            page: page,
            order: this.view_setting(feed_id, 'order'),
            read_filter: this.view_setting(feed_id, 'read_filter')
        }, pre_callback, error_callback, {
            'ajax_group': (page ? 'feed_page' : 'feed'),
            'request_type': 'GET'
        });
    },

    fetch_timeless_stories: function (feed_id, page, options, callback, error_callback, first_load) {
        var self = this;
        options = options || {};
        var continuations = 0;
        var max_continuations = 5;

        this.feed_id = feed_id;
        var base_params = {
            page: page || 1,
            theme: options.theme || '',
            reading_time: options.reading_time || 'all',
            query: options.query || '',
            sort: options.sort || '',
            read_filter: options.read_filter || this.view_setting(feed_id, 'read_filter') || 'all'
        };
        if (options.shuffle_seed) {
            base_params.shuffle_seed = options.shuffle_seed;
        }
        if (options.tags && options.tags.length) {
            base_params['tags[]'] = options.tags;
        }
        if (options.exclude_hashes && options.exclude_hashes.length) {
            base_params['exclude_hashes[]'] = options.exclude_hashes;
        }
        if ((page || 1) > 1 && this.timeless_meta && this.timeless_meta.next_scan_offset) {
            base_params.scan_offset = this.timeless_meta.next_scan_offset;
        }

        var send_request = function (req_params) {
            self.make_request('/timeless/stories', req_params, function (data) {
                if (data) {
                    var prev_recent = (self.timeless_meta && self.timeless_meta.recent_searches) ||
                        (self.timeless_themes_data && self.timeless_themes_data.recent_searches) || [];
                    self.timeless_meta = {
                        pool: data.pool || [],
                        profile: data.profile || null,
                        themes: data.themes || null,
                        starter_pills: data.starter_pills || [],
                        recent_searches: Array.isArray(data.recent_searches) ? data.recent_searches : prev_recent,
                        mode: data.mode || 'top',
                        semantic_active: !!data.semantic_active,
                        archive_required: !!data.archive_required,
                        archive_feature: data.archive_feature || null,
                        has_more: !!data.has_more,
                        next_scan_offset: data.next_scan_offset || 0
                    };
                }
                // assetmodel.js: When an unread scan hits its batch cap with 0 stories but more
                // corpus remains, continue scanning with next_scan_offset before passing an empty
                // response into load_feed_precallback (which would stop pagination).
                if (data && data.stories && !data.stories.length && data.has_more &&
                    data.next_scan_offset && continuations < max_continuations &&
                    self.feed_id === feed_id) {
                    continuations += 1;
                    var next_params = _.extend({}, req_params, { scan_offset: data.next_scan_offset });
                    send_request(next_params);
                    return;
                }
                self.load_feed_precallback(data, feed_id, callback, first_load);
            }, error_callback, {
                'ajax_group': (page > 1 ? 'feed_page' : 'feed'),
                'request_type': 'GET'
            });
        };

        send_request(base_params);
    },

    fetch_timeless_themes: function (callback, error_callback) {
        var self = this;
        this.make_request('/timeless/themes', {}, function (data) {
            if (data) {
                self.timeless_themes_data = data;
                if (Array.isArray(data.recent_searches) && self.timeless_meta) {
                    self.timeless_meta.recent_searches = data.recent_searches;
                }
            }
            if (callback) callback(data);
        }, error_callback, {
            'request_type': 'GET'
        });
    },

    delete_timeless_search_history: function (params, callback, error_callback) {
        var self = this;
        this.make_request('/timeless/search_history/delete', params || {}, function (data) {
            if (data && data.code > 0 && Array.isArray(data.recent_searches)) {
                if (self.timeless_meta) {
                    self.timeless_meta.recent_searches = data.recent_searches;
                }
                if (self.timeless_themes_data) {
                    self.timeless_themes_data.recent_searches = data.recent_searches;
                }
            }
            if (callback) callback(data);
        }, error_callback);
    },

    save_timeless_feedback: function (story_hash, value, callback, error_callback) {
        var self = this;
        this.make_request('/timeless/feedback', {
            story_hash: story_hash,
            value: value
        }, function (data) {
            if (data && data.code > 0) {
                if (data.profile && self.timeless_meta) {
                    self.timeless_meta.profile = data.profile;
                }
                var story = self.get_story(story_hash);
                if (story) {
                    var tl = _.clone(story.get('timeless') || {});
                    tl.vote = data.value;
                    story.set({ timeless: tl, recommendation_feedback: data.value });
                }
            }
            if (callback) callback(data);
        }, error_callback);
    },

    record_timeless_telemetry: function (payload, callback) {
        var self = this;
        this.make_request('/timeless/telemetry', payload, function (data) {
            if (data && data.profile && self.timeless_meta) {
                self.timeless_meta.profile = data.profile;
            }
            if (callback) callback(data);
        }, null);
    },

    update_timeless_interests: function (params, callback, error_callback) {
        var self = this;
        this.make_request('/timeless/interests', params, function (data) {
            if (data && data.profile && self.timeless_meta) {
                self.timeless_meta.profile = data.profile;
            }
            if (callback) callback(data);
        }, error_callback);
    },

    fetch_social_stories: function (feed_id, page, callback, error_callback, first_load) {
        var self = this;
        var filter = this.view_setting(feed_id, 'read_filter');
        var pre_callback = function (data) {
            var context = self.individual_read_context(data, feed_id, filter);
            return self.load_feed_precallback(data, feed_id, callback, first_load, context);
        };

        this.feed_id = feed_id;
        var user_id = this.get_feed(feed_id).get('user_id');

        this.make_request('/social/stories/' + user_id + '/', {
            page: page,
            order: this.view_setting(feed_id, 'order'),
            read_filter: filter,
            date_filter_start: NEWSBLUR.reader.flags.date_filter_start,
            date_filter_end: NEWSBLUR.reader.flags.date_filter_end,
            query: NEWSBLUR.reader.flags.search
        }, pre_callback, error_callback, {
            'ajax_group': (page > 1 ? 'feed_page' : 'feed'),
            'request_type': 'GET'
        });
    },

    // assetmodel.js: show_hidden_text brings back text removed by the reader's Hide Text
    // patterns, marked as <del class="NB-hidden-text"> (apps/analyzer/hidden_text.py).
    fetch_story_changes: function (story_hash, show_changes, callback, error_callback, show_hidden_text) {
        this.make_request('/rss_feeds/story_changes', {
            story_hash: story_hash,
            show_changes: show_changes,
            show_hidden_text: !!show_hidden_text
        }, callback, error_callback, {
            'request_type': 'GET'
        });
    },

    get_feeds_trainer: function (feed_id, callback) {
        var self = this;
        var params = {};

        if (feed_id) {
            params['feed_id'] = feed_id;
        }

        this.make_request('/reader/feeds_trainer', params, callback, null, { 'ajax_group': 'feed', 'request_type': 'GET' });
    },

    get_all_classifiers: function (callback, error_callback) {
        this.make_request('/reader/all_classifiers', {}, callback, error_callback, { 'ajax_group': 'feed', 'request_type': 'GET' });
    },

    get_social_trainer: function (feed_id, callback) {
        var self = this;
        var params = {};

        if (feed_id) {
            params['user_id'] = feed_id.replace('social:', '');
        }

        this.make_request('/social/feed_trainer', params, callback, null, { 'ajax_group': 'feed', 'request_type': 'GET' });
    },

    retrain_all_sites: function (callback) {
        var self = this;
        var params = {};

        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/retrain_all_sites', params, callback, null);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    refresh_feeds: function (callback, has_unfetched_feeds, feed_id, error_callback) {
        var self = this;

        var pre_callback = function (data) {
            self.post_refresh_feeds(data, callback, {
                'refresh_feeds': true
            });
        };

        var data = {};
        if (has_unfetched_feeds) {
            data['check_fetch_status'] = has_unfetched_feeds;
        }
        if (this.flags['favicons_fetching']) {
            var favicons_fetching = _.pluck(this.feeds.select(function (feed, k) {
                return feed.get('favicon_fetching') && feed.get('active');
            }), 'id');
            if (favicons_fetching.length) {
                data['favicons_fetching'] = favicons_fetching;
            } else {
                this.flags['favicons_fetching'] = false;
            }
        }
        if (feed_id) {
            data['feed_id'] = feed_id;
        }

        if (NEWSBLUR.Globals.is_authenticated || feed_id) {
            this.make_request('/reader/refresh_feeds', data, pre_callback, error_callback);
        }
    },

    feed_unread_count: function (feed_id, callback, error_callback) {
        var self = this;

        var pre_callback = function (data) {
            self.post_refresh_feeds(data, callback, {
                'refresh_feeds': false
            });
        };

        if (NEWSBLUR.Globals.is_authenticated || feed_id) {
            this.make_request('/reader/feed_unread_count', {
                'feed_id': feed_id
            }, pre_callback, error_callback, { request_type: 'GET' });
        }
    },

    post_refresh_feeds: function (data, callback, options) {
        if (!data.feeds) return;

        options = options || {};

        _.each(data.feeds, _.bind(function (feed, feed_id) {
            var existing_feed = this.feeds.get(feed_id);
            if (!existing_feed) {
                console.log(["Trying to refresh unsub feed", feed_id, feed, this.feeds.length]);
                return;
            }
            var feed_id = feed.id || feed_id;

            if (feed.id && feed_id != feed.id) {
                NEWSBLUR.log(['Dupe feed being refreshed', feed_id, feed.id, this.feeds.get(f), feed]);
                this.feeds.get(feed.id).set(feed);
            }
            if ((feed['has_exception'] && !existing_feed.get('has_exception')) ||
                (existing_feed.get('has_exception') && !feed['has_exception'])) {
                existing_feed.set('has_exception', !!feed['has_exception']);
            }
            if (feed['favicon'] && existing_feed.get('favicon') != feed['favicon']) {
                existing_feed.set({
                    'favicon': feed['favicon'],
                    'favicon_color': feed['favicon_color'],
                    'favicon_fetching': false
                });
            }

            if (existing_feed.get('selected') && options.refresh_feeds) {
                existing_feed.force_update_counts();
            } else {
                existing_feed.set(feed, options);
            }
        }, this));

        _.each(data.social_feeds, _.bind(function (feed) {
            var social_feed = this.social_feeds.get(feed.id);
            if (!social_feed) return;

            social_feed.set(feed);
        }, this));

        callback && callback(data);
    },

    refresh_feed: function (feed_id, callback) {
        var self = this;
        var feed = this.feeds.get(feed_id);
        if (!feed) return;

        var pre_callback = function (data) {
            // NEWSBLUR.log(['refresh_feed pre_callback', data]);
            self.load_feed_precallback(data, feed_id, callback);
        };

        // NEWSBLUR.log(['refresh_feed', feed_id, page, first_load, callback, pre_callback]);
        if (feed_id) {
            this.make_request('/reader/feed/' + feed_id,
                {
                    page: 0,
                    feed_address: feed.get('feed_address')
                }, pre_callback,
                null,
                {
                    'ajax_group': 'feed_page',
                    'request_type': 'GET'
                }
            );
        }
    },

    interactions_count: function (callback, error_callback) {
        this.make_request('/reader/interactions_count', {}, callback, error_callback, {
            'request_type': 'GET'
        });
    },

    count_unfetched_feeds: function () {
        var counts = this.feeds.reduce(function (counts, feed) {
            if (feed.get('active')) {
                if (feed.get('fetched_once') || feed.get('has_exception')) {
                    counts['fetched_feeds'] += 1;
                } else {
                    counts['unfetched_feeds'] += 1;
                }
            }
            return counts;
        }, {
            'unfetched_feeds': 0,
            'fetched_feeds': 0
        });

        return counts;
    },

    unfetched_feeds: function () {
        return this.feeds.filter(function (feed) {
            return feed.get('active') && !feed.get('fetched_once') && !feed.get('has_exception');
        });
    },

    set_feed: function (feed_id, feed) {
        if (!feed) {
            feed = feed_id;
            feed_id = feed.id;
        }
        if (!this.feeds.get(feed)) {
            this.feeds.add(feed);
        } else {
            this.feeds.get(feed_id).set(feed);
        }

        return this.feeds.get(feed_id);
    },

    set_temp_feed: function (feed_id, feed) {
        if (!feed) {
            feed = feed_id;
            feed_id = feed.id;
        }
        feed.temp = true;
        if (!this.temp_feeds.get(feed)) {
            this.temp_feeds.add(feed);
        } else {
            this.temp_feeds.get(feed_id).set(feed);
        }

        return this.temp_feeds.get(feed_id);
    },

    add_social_feed: function (feed) {
        var social_feed = this.social_feeds.get(feed);
        if (!social_feed) {
            var attributes = feed.attributes;
            if (!attributes) attributes = feed;
            social_feed = new NEWSBLUR.Models.SocialSubscription(attributes);
            this.social_feeds.add(social_feed);
        }
        return social_feed;
    },

    get_feed: function (feed_id) {
        var self = this;

        if (_.string.startsWith(feed_id, 'social:')) {
            return this.social_feeds.get(feed_id);
        } else if (feed_id == 'starred-highlights') {
            return this.starred_feeds.get('starred-highlights');
        } else if (_.string.startsWith(feed_id, 'starred:')) {
            return this.starred_feeds.get(feed_id) ||
                (feed_id == 'starred:highlights' ? this.starred_feeds.get('starred-highlights') : null);
        } else if (_.string.startsWith(feed_id, 'search:')) {
            return this.searches_feeds.get(feed_id);
        } else if (_.string.startsWith(feed_id, 'river:')) {
            return this.get_folder(feed_id);
        } else if (_.string.startsWith(feed_id, 'feed:')) {
            return this.feeds.get(parseInt(feed_id.replace('feed:', ''), 10));
        } else {
            var feed = this.feeds.get(feed_id);
            if (!feed) {
                feed = this.temp_feeds.get(feed_id);
            }
            return feed;
        }
    },

    get_friend_feeds: function (story) {
        var shares = story.get('shared_by_friends') || [];
        var comments = story.get('commented_by_friends') || [];
        var friend_user_ids = shares.concat(comments);
        return _.map(friend_user_ids, _.bind(function (user_id) {
            return this.social_feeds.get('social:' + user_id);
        }, this));
    },

    get_feeds: function () {
        var self = this;

        return this.feeds;
    },

    get_social_feeds: function () {
        var self = this;

        return this.social_feeds;
    },

    get_starred_feeds: function () {
        var self = this;

        return this.starred_feeds;
    },

    get_search_feeds: function (feed_id, query) {
        var self = this;

        if (!feed_id && !query) return this.searches_feeds;

        return this.searches_feeds.detect(function (feed) {
            if (!query) {
                return feed.id == feed_id;
            }
            return feed.get('query') == query && feed.get('feed_id') == feed_id;
        });
    },

    get_folders: function () {
        var self = this;

        return this.folders;
    },

    get_folder: function (folder_name) {
        if (_.string.startsWith(folder_name, 'river:')) {
            folder_name = folder_name.replace('river:', '');
        }
        return this.folders.find_folder(folder_name.toLowerCase());
    },

    get_feed_tags: function () {
        return this.feed_tags;
    },

    get_feed_authors: function () {
        return this.feed_authors;
    },

    get_story: function (story_id) {
        var self = this;
        var story = this.stories.get(story_id);
        if (!story) {
            story = this.stories.detect(function (story) {
                return story.get('story_hash') == story_id;
            });
        }
        return story;
    },

    get_user: function (user_id) {
        var user = this.user_profiles.find(user_id);
        if (!user && user_id == this.user_profile.get('user_id')) {
            user = this.profile;
        }

        return user;
    },

    // assetmodel.js: The server removes Hide Text matches (apps/analyzer/hidden_text.py),
    // so after the trainer changes a pattern the loaded stories are fetched again to
    // show their text with the current patterns.
    refresh_hidden_text: function (trained_story) {
        // apps/reader/views.py takes 100 hashes. Keep the trainer's story in that batch even
        // after a long scroll, as HiddenTextTraining.swift and ReadingAction.kt do.
        var hashes = _.first(_.compact(this.stories.pluck('story_hash')), 100);
        if (trained_story) hashes.unshift(trained_story.get('story_hash'));
        var story_hashes = _.first(_.uniq(hashes), 100);
        if (!story_hashes.length) return;
        this.make_request('/reader/river_stories', {
            h: story_hashes,
            include_hidden: true
        }, _.bind(function (data) {
            _.each((data && data.stories) || [], _.bind(function (fresh_story) {
                var story = this.get_story(fresh_story.story_hash);
                if (!story || typeof fresh_story.story_content !== 'string') return;
                var changed = story.get('showing_diff') || story.get('showing_hidden_text') ||
                    story.get('story_content') !== fresh_story.story_content ||
                    !!story.get('has_hidden_text') !== !!fresh_story.has_hidden_text;
                // story_detail_view.js must refresh an open Text view even if the pattern
                // only matched the full article. Never paint the excerpt over that article.
                story.set({
                    story_content: fresh_story.story_content,
                    has_hidden_text: !!fresh_story.has_hidden_text,
                    showing_hidden_text: false,
                    showing_diff: false
                }, { silent: true });
                story.trigger('refresh:hidden_text', changed);
            }, this));
        }, this));
    },

    save_classifier: function (data, callback, error_callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/classifier/save', data, callback, error_callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    // Optimistically update the per-feed classifier cache for a single
    // value so recalculate_story_scores can see the change without a full
    // refetch. score === 0 (or null/undefined) clears the value. Returns
    // false when there's nothing cached for the feed.
    update_cached_classifier_score: function (feed_id, classifier_type, value, score) {
        var cache = this.classifiers[feed_id];
        if (!cache) return false;
        var bucket_key = classifier_type + 's';
        cache[bucket_key] = cache[bucket_key] || {};
        if (!score) {
            delete cache[bucket_key][value];
        } else {
            cache[bucket_key][value] = score;
        }
        return true;
    },

    // assetmodel.js: This month's AI credits and what AI filters on a site spend a month
    // (apps/analyzer/views.py get_ai_classifier_usage).
    get_ai_classifier_usage: function (data, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/classifier/ai_classifier_usage', data, callback, null, { request_type: 'GET' });
        } else {
            if ($.isFunction(callback)) callback({});
        }
    },

    save_prompt_classifier: function (data, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/classifier/save_prompt', data, callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    test_prompt_classifier: function (data, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/classifier/test_prompt', data, callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    save_all_classifiers: function (classifiers_by_feed, callback, error_callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/classifier/save_all', {
                classifiers: classifiers_by_feed
            }, callback, error_callback, {
                request_type: 'POST',
                request_body_type: 'json'
            });
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    get_feed_classifier: function (feed_id, callback) {
        this.make_request('/classifier/' + feed_id, {}, callback, null, {
            'ajax_group': 'feed',
            'request_type': 'GET'
        });
    },

    delete_feed: function (feed_id, in_folder, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/delete_feed', {
                'feed_id': feed_id,
                'in_folder': in_folder
            }, callback, null);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    delete_feeds_by_folder: function (feeds_by_folder, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            _.each(feeds_by_folder, _.bind(function (feed_in_folder) {
                this.feeds.remove(feed_in_folder[0]);
            }, this));
            this.folders.reset(_.compact(data.folders), { parse: true });
            return callback();
        }, this);

        this.make_request('/reader/delete_feeds_by_folder', {
            'feeds_by_folder': $.toJSON(feeds_by_folder)
        }, pre_callback, error_callback);
    },

    delete_feed_by_url: function (url, in_folder, callback) {
        this.make_request('/reader/delete_feed_by_url/', {
            'url': url,
            'in_folder': in_folder || ''
        }, callback, function () {
            callback({ 'message': NEWSBLUR.Globals.is_anonymous ? gettext('Please create an account. Not much to do without an account.') : gettext('There was a problem trying to add this site. Please try a different URL.') });
        });
    },

    delete_folder: function (folder_name, in_folder, feeds, callback) {
        var self = this;
        var pre_callback = function (data) {
            self.folders.reset(_.compact(data.folders), { parse: true });
            self.feeds.trigger('reset');

            callback(data);
        };
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/delete_folder', {
                'folder_name': folder_name,
                'in_folder': in_folder,
                'feed_id': feeds
            }, pre_callback, null);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    rename_feed: function (feed_id, feed_title, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/rename_feed', {
                'feed_id': feed_id,
                'feed_title': feed_title
            }, callback, null);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    rename_folder: function (folder_name, new_folder_name, in_folder, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/rename_folder', {
                'folder_name': folder_name,
                'new_folder_name': new_folder_name,
                'in_folder': in_folder
            }, callback, null);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    analyze_webfeed: function (url, request_id, callback, story_hint) {
        var params = {
            'url': url,
            'request_id': request_id
        };
        if (story_hint) {
            params['story_hint'] = story_hint;
        }
        this.make_request('/webfeed/analyze', params, callback, function (data) {
            callback({ 'code': -1, 'message': data.message || 'Failed to analyze page.' });
        });
    },

    subscribe_webfeed: function (url, variant_index, folder, options, callback) {
        this.make_request('/webfeed/subscribe', _.extend({
            'url': url,
            'variant_index': variant_index,
            'folder': folder
        }, options), callback, function (data) {
            callback({ 'code': -1, 'message': data.message || 'Failed to subscribe to web feed.' });
        });
    },

    reanalyze_webfeed: function (feed_id, request_id, callback) {
        this.make_request('/webfeed/reanalyze', {
            'feed_id': feed_id,
            'request_id': request_id
        }, callback, function (data) {
            callback({ 'code': -1, 'message': data.message || 'Failed to re-analyze web feed.' });
        });
    },

    save_add_url: function (url, folder, callback, options) {
        options = _.extend({ 'auto_active': true }, options);
        var params = {
            'url': url,
            'folder': folder,
            'auto_active': options.auto_active
        };
        _.extend(params, _.pick(options, 'feed_auth_type', 'feed_auth_username', 'feed_auth_secret', 'feed_auth_header'));
        this.make_request('/reader/add_url/', params, callback, function (data) {
            // assetmodel.js: Preserve structured JSON denial fields (such as X usage-billing
            // metadata) without leaking jqXHR fields on transport/network errors.
            var is_server_response = _.isObject(data) && !_.isArray(data) && data.readyState === undefined;
            var payload = is_server_response ? _.extend({}, data) : {};
            payload.message = NEWSBLUR.Globals.is_anonymous ?
                gettext('Please create an account. Not much to do without an account.') :
                (is_server_response && data.message) || gettext('There was a problem trying to add this site. Please try a different URL.');
            callback(payload);
        });
    },

    save_add_folder: function (folder, parent_folder, callback) {
        this.make_request('/reader/add_folder/', {
            'folder': folder,
            'parent_folder': parent_folder
        }, callback, function (data) {
            callback({ 'message': NEWSBLUR.Globals.is_anonymous ? gettext('Please create an account. Not much to do without an account.') : data.message || 'There was a problem trying to add this folder.' });
        });
    },

    move_feed_to_folder: function (feed_id, in_folder, to_folder, callback) {
        var pre_callback = _.bind(function (data) {
            this.folders.reset(_.compact(data.folders), { parse: true });
            return callback();
        }, this);

        this.make_request('/reader/move_feed_to_folder', {
            'feed_id': feed_id,
            'in_folder': in_folder,
            'to_folder': to_folder
        }, pre_callback);
    },

    move_feed_to_folders: function (feed_id, in_folders, to_folders, callback) {
        var pre_callback = _.bind(function (data) {
            this.folders.reset(_.compact(data.folders), { parse: true });
            return callback();
        }, this);

        this.make_request('/reader/move_feed_to_folders', {
            'feed_id': feed_id,
            'in_folders': in_folders,
            'to_folders': to_folders
        }, pre_callback);
    },

    move_folder_to_folder: function (folder_name, in_folder_path, to_folder_path, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            this.folders.reset(_.compact(data.folders), { parse: true });
            callback();
            if (data.message) window.alert(data.message);
        }, this);

        this.make_request('/reader/move_folder_to_folder', {
            'folder_name': folder_name,
            'in_folder': in_folder_path[in_folder_path.length - 1] || '',
            'in_folder_path': JSON.stringify(in_folder_path),
            'to_folder': to_folder_path[to_folder_path.length - 1] || '',
            'to_folder_path': JSON.stringify(to_folder_path)
        }, pre_callback, error_callback);
    },

    move_feeds_by_folder: function (feeds_by_folder, to_folder, new_folder, callback, error_callback) {
        var pre_callback = _.bind(function (data) {
            this.folders.reset(_.compact(data.folders), { parse: true });
            return callback();
        }, this);

        this.make_request('/reader/move_feeds_by_folder_to_folder', {
            'feeds_by_folder': $.toJSON(feeds_by_folder),
            'to_folder': to_folder,
            'new_folder': new_folder
        }, pre_callback, error_callback);
    },

    // Reorganize with AI (apps/reorganize/views.py), for the Organize sites dialog's AI tab in
    // reader_organizer_ai.js. Each refusal reaches error_callback as {code: -1, reason}. A request
    // whose answer can carry a review asks for its Final preview with `preview`, since the preview
    // names every site the reader follows and the dialog needs it only while it shows that view
    // (_wants_preview in apps/reorganize/views.py). A `scope` of "team" asks about the team's
    // folders, for an owner or manager of a team; without it, a request is the reader's own, sent
    // exactly as it always was.

    reorganize_status: function (callback, error_callback, preview, scope) {
        var data = preview ? { 'preview': 1 } : {};
        if (scope == 'team') data.scope = 'team';
        this.make_request('/reorganize/status', data, callback, error_callback, {
            request_type: 'GET',
            ajax_group: 'rapid'
        });
    },

    // Both lists always go out, since the server reads a missing one as empty and clears it. With
    // `proposal_id`, a ready proposal's, the answer carries its review worked out with the new
    // locks (save_locks in apps/reorganize/views.py).
    reorganize_save_locks: function (keep, skip, callback, error_callback, proposal_id, preview, scope) {
        var data = {
            'keep': $.toJSON(keep),
            'skip': $.toJSON(skip)
        };
        if (proposal_id) data.proposal_id = proposal_id;
        if (preview) data.preview = 1;
        if (scope == 'team') data.scope = 'team';
        this.make_request('/reorganize/locks', data, callback, error_callback);
    },

    // `options.find_sites` asks for new sites that fit the reader's folders too, `options.site_amount`
    // ("few", "some" or "many") of them for each folder. `options.max_folder_sites` is how many sites
    // a folder may hold before the AI splits it, or 0 for no limit. `options.scope` "team" starts the
    // team's run, and `options.set_aside` names the team's ready proposal the reader was shown and
    // agreed to set aside.
    reorganize_propose: function (options, callback, error_callback) {
        var data = {
            'level': options.level,
            'find_dead': options.find_dead ? 'true' : 'false',
            'find_sites': options.find_sites ? 'true' : 'false',
            'site_amount': options.site_amount,
            'max_folder_sites': options.max_folder_sites,
            'instructions': options.instructions
        };
        if (options.scope == 'team') data.scope = 'team';
        if (options.scope == 'team' && options.set_aside) data.set_aside = options.set_aside;
        this.make_request('/reorganize/propose', data, callback, error_callback);
    },

    // `actions` is the reader's taps on the review as intents (apps/reorganize/intents.py), in order.
    // The answer carries the decisions they made and the review worked out again. A toggle sent twice
    // undoes itself, so a request that fails is never sent again on its own.
    reorganize_save_decisions: function (proposal_id, actions, callback, error_callback, preview) {
        var data = {
            'proposal_id': proposal_id,
            'actions': $.toJSON(actions)
        };
        if (preview) data.preview = 1;
        this.make_request('/reorganize/decisions', data, callback, error_callback, {
            retry: false
        });
    },

    reorganize_revise: function (proposal_id, request, callback, error_callback) {
        this.make_request('/reorganize/revise', {
            'proposal_id': proposal_id,
            'request': request
        }, callback, error_callback);
    },

    // An apply or undo rewrites every folder at once and can take a while on a large account. It is
    // never sent twice: a second apply would be refused, so a lost answer is found out from status.
    // `decisions_version` is the version of the choices the screen shows, which a team's proposal
    // needs: the server applies only the choices of that version. A reader's own proposal sends none.
    reorganize_apply: function (proposal_id, callback, error_callback, decisions_version) {
        var data = { 'proposal_id': proposal_id };
        if (_.isNumber(decisions_version)) data.decisions_version = decisions_version;
        this.make_request('/reorganize/apply', data, callback, error_callback, {
            timeout: 60000,
            retry: false
        });
    },

    reorganize_undo: function (proposal_id, callback, error_callback) {
        this.make_request('/reorganize/undo', {
            'proposal_id': proposal_id
        }, callback, error_callback, {
            timeout: 60000,
            retry: false
        });
    },

    // What became of the growth prompt that invites a reader into Reorganize with AI
    // (reader_growth_prompts.js): "shown", "clicked" or "dismissed", counted for its rollout. Sent once
    // and forgotten, outside the queue, so a failure is never retried, never shown and never holds up
    // the prompt or the dialog.
    reorganize_prompt_event: function (event) {
        this.make_request('/reorganize/prompt', {
            'event': event
        }, null, null, {
            ajax_group: 'rapid',
            retry: false
        });
    },

    preference: function (preference, value, callback) {
        if (typeof value == 'undefined') {
            var pref = NEWSBLUR.Preferences[preference];
            if ((/^\d+$/).test(pref)) return parseInt(pref, 10);
            return pref;
        }

        if (NEWSBLUR.Preferences[preference] == value) {
            return $.isFunction(callback) && callback();
        }

        NEWSBLUR.Preferences[preference] = value;
        var preferences = {};
        preferences[preference] = value;
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/profile/set_preference', preferences, callback, null);
        } else {
            if (callback) callback();
        }
    },

    save_preferences: function (preferences, callback) {
        _.each(preferences, function (value, preference) {
            NEWSBLUR.Preferences[preference] = value;
        });

        this.make_request('/profile/set_preference', preferences, callback, null);
    },

    // assetmodel.js: keep keyboard_shortcuts as a plain object in NEWSBLUR.Preferences
    // while serializing it as JSON for /profile/set_preference.
    save_keyboard_shortcuts: function (preset, overrides, callback, error_callback) {
        NEWSBLUR.Preferences['keyboard_shortcut_preset'] = preset;
        NEWSBLUR.Preferences['keyboard_shortcuts'] = overrides || {};

        if (!NEWSBLUR.Globals.is_authenticated) {
            if (callback) callback({ code: 1 });
            return;
        }

        this.make_request('/profile/set_preference', {
            'keyboard_shortcut_preset': preset,
            'keyboard_shortcuts': JSON.stringify(overrides || {})
        }, callback, error_callback);
    },

    save_account_settings: function (settings, callback) {
        var self = this;
        this.make_request('/profile/set_account_settings', settings, function (data) {
            if (data.social_profile) {
                self.user_profile.set(data.social_profile);
            }
            callback(data);
        }, null);
    },

    view_setting: function (feed_id, setting, callback) {
        if (NEWSBLUR.reader.flags['feed_list_showing_starred'] &&
            setting == 'read_filter') return "starred";
        if (feed_id == "river:global" && setting == "order") return "newest";
        if (_.isUndefined(setting) || _.isString(setting)) {
            setting = setting || 'view';
            var s = setting.substr(0, 1);
            var feed = NEWSBLUR.Preferences.view_settings[feed_id + ''];
            var default_setting = NEWSBLUR.Preferences['default_' + setting];
            if (setting == 'layout') default_setting = NEWSBLUR.Preferences['story_layout'];
            if (setting == 'read_filter' && _.string.contains(feed_id, 'river:')) {
                default_setting = 'unread';
            }
            var view_setting = feed && feed[s] || default_setting;
            // assetmodel.js: Relevance as the default order (reader_preferences.js) is for the lists that offer it;
            // Saved stories, Read stories, blurblogs and the rest keep Newest first (common/relevance_order.js).
            if (view_setting == 'relevance' && !NEWSBLUR.relevance_order.takes_relevance(feed_id)) view_setting = 'newest';
            // if (view_setting == "magazine") view_setting = "list";
            // assetmodel.js: phones only have list and grid layouts (common/mobile_utils.js).
            if (setting == 'layout' && NEWSBLUR.reader && NEWSBLUR.reader.flags.mobile) {
                view_setting = NEWSBLUR.mobile_utils.mobile_story_layout(view_setting);
            }
            return view_setting;
        }

        var view_settings = _.clone(NEWSBLUR.Preferences.view_settings[feed_id + '']) || {};
        if (_.isString(view_settings)) {
            view_settings = { 'view': view_settings };
        }
        // assetmodel.js: a phone writes back the list or grid layout it shows whenever a feed
        // opens. Skip that write when the stored desktop layout already reads as that layout,
        // so a split feed stays split on desktop.
        if (setting.hasOwnProperty('layout') && NEWSBLUR.reader && NEWSBLUR.reader.flags.mobile) {
            var stored_layout = view_settings['l'] || NEWSBLUR.Preferences['story_layout'];
            if (!NEWSBLUR.mobile_utils.should_save_mobile_layout(stored_layout, setting['layout'])) {
                setting = _.omit(setting, 'layout');
            }
        }
        var params = { 'feed_id': feed_id + '' };
        _.each([
            'view',
            'order',
            'read_filter',
            'layout',
            'dashboard_count',
            'stories_discover'
        ], function (facet) {
            if (setting.hasOwnProperty(facet)) {
                var key = facet.substr(0, 1);
                view_settings[key] = setting[facet];
                params['feed_' + facet + '_setting'] = setting[facet];
            }
        });

        if (!_.isEqual(NEWSBLUR.Preferences.view_settings[feed_id + ''], view_settings)) {
            NEWSBLUR.Preferences.view_settings[feed_id + ''] = view_settings;
            this.make_request('/profile/set_view_setting', params, callback, null);
            return true;
        }
    },

    // assetmodel.js: Per-module Dashboard date filters stored in view_settings[feed_id] as dfs/dfe.
    // Rolling preset tokens (1d/1w/1m/1y) resolve fresh each day; YYYY-MM-DD strings stay pinned.
    DASHBOARD_DATE_PRESET_DAYS: {
        '1d': 1,
        '1w': 7,
        '1m': 30,
        '1y': 365
    },

    resolve_date_filter_value: function (val) {
        if (!val) return '';
        var days = this.DASHBOARD_DATE_PRESET_DAYS[val];
        if (days) {
            var past_date = new Date(new Date().getTime() - days * 24 * 60 * 60 * 1000);
            return past_date.toISOString().split('T')[0];
        }
        return /^\d{4}-\d{2}-\d{2}$/.test(val) ? val : '';
    },

    dashboard_date_filter: function (feed_id) {
        if (!NEWSBLUR.Globals || !NEWSBLUR.Globals.is_archive) {
            return { start: '', end: '', resolved_start: '', resolved_end: '', label: '' };
        }
        var settings = NEWSBLUR.Preferences && NEWSBLUR.Preferences.view_settings &&
            NEWSBLUR.Preferences.view_settings[feed_id + ''];
        var raw_start = (settings && _.isObject(settings) && settings.dfs) || '';
        var raw_end = (settings && _.isObject(settings) && settings.dfe) || '';
        var resolved_start = this.resolve_date_filter_value(raw_start);
        var resolved_end = this.resolve_date_filter_value(raw_end);
        var label = '';

        if (resolved_start && resolved_end) {
            label = (this.DASHBOARD_DATE_PRESET_DAYS[raw_start] ? raw_start : resolved_start) +
                ' \u2013 ' +
                (this.DASHBOARD_DATE_PRESET_DAYS[raw_end] ? raw_end : resolved_end);
        } else if (resolved_start) {
            label = this.DASHBOARD_DATE_PRESET_DAYS[raw_start] ?
                interpolate(gettext("Past %(range)s"), { range: raw_start }, true) :
                '\u2265 ' + resolved_start;
        } else if (resolved_end) {
            label = this.DASHBOARD_DATE_PRESET_DAYS[raw_end] ?
                '>' + raw_end :
                '\u2264 ' + resolved_end;
        }

        return {
            start: raw_start,
            end: raw_end,
            resolved_start: resolved_start,
            resolved_end: resolved_end,
            label: label
        };
    },

    set_dashboard_date_filter: function (feed_id, start, end, callback) {
        var key = feed_id + '';
        var view_settings = _.clone(NEWSBLUR.Preferences.view_settings[key]) || {};
        if (_.isString(view_settings)) {
            view_settings = { 'view': view_settings };
        }
        var next_start = start || '';
        var next_end = end || '';
        if (next_start) {
            view_settings.dfs = next_start;
        } else {
            delete view_settings.dfs;
        }
        if (next_end) {
            view_settings.dfe = next_end;
        } else {
            delete view_settings.dfe;
        }
        NEWSBLUR.Preferences.view_settings[key] = view_settings;
        this.make_request('/profile/set_view_setting', {
            feed_id: key,
            feed_dashboard_date_filter_start_setting: next_start,
            feed_dashboard_date_filter_end_setting: next_end
        }, callback, null);
    },

    // assetmodel.js: the phone's layout menu (views/mobile_layout_popover.js) picks list, page or
    // grid (common/mobile_utils.js phone_layout). view_setting's write path skips layouts that
    // render the same list, which keeps the reader from turning a split feed into a list, so a
    // pick saves here instead, as the desktop layout that reads as it.
    phone_layout: function (feed_id) {
        var feed = NEWSBLUR.Preferences.view_settings[feed_id + ''];
        var stored_layout = feed && feed['l'] || NEWSBLUR.Preferences['story_layout'];
        return NEWSBLUR.mobile_utils.phone_layout(stored_layout);
    },

    save_phone_layout: function (feed_id, phone_layout) {
        if (this.phone_layout(feed_id) === phone_layout) return;
        var layout = NEWSBLUR.mobile_utils.PHONE_LAYOUT_SAVES[phone_layout];
        var view_settings = _.clone(NEWSBLUR.Preferences.view_settings[feed_id + '']) || {};
        if (_.isString(view_settings)) {
            view_settings = { 'view': view_settings };
        }
        view_settings['l'] = layout;
        NEWSBLUR.Preferences.view_settings[feed_id + ''] = view_settings;
        this.make_request('/profile/set_view_setting', {
            'feed_id': feed_id + '',
            'feed_layout_setting': layout
        }, null, null);
    },

    // assetmodel.js: per-feed/folder style + variant override keys stored inside Profile.view_settings.
    STYLE_VIEW_SETTING_MAP: {
        split: { style: 'sp', variant: 'spv', post_style: 'feed_style_split_setting', post_variant: 'feed_style_split_variant_setting', clear_type: 'style_split' },
        titles: { style: 'st', variant: 'stv', post_style: 'feed_style_titles_setting', post_variant: 'feed_style_titles_variant_setting', clear_type: 'style_titles' },
        magazine: { style: 'sm', variant: 'smv', post_style: 'feed_style_magazine_setting', post_variant: 'feed_style_magazine_variant_setting', clear_type: 'style_magazine' },
        grid: { style: 'sg', variant: 'sgv', post_style: 'feed_style_grid_setting', post_variant: 'feed_style_grid_variant_setting', clear_type: 'style_grid' },
        detail: { style: 'sd', variant: 'sdv', post_style: 'feed_style_detail_setting', post_variant: 'feed_style_detail_variant_setting', clear_type: 'style_detail' }
    },

    // assetmodel.js: returns { style, variant } when feed_id overrides area_name's style, else null.
    style_override: function (feed_id, area_name) {
        if (!feed_id && feed_id !== 0) return null;
        var map = this.STYLE_VIEW_SETTING_MAP[area_name];
        if (!map) return null;
        var entry = NEWSBLUR.Preferences.view_settings && NEWSBLUR.Preferences.view_settings[feed_id + ''];
        if (!entry || _.isString(entry) || !entry[map.style]) return null;
        return {
            style: entry[map.style],
            variant: entry[map.variant] || 'default'
        };
    },

    // assetmodel.js: saves a per-feed/folder style + variant override into Profile.view_settings.
    set_style_override: function (feed_id, area_name, style_name, variant_id, callback) {
        if ((!feed_id && feed_id !== 0) || !style_name) return;
        var map = this.STYLE_VIEW_SETTING_MAP[area_name];
        if (!map) return;
        NEWSBLUR.Preferences.view_settings = NEWSBLUR.Preferences.view_settings || {};
        var key = feed_id + '';
        var current = NEWSBLUR.Preferences.view_settings[key];
        var view_settings = _.isString(current) ? { 'v': current } : (_.clone(current) || {});
        var resolved_variant = variant_id || 'default';
        view_settings[map.style] = style_name;
        view_settings[map.variant] = resolved_variant;
        NEWSBLUR.Preferences.view_settings[key] = view_settings;

        if (!NEWSBLUR.Globals.is_authenticated) {
            if (callback) callback({ code: 1, view_settings: NEWSBLUR.Preferences.view_settings });
            return;
        }
        var params = { 'feed_id': key };
        params[map.post_style] = style_name;
        params[map.post_variant] = resolved_variant;
        this.make_request('/profile/set_view_setting', params, callback, null);
    },

    // assetmodel.js: clears a per-feed/folder style + variant override for one area.
    clear_style_override: function (feed_id, area_name, callback) {
        var map = this.STYLE_VIEW_SETTING_MAP[area_name];
        if (!map) return;
        this.clear_view_settings(map.clear_type, callback, feed_id);
    },

    // assetmodel.js: true when this feed/folder has an explicit layout override differing from
    // the account's global story_layout default (shown under View in views/appearance_popover.js).
    has_layout_override: function (feed_id) {
        if (!feed_id) return false;
        var feed = NEWSBLUR.Preferences.view_settings && NEWSBLUR.Preferences.view_settings[feed_id + ''];
        if (!feed || _.isString(feed) || !feed['l']) return false;
        var default_layout = NEWSBLUR.Preferences['story_layout'] || 'split';
        var is_mobile = (NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.mobile) ||
            (typeof $ !== 'undefined' && $('body').hasClass('NB-mobile'));
        if (is_mobile && NEWSBLUR.mobile_utils) {
            return NEWSBLUR.mobile_utils.mobile_story_layout(feed['l']) !=
                NEWSBLUR.mobile_utils.mobile_story_layout(default_layout);
        }
        return feed['l'] != default_layout;
    },

    clear_view_settings: function (view_setting_type, callback, feed_id) {
        var style_clear_keys = {
            style_split: ['sp', 'spv'],
            style_titles: ['st', 'stv'],
            style_magazine: ['sm', 'smv'],
            style_grid: ['sg', 'sgv'],
            style_detail: ['sd', 'sdv']
        };
        var delete_from_entry = function (entry) {
            if (!entry || _.isString(entry)) return;
            if (view_setting_type in style_clear_keys) {
                _.each(style_clear_keys[view_setting_type], function (k) { delete entry[k]; });
            } else if (view_setting_type == 'style') {
                _.each(style_clear_keys, function (keys) {
                    _.each(keys, function (k) { delete entry[k]; });
                });
            } else {
                var key = view_setting_type ? view_setting_type.substr(0, 1) : null;
                if (key) delete entry[key];
                if (view_setting_type == 'order') delete entry['r'];
            }
        };
        if (NEWSBLUR.Preferences.view_settings) {
            if (feed_id || feed_id === 0) {
                delete_from_entry(NEWSBLUR.Preferences.view_settings[feed_id + '']);
            } else if (view_setting_type) {
                _.each(NEWSBLUR.Preferences.view_settings, delete_from_entry);
            }
        }
        if (!NEWSBLUR.Globals.is_authenticated) {
            if (callback) callback({ view_settings: NEWSBLUR.Preferences.view_settings, removed: feed_id ? 1 : 0 });
            return;
        }
        var pre_callback = _.bind(function (data) {
            if (data.view_settings) {
                NEWSBLUR.Preferences.view_settings = data.view_settings;
            }
            // assetmodel.js: the person's own settings kept under the team's (take_team_view_settings) lose the
            // same kinds the server cleared (apps/profile/views.py clear_view_setting).
            var cleared = { layout: ['l'], view: ['v'], order: ['o', 'r'] }[view_setting_type] ||
                style_clear_keys[view_setting_type] ||
                (view_setting_type == 'style' ? _.flatten(_.values(style_clear_keys)) : null);
            if (this.team_view_underneath && cleared) {
                if (feed_id || feed_id === 0) {
                    var target_key = feed_id + '';
                    if (_.isObject(this.team_view_underneath[target_key])) {
                        this.team_view_underneath[target_key] = _.omit(this.team_view_underneath[target_key], cleared);
                    }
                } else {
                    _.each(this.team_view_underneath, function (setting, key, underneath) {
                        if (_.isObject(setting)) underneath[key] = _.omit(setting, cleared);
                    });
                }
            }
            if (callback) callback(data);
        }, this);

        // assetmodel.js: use layout_feed for single-feed layout clears so older production servers
        // that ignore feed_id do not wipe layout overrides across every feed in the account.
        var has_feed_id = Boolean(feed_id || feed_id === 0);
        var params = {
            view_setting_type: (view_setting_type == 'layout' && has_feed_id) ? 'layout_feed' : view_setting_type
        };
        if (has_feed_id) {
            params.feed_id = feed_id + '';
        }
        this.make_request('/profile/clear_view_setting', params, pre_callback, null);
    },

    collapsed_folders: function (folder_title, is_collapsed, callback) {
        var folders = NEWSBLUR.Preferences.collapsed_folders;
        var changed = false;

        if (is_collapsed && !_.contains(NEWSBLUR.Preferences.collapsed_folders, folder_title)) {
            NEWSBLUR.Preferences.collapsed_folders.push(folder_title);
            changed = true;
        } else if (!is_collapsed && _.contains(NEWSBLUR.Preferences.collapsed_folders, folder_title)) {
            NEWSBLUR.Preferences.collapsed_folders = _.without(folders, folder_title);
            changed = true;
        }

        if (changed) {
            this.make_request('/profile/set_collapsed_folders', {
                'collapsed_folders': $.toJSON(NEWSBLUR.Preferences.collapsed_folders)
            }, callback, null);
        }
    },

    save_mark_read: function (days, callback) {
        this.make_request('/reader/mark_all_as_read', { 'days': days }, callback);
    },

    get_features_page: function (page, callback, error_callback) {
        this.make_request('/reader/features', { 'page': page }, callback, error_callback, {
            'ajax_group': 'queue',
            request_type: 'GET'
        });
    },

    find_story_by_permalink: function (story_url, callback, error_callback) {
        this.make_request('/reader/find_story_by_permalink', {
            'story_url': story_url
        }, callback, error_callback, {
            'ajax_group': 'queue',
            request_type: 'GET'
        });
    },

    load_recommended_feed: function (page, refresh, unmoderated, callback, error_callback) {
        this.make_request('/recommendations/load_recommended_feed', {
            'page': page,
            'refresh': refresh,
            'unmoderated': unmoderated
        }, callback, error_callback, {
            'ajax_group': 'queue',
            request_type: 'GET'
        });
    },

    load_interactions_page: function (page, callback, error_callback) {
        this.make_request('/social/interactions', {
            'page': page,
            'format': 'html'
        }, function (data) {
            callback(data, 'interactions');
        }, error_callback, {
            'ajax_group': 'interactions',
            'request_type': 'GET'
        });
    },

    load_activities_page: function (page, callback, error_callback) {
        this.make_request('/profile/activities', {
            'page': page,
            'format': 'html'
        }, function (data) {
            callback(data, 'activities');
        }, error_callback, {
            'ajax_group': 'interactions',
            'request_type': 'GET'
        });
    },

    cancel_premium_subscription: function (callback, error_callback) {
        this.make_request('/profile/cancel_premium', {}, callback, error_callback);
    },

    approve_feed_in_moderation_queue: function (feed_id, date, callback) {
        this.make_request('/recommendations/approve_feed', {
            'feed_id': feed_id,
            'date': date,
            'unmoderated': true
        }, callback, { request_type: 'GET' });
    },

    decline_feed_in_moderation_queue: function (feed_id, callback) {
        this.make_request('/recommendations/decline_feed', {
            'feed_id': feed_id,
            'unmoderated': true
        }, callback, { request_type: 'GET' });
    },

    load_dashboard_graphs: function (callback, error_callback) {
        this.make_request('/statistics/dashboard_graphs', {}, callback, error_callback, {
            'ajax_group': 'statistics',
            request_type: 'GET'
        });
    },

    load_feedback_table: function (callback, error_callback) {
        this.make_request('/statistics/feedback_table', {}, callback, error_callback, {
            'ajax_group': 'queue',
            request_type: 'GET'
        });
    },

    save_feed_order: function (folders, callback) {
        this.make_request('/reader/save_feed_order', { 'folders': $.toJSON(folders) }, callback);
    },

    save_search: function (feed_id, query, callback) {
        var self = this;
        var pre_callback = function (data) {
            if (data.saved_searches) {
                self.searches_feeds.reset(data.saved_searches, { parse: true });
            }

            if (callback) callback(data);
        };

        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/save_search', {
                'feed_id': feed_id,
                'query': query
            }, pre_callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    delete_saved_search: function (feed_id, query, callback) {
        var self = this;
        var pre_callback = function (data) {
            if (data.saved_searches) {
                self.searches_feeds.reset(data.saved_searches, { parse: true });
            }

            if (callback) callback(data);
        };

        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/delete_search', {
                'feed_id': feed_id,
                'query': query
            }, pre_callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    get_feed_statistics: function (feed_id, callback) {
        this.make_request('/rss_feeds/statistics/' + feed_id, {}, callback, callback, {
            'ajax_group': 'statistics',
            'request_type': 'GET'
        });
    },

    get_social_statistics: function (social_feed_id, callback) {
        this.make_request('/social/statistics/' + _.string.ltrim(social_feed_id, 'social:'), {}, callback, callback, {
            'ajax_group': 'statistics',
            'request_type': 'GET'
        });
    },

    get_feed_recommendation_info: function (feed_id, callback) {
        this.make_request('/recommendations/load_feed_info/' + feed_id, {}, callback, callback, {
            'ajax_group': 'statistics',
            'request_type': 'GET'
        });
    },

    get_feed_settings: function (feed_id, callback) {
        this.make_request('/rss_feeds/feed_settings/' + feed_id, {}, callback, callback, {
            'ajax_group': 'statistics',
            'request_type': 'GET'
        });
    },

    get_social_settings: function (social_feed_id, callback) {
        this.make_request('/social/settings/' + _.string.ltrim(social_feed_id, 'social:'), {}, callback, callback, {
            'ajax_group': 'statistics',
            'request_type': 'GET'
        });
    },

    save_recommended_site: function (data, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/recommendations/save_recommended_feed', data, callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    save_exception_retry: function (feed_id, callback, error_callback) {
        var self = this;
        var feed = this.feeds.get(feed_id);
        if (!feed) return;

        var pre_callback = function (data) {
            // NEWSBLUR.log(['refresh_feed pre_callback', data]);
            self.post_refresh_feeds(data, callback);
        };

        this.make_request('/rss_feeds/exception_retry', {
            'feed_id': feed_id,
            'reset_fetch': !!(feed.get('has_feed_exception') ||
                feed.get('has_page_exception'))
        }, pre_callback, error_callback);
    },

    save_exception_change_feed_link: function (feed_id, feed_link, callback, error_callback) {
        var self = this;

        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/rss_feeds/exception_change_feed_link', {
                'feed_id': feed_id,
                'feed_link': feed_link
            }, function (data) {
                // NEWSBLUR.log(['save_exception_change_feed_link pre_callback', feed_id, feed_link, data]);
                if (data.code < 0 || data.status_code != 200) {
                    return callback(data);
                }
                self.post_refresh_feeds(data, callback);
            }, error_callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    save_exception_change_feed_address: function (feed_id, feed_address, callback, error_callback) {
        var self = this;

        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/rss_feeds/exception_change_feed_address', {
                'feed_id': feed_id,
                'feed_address': feed_address
            }, function (data) {
                // NEWSBLUR.log(['save_exception_change_feed_address pre_callback', feed_id, feed_address, data]);
                if (data.code < 0 || data.status_code != 200) {
                    return callback(data);
                }
                self.post_refresh_feeds(data, callback);
            }, error_callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    save_feed_chooser: function (approved_feeds, callback, mute_all) {
        if (NEWSBLUR.Globals.is_authenticated) {
            var params = {
                'approved_feeds': approved_feeds && _.select(approved_feeds, function (f) { return f; })
            };
            if (mute_all === true) params.mute_all = true;
            this.make_request('/reader/save_feed_chooser', params, callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    set_feed_mute: function (feed_id, mute, mute_duration_days, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            var params = { 'feed_id': feed_id, 'mute': mute };
            if (mute_duration_days) params['mute_duration_days'] = mute_duration_days;
            this.make_request('/reader/set_feed_mute', params, callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    // assetmodel.js: a site's notification setting (apps/notifications/views.py). notification_frequency is how
    // often it comes ("immediately", or a summary each "hour_1", "hour_6", "hour_12" or "hour_24"), sent with
    // the channels and filter whenever the feed list gave one; a request without it leaves the stored value.
    // error_callback hears a refusal, such as invalid_frequency, which applies nothing of the request.
    //
    // Every save sends own=1: what it sends is the person's own setting as they want it, the setting their row shows
    // (contract section 3), so a teammate's rule made after this page loaded its feed list is never read into it. On
    // a site where team rules reach the person (team_notifications in the feed list) that row is notification_own,
    // never what the rules send them, and the answer's notifications_by_feed is laid on the feed list
    // (views/feed_notification_view.js save); on any other site it is the site's setting, as always.
    set_notifications_for_feed: function (feed, callback, error_callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            var team_site = _.isArray(feed.get('team_notifications'));
            var setting = team_site ? (feed.get('notification_own') || {}) : {
                notification_types: feed.get('notification_types'),
                notification_filter: feed.get('notification_filter'),
                notification_frequency: feed.get('notification_frequency')
            };
            var data = {
                'feed_id': feed.id,
                'notification_types': setting.notification_types || (team_site ? [] : setting.notification_types),
                'notification_filter': setting.notification_filter,
                'own': 1
            };
            if (setting.notification_frequency) data.notification_frequency = setting.notification_frequency;
            this.make_request('/notifications/feed/', data, callback, error_callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    load_classifier_notifications: function (callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/notifications/classifiers/', {}, callback);
        } else {
            if ($.isFunction(callback)) callback({ classifier_notifications: {} });
        }
    },

    set_classifier_notification: function (data, callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/notifications/classifier/', data, callback);
        } else {
            if ($.isFunction(callback)) callback();
        }
    },

    send_story_email: function (data, callback, error_callback) {
        if (NEWSBLUR.Globals.is_authenticated) {
            this.make_request('/reader/send_story_email', data, callback, error_callback, { 'timeout': 6000 });
        } else {
            callback({ 'code': -1, 'message': gettext('You must be logged in to send a story over email.') });
        }
    },

    load_tutorial: function (data, callback) {
        this.make_request('/reader/load_tutorial', data, callback, null, {
            request_type: 'GET'
        });
    },

    fetch_categories: function (callback, error_callback) {
        this.make_request('/categories/', null, _.bind(function (data) {
            callback(data);
        }, this), error_callback, {
            request_type: 'GET'
        });
    },

    subscribe_to_categories: function (categories, callback, error_callback) {
        this.make_request('/categories/subscribe', { category: categories }, _.bind(function (data) {
            callback(data);
        }, this), error_callback, {
            request_type: 'POST'
        });
    },

    fetch_friends: function (callback, error_callback) {
        this.make_request('/social/load_user_friends', null, _.bind(function (data) {
            this.user_profile.set(data.user_profile);
            this.social_services = data.services;
            this.follower_profiles.reset(data.follower_profiles);
            this.following_profiles.reset(data.following_profiles);
            callback(data);
        }, this), error_callback, {
            request_type: 'GET'
        });
    },

    fetch_follow_requests: function (callback) {
        this.make_request('/social/load_follow_requests', null, _.bind(function (data) {
            this.user_profile.set(data.user_profile);
            callback(data);
        }, this), null, {
            request_type: 'GET'
        });
    },

    fetch_user_profile: function (user_id, callback) {
        this.make_request('/social/profile', {
            'user_id': user_id,
            'include_activities_html': true
        }, _.bind(function (data) {
            this.add_user_profiles(data.profiles);
            callback(data);
        }, this), callback, {
            request_type: 'GET'
        });
    },

    search_for_feeds: function (query, callback) {
        this.make_request('/discover/autocomplete', {
            'query': query,
            'format': 'full',
            'v': 2
        }, callback, callback, {
            ajax_group: 'feed',
            request_type: 'GET'
        });
    },

    search_for_friends: function (query, callback) {
        this.make_request('/social/find_friends', { 'query': query }, callback, callback, {
            ajax_group: 'feed',
            request_type: 'GET'
        });
    },

    disconnect_social_service: function (service, callback) {
        this.make_request('/oauth/' + service + '_disconnect/', null, callback);
    },

    load_current_user_profile: function (callback) {
        this.make_request('/social/load_user_profile', null, _.bind(function (data) {
            this.user_profile.set(data.user_profile);
            callback(data);
        }, this), null, {
            request_type: 'GET'
        });
    },

    save_user_profile: function (data, callback) {
        this.make_request('/social/save_user_profile/', data, _.bind(function (response) {
            this.user_profile.set(response.user_profile);
            callback(response);
        }, this));
    },

    save_blurblog_settings: function (data, callback) {
        this.make_request('/social/save_blurblog_settings/', data, _.bind(function (response) {
            this.user_profile.set(response.user_profile);
            callback(response);
        }, this));
    },

    // ===================
    // = Folder Icons =
    // ===================

    get_folder_icon: function (folder_title) {
        return this.folder_icons[folder_title] || null;
    },

    save_folder_icon: function (folder_title, icon_type, icon_data, icon_color, icon_set, callback, error_callback) {
        this.make_request('/reader/save_folder_icon', {
            folder_title: folder_title,
            icon_type: icon_type,
            icon_data: icon_data,
            icon_color: icon_color,
            icon_set: icon_set || 'lucide'
        }, _.bind(function (response) {
            this.folder_icons = response.folder_icons || {};
            callback && callback(response);
        }, this), error_callback);
    },

    remove_folder_icon: function (folder_title, callback, error_callback) {
        this.save_folder_icon(folder_title, 'none', null, null, null, callback, error_callback);
    },

    // ===================
    // = Feed Icons =
    // ===================

    get_feed_icon: function (feed_id) {
        return this.feed_icons[feed_id] || null;
    },

    save_feed_icon: function (feed_id, icon_type, icon_data, icon_color, icon_set, callback, error_callback) {
        var self = this;
        this.make_request('/reader/save_feed_icon', {
            feed_id: feed_id,
            icon_type: icon_type,
            icon_data: icon_data,
            icon_color: icon_color,
            icon_set: icon_set
        }, function (response) {
            self.feed_icons = response.feed_icons || {};
            callback && callback(response);
        }, error_callback);
    },

    remove_feed_icon: function (feed_id, callback, error_callback) {
        this.save_feed_icon(feed_id, 'none', null, null, null, callback, error_callback);
    },

    // =============================
    // = Auto Mark Read Settings =
    // =============================

    get_feed_folders: function (feed_id) {
        // Find the immediate folder containing a given feed_id
        // Returns folder titles (not full nested paths) to match folder_auto_mark_read keys
        var folders = [];
        feed_id = parseInt(feed_id, 10);

        var search_collection = function (collection, current_folder_title) {
            if (!collection || !collection.each) return;

            collection.each(function (item) {
                if (item.is_feed && item.is_feed()) {
                    // This is a feed - check if it matches
                    // FeedInFolder stores the feed reference in item.feed
                    var item_feed_id = item.feed ? item.feed.id : item.get('feed_id');
                    if (item_feed_id === feed_id) {
                        // Return the immediate folder title, not the full path
                        folders.push(current_folder_title || '');
                    }
                } else if (item.is_folder && item.is_folder()) {
                    // This is a folder - recurse into it with this folder's title
                    var folder_title = item.get('folder_title') || '';
                    if (item.folders) {
                        search_collection(item.folders, folder_title);
                    }
                }
            });
        };

        // Start from the root folders collection
        if (this.folders) {
            search_collection(this.folders, '');
        }

        return folders;
    },

    get_folder_auto_mark_read: function (folder_title) {
        var setting = this.folder_auto_mark_read[folder_title];
        return setting ? setting.auto_mark_read_days : null;
    },

    save_feed_auto_mark_read: function (feed_id, days, callback, error_callback) {
        var self = this;
        var feed = this.get_feed(feed_id);
        this.make_request('/reader/save_feed_auto_mark_read', {
            feed_id: feed_id,
            auto_mark_read_days: days
        }, function (response) {
            if (response.code == 1 && feed) {
                if (days === null || days === '') {
                    feed.unset('auto_mark_read_days');
                } else {
                    feed.set('auto_mark_read_days', parseInt(days, 10));
                }
            }
            callback && callback(response);
        }, error_callback);
    },

    save_folder_auto_mark_read: function (folder_title, days, callback, error_callback) {
        var self = this;
        this.make_request('/reader/save_folder_auto_mark_read', {
            folder_title: folder_title,
            auto_mark_read_days: days
        }, function (response) {
            if (response.code == 1) {
                self.folder_auto_mark_read = response.folder_auto_mark_read || {};
            }
            callback && callback(response);
        }, error_callback);
    },

    get_auto_mark_read_settings: function (callback, error_callback) {
        var self = this;
        this.make_request('/reader/get_auto_mark_read_settings', {}, function (response) {
            if (response.code == 1) {
                self.folder_auto_mark_read = response.folder_auto_mark_read || {};
            }
            callback && callback(response);
        }, error_callback, { request_type: 'GET' });
    },

    save_dashboard_river: function (river_id, river_side, river_order, callback, error_callback) {
        this.make_request('/reader/save_dashboard_river', {
            river_id: river_id,
            river_side: river_side,
            river_order: river_order
        }, _.bind(function (response) {
            this.dashboard_rivers.reset(response.dashboard_rivers);
            callback && callback(response);
        }, this), error_callback);
    },

    remove_dashboard_river: function (river_id, river_side, river_order, callback, error_callback) {
        this.make_request('/reader/remove_dashboard_river', {
            river_id: river_id,
            river_side: river_side,
            river_order: river_order
        }, _.bind(function (response) {
            this.dashboard_rivers.reset(response.dashboard_rivers);
            callback && callback(response);
        }, this), error_callback);
    },

    follow_user: function (user_id, callback) {
        this.make_request('/social/follow', { 'user_id': user_id }, _.bind(function (data) {
            NEWSBLUR.log(["follow data", data]);
            this.user_profile.set(data.user_profile);
            var following_profile = this.following_profiles.detect(function (profile) {
                return profile.get('user_id') == data.follow_profile.user_id;
            });
            var follow_user;
            if (following_profile) {
                follow_user = following_profile.set(data.follow_profile);
            } else {
                this.following_profiles.add(data.follow_profile);
            }
            this.social_feeds.remove(data.follow_subscription);
            this.social_feeds.add(data.follow_subscription);
            callback(data);
        }, this));
    },

    unfollow_user: function (user_id, callback) {
        this.make_request('/social/unfollow', { 'user_id': user_id }, _.bind(function (data) {
            this.user_profile.set(data.user_profile);
            this.following_profiles.remove(function (profile) {
                return profile.get('user_id') == data.unfollow_profile.user_id;
            });
            this.social_feeds.remove(data.unfollow_profile.id);
            callback(data);
        }, this));
    },

    mute_user: function (user_id, callback) {
        this.make_request('/social/mute_user', { 'user_id': user_id }, _.bind(function (data) {
            this.user_profile.set(data.user_profile);
            callback(data);
        }, this));
    },

    unmute_user: function (user_id, callback) {
        this.make_request('/social/unmute_user', { 'user_id': user_id }, _.bind(function (data) {
            this.user_profile.set(data.user_profile);
            callback(data);
        }, this));
    },

    approve_follower: function (user_id, callback) {
        this.make_request('/social/approve_follower', { 'user_id': user_id }, _.bind(function (data) {
            callback(data);
        }, this));
    },

    ignore_follower: function (user_id, callback) {
        this.make_request('/social/ignore_follower', { 'user_id': user_id }, _.bind(function (data) {
            callback(data);
        }, this));
    },

    load_public_story_comments: function (story_id, feed_id, callback) {
        this.make_request('/social/public_comments', {
            'story_id': story_id,
            'feed_id': feed_id
        }, _.bind(function (data) {
            if (data.user_profiles) {
                this.add_user_profiles(data.user_profiles);
            }
            var comments = new NEWSBLUR.Collections.Comments(data.comments);
            callback(comments);
        }, this), null, { request_type: 'GET' });
    },

    fetch_payment_history: function (user_id, callback) {
        this.make_request('/profile/payment_history', {
            user_id: user_id
        }, callback, null, { request_type: 'GET' });
    },

    fetch_usage_billing_history: function (callback) {
        this.make_request('/profile/usage_billing_history', {}, callback, null, { request_type: 'GET' });
    },

    save_usage_billing_limit: function (limit, callback) {
        this.make_request('/profile/save_usage_billing_limit', { limit: limit }, callback);
    },

    cancel_usage_billing: function (callback) {
        this.make_request('/profile/cancel_usage_billing', {}, callback);
    },

    upgrade_premium: function (user_id, callback, error_callback) {
        this.make_request('/profile/upgrade_premium', {
            user_id: user_id
        }, callback, error_callback);
    },

    update_payment_history: function (user_id, callback, error_callback) {
        this.make_request('/profile/update_payment_history', {
            user_id: user_id
        }, callback, error_callback);
    },

    refund_premium: function (data, callback, error_callback) {
        this.make_request('/profile/refund_premium', data, callback, error_callback);
    },

    never_expire_premium: function (data, callback, error_callback) {
        this.make_request('/profile/never_expire_premium', data, callback, error_callback);
    },

    // assetmodel.js: staff only. GET shows an account's Listen usage, POST starts it over with a manual reset
    // (apps/listen/views.py listen_staff_usage).
    fetch_listen_staff_usage: function (user_id, callback, error_callback) {
        this.make_request('/listen/staff_usage', {
            user_id: user_id
        }, callback, error_callback, { request_type: 'GET' });
    },

    reset_listen_usage: function (user_id, callback, error_callback) {
        this.make_request('/listen/staff_usage', {
            user_id: user_id
        }, callback, error_callback);
    },

    // assetmodel.js: staff only. The team an account is on, and what staff change on it: action is seat_limit, plan,
    // comp or end_comp (apps/team/views.py staff_team). An action isn't retried, since the server refuses a repeat of a
    // comp or an end of one that went through.
    fetch_team_staff: function (user_id, callback, error_callback) {
        this.make_request('/team/staff', {
            user_id: user_id
        }, callback, error_callback, { request_type: 'GET' });
    },

    team_staff_action: function (action, data, callback, error_callback) {
        this.make_request('/team/staff/' + action, data, callback, error_callback, { retry: false });
    },

    // assetmodel.js: the team this account is on, or null (apps/team/views.py load_team).
    fetch_team: function (callback, error_callback) {
        this.make_request('/team/', {}, callback, error_callback, { request_type: 'GET' });
    },

    // assetmodel.js: one change to the team, named by its path under /team/ (apps/team/urls.py), which answers with
    // the team as it is now or with a reason and a message. Not retried, since sending an invite or a request to hand
    // the team over twice is not harmless.
    team_action: function (action, data, callback, error_callback) {
        this.make_request('/team/' + action, data, callback, error_callback, { retry: false });
    },

    // assetmodel.js: this account's personal email, the one a team that requires single sign-on asks for
    // (apps/team/sso_views.py personal_email), read each time the Account dialog opens (reader_account.js
    // fetch_personal_email) and never at page load. Adding and removing go through team_action, under
    // sso/personal_email/.
    fetch_personal_email: function (callback, error_callback) {
        this.make_request('/team/sso/personal_email', {}, callback, error_callback, { request_type: 'GET', retry: false });
    },

    // assetmodel.js: the team's single sign-on, as its owner or a manager reads it (apps/team/sso_views.py sso), for
    // the team dialog's Security tab (reader_team.js load_security). Read each time the tab opens, and again while a
    // test sign in is out. Changes go through team_action, under sso/.
    fetch_team_sso: function (team_id, callback, error_callback) {
        this.make_request('/team/sso', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    // assetmodel.js: a SAML provider's metadata chosen as a file, sent as one (apps/team/sso_views.py saml_save reads
    // metadata_file), with the rest of the save's params beside it. Answers as team_action does: the whole read, or a
    // reason and a message.
    upload_team_sso_saml: function (params, file, callback, error_callback) {
        var form = new FormData();
        _.each(params, function (value, name) {
            form.append(name, value);
        });
        form.append('metadata_file', file);
        $.ajax({
            url: '/team/sso/saml',
            type: 'POST',
            data: form,
            processData: false,
            contentType: false,
            success: callback,
            error: function (xhr) {
                if (error_callback) error_callback(xhr);
            }
        });
    },

    // assetmodel.js: Undo of a team's bulk mark as read or unread (apps/team/views.py undo_mark_read), from the notice
    // after the mark (reader.js undo_team_mark_read) and from the Activity tab (reader_team.js undo_mark_read). Exactly
    // one callback runs, once: callback with the server's answer when it put the sites back, or error_callback with
    // its refusal, or with null once the request has failed for good, however it failed: an error status, a timeout,
    // no connection, an answer that isn't the server's, a session the answer says is gone, or an abort. make_request
    // calls neither callback for the last two, so the request's end settles them. It isn't retried, since the server
    // claims an undo once, and it goes out at once rather than behind the reader's queued requests, so it never waits
    // on them.
    undo_team_mark_read: function (data, callback, error_callback) {
        var settled = false;
        var settle = function (response) {
            if (settled) return;
            settled = true;
            if (response && _.isNumber(response.code) && response.code >= 0) {
                callback(response);
            } else {
                error_callback(response && _.isNumber(response.code) ? response : null);
            }
        };
        this.make_request('/team/undo_mark_read', data, settle, function (response) {
            settle(response && _.isNumber(response.code) ? response : response && response.responseJSON);
        }, {
            retry: false,
            ajax_group: 'rapid',
            complete: function () { settle(null); }
        });
    },

    // assetmodel.js: the team's coverage as this person may see it, for the team dialog's Coverage tab
    // (apps/team/views.py coverage): who is assigned to each folder they see, what is still to read and who last read
    // it, and the folders called out.
    fetch_team_coverage: function (team_id, callback, error_callback) {
        this.make_request('/team/coverage', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    fetch_team_activity: function (team_id, page, callback, error_callback) {
        this.make_request('/team/activity', {
            team_id: team_id,
            page: page
        }, callback, error_callback, { request_type: 'GET' });
    },

    // assetmodel.js: the team dialog's Notifications tab (reader_team.js load_notifications): the rules of the folders
    // this person gets and the owner's limits (apps/team/views.py notifications), and who the team's notifications
    // reach (notification_checkup). Changes to them go through team_action.
    fetch_team_notifications: function (team_id, callback, error_callback) {
        this.make_request('/team/notifications', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    // assetmodel.js: with own, the asker's own row alone, for "Your checkup" in their notifications dialog
    // (views/team_notify_checkup_view.js, drawn by reader/reader_notifications.js make_checkup).
    fetch_team_notifications_checkup: function (team_id, callback, error_callback, own) {
        var data = own ? { team_id: team_id, own: 1 } : { team_id: team_id };
        this.make_request('/team/notifications/checkup', data, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    // assetmodel.js: about how many notifications a day a rule would send each teammate, for the rule editor
    // (apps/team/views.py notification_estimate), with the place, trigger and frequency the editor shows. Not retried:
    // the editor asks again only when what it shows changes (reader_team.js want_rule_estimate).
    fetch_team_notification_estimate: function (params, callback, error_callback) {
        this.make_request('/team/notifications/estimate', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    // assetmodel.js: what came of a test notification this person sent teammates (apps/team/views.py
    // notification_test), read again as its results come in (reader_team.js load_notify_test).
    fetch_team_notification_test: function (team_id, test_id, callback, error_callback) {
        this.make_request('/team/notifications/test', { team_id: team_id, test_id: test_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    // assetmodel.js: the team's channels, its Slack workspaces and whether Slack is offered (apps/team/views.py
    // channels), for the Channels group of the team dialog's Notifications tab and "Also post to" in its rule editor
    // (reader_team.js load_channels). Also read again while a test post is on its way. Changes go through team_action.
    fetch_team_channels: function (team_id, callback, error_callback) {
        this.make_request('/team/channels', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    // assetmodel.js: the Slack channels a team's workspace lists, for the picker (apps/team/views.py
    // channel_slack_channels). refresh reads them from Slack again rather than from the minute the server keeps them.
    fetch_team_slack_channels: function (team_id, workspace_id, refresh, callback, error_callback) {
        var data = { team_id: team_id, workspace_id: workspace_id };
        if (refresh) data.refresh = 'true';
        this.make_request('/team/channels/slack/channels', data, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    // assetmodel.js: the person's notification settings read again (GET /notifications/, apps/notifications/views.py
    // notifications_by_feed) and laid on the feed list's sites (take_feed_notifications), after the team dialog removed
    // a channel or a Slack workspace whose answer doesn't carry them, since a rule that only posted there went with it
    // (reader_team.js channels_removed).
    refresh_feed_notifications: function () {
        this.make_request('/notifications/', {}, _.bind(function (notifications_by_feed) {
            if (notifications_by_feed && !_.isNumber(notifications_by_feed.code)) this.take_feed_notifications(notifications_by_feed);
        }, this), function () {}, { request_type: 'GET', ajax_group: 'rapid' });
    },

    // assetmodel.js: the person's notification settings as the answer to a change of a team rule, or of their choice
    // on one, gives them (apps/team/views.py, notifications_by_feed from apps/team/notify_feedlist.py
    // feed_notifications), laid on the feed list's sites in place of what the feed list gave them. The map is the
    // person's whole map, every setting of their own and every team site the team's rules reach them on, so a site
    // it leaves out has none now and loses the fields it had. A team site carries notification_types,
    // notification_filter and notification_frequency while something is sent to them there, and always
    // team_notifications and notification_own. Only a site whose fields change hears of it, and a feed list row
    // draws none of them (views/feed_title_view.js changed), so the feed list isn't drawn again. Only the team
    // dialog calls this, so an account on no team never does.
    take_feed_notifications: function (notifications_by_feed) {
        if (!notifications_by_feed) return;
        var fields = ['notification_types', 'notification_filter', 'notification_frequency', 'team_notifications', 'notification_own'];
        this.feeds.each(function (feed) {
            var setting = notifications_by_feed[feed.id] || {};
            var changes = {};
            var gone = [];
            _.each(fields, function (field) {
                if (_.has(setting, field)) {
                    if (!_.isEqual(feed.get(field), setting[field])) changes[field] = setting[field];
                } else if (!_.isUndefined(feed.get(field))) {
                    gone.push(field);
                }
            });
            if (!_.isEmpty(changes)) feed.set(changes);
            _.each(gone, function (field) {
                feed.unset(field);
            });
        });
    },

    // assetmodel.js: the person's own choice on an optional team rule that reaches them (POST
    // /team/notifications/choice, apps/team/views.py notification_choice): change holds any of off, phone_off,
    // browser_off and email_off (common/team_notifications.js choice_change). The answer's notifications_by_feed is
    // laid on the feed list's sites, and what a team folder's banner keeps is let go, since the choice changes who the
    // rule reaches. callback hears the answer; error_callback the refusal's sentence, or null when the request failed.
    // One choice goes out at a time, so a later answer always holds the earlier choice: one asked for while another
    // is out is refused at once (returns false). Only a team site's controls call this, so an account on no team
    // never does.
    save_team_notify_choice: function (rule_id, change, callback, error_callback) {
        var team = this.team_root();
        if (!team || this.team_notify_choice_out) return false;
        this.team_notify_choice_out = true;
        // assetmodel.js: make_request calls neither callback for a lost session or an abort, so the request's end
        // settles it, as in undo_team_mark_read.
        var settled = false;
        var done = _.bind(function (response) {
            if (settled) return;
            settled = true;
            this.team_notify_choice_out = false;
            if (response && _.isNumber(response.code) && response.code >= 0) {
                this.take_feed_notifications(response.notifications_by_feed);
                this.forget_team_notify_summary();
                callback(response);
                return;
            }
            var message = response && (_.isString(response.message) ? response.message :
                response.responseJSON && response.responseJSON.message);
            error_callback(message || null);
        }, this);
        this.make_request('/team/notifications/choice', _.extend({ team_id: team.team_id, rule_id: rule_id }, change),
            done, done, { retry: false, complete: function () { done(null); } });
        return true;
    },

    // assetmodel.js: the team's rules and who they reach (GET /team/notifications and its checkup, apps/team/views.py
    // notifications and notification_checkup), for the notifications line of a team folder's banner
    // (views/story_titles_view.js team_notify_slot). Both are asked for together the first time a team folder's
    // banner draws and kept for TEAM_NOTIFY_KEEP_SECONDS, so other team folders opened meanwhile ask nothing. Returns
    // what is kept, {listing, checkup}, or null while it is still asked for or when the listing was refused or
    // failed, which is kept as long so the line stays away rather than being asked for at each folder. done hears
    // the answer when it comes, for the latest banner to wait for it only. The team dialog drops what is kept when
    // this page saves or removes a rule (forget_team_notify_summary). Only a team folder's banner asks, so an account
    // on no team never does.
    TEAM_NOTIFY_KEEP_SECONDS: 10 * 60,

    team_notify_summary: function (team_id, done) {
        var kept = this.team_notify_kept;
        if (kept && kept.team_id === team_id) {
            if (kept.asking) {
                kept.done = done;
                return null;
            }
            if ((new Date().getTime() - kept.at) / 1000 < this.TEAM_NOTIFY_KEEP_SECONDS) return kept.summary;
        }
        kept = this.team_notify_kept = { team_id: team_id, asking: true, done: done, summary: null, at: null };
        var answers = {};
        var answered = _.bind(function (name, answer) {
            answers[name] = answer;
            if (!_.has(answers, 'listing') || !_.has(answers, 'checkup') || this.team_notify_kept !== kept) return;
            var listing = answers.listing && answers.listing.code == 1 && _.isArray(answers.listing.rules) ? answers.listing : null;
            var checkup = answers.checkup && answers.checkup.code == 1 && _.isArray(answers.checkup.people) ? answers.checkup : null;
            kept.asking = false;
            kept.at = new Date().getTime();
            kept.summary = listing && { listing: listing, checkup: checkup };
            if (kept.done) kept.done(kept.summary);
            kept.done = null;
        }, this);
        this.fetch_team_notifications(team_id, function (answer) { answered('listing', answer); },
            function () { answered('listing', null); });
        this.fetch_team_notifications_checkup(team_id, function (answer) { answered('checkup', answer); },
            function () { answered('checkup', null); });
        return null;
    },

    // assetmodel.js: the team dialog changed a rule (reader/reader_team.js rule_saved and forget_unplaced_site_rules),
    // so the next team folder banner asks again. An answer still to come is let go. The story list hears it
    // (views/story_titles_view.js redraw_team_notify_line), so a banner on screen asks again at once.
    forget_team_notify_summary: function () {
        this.team_notify_kept = null;
        this.trigger('team_notify_forgotten');
    },

    // assetmodel.js: what an invite is for, open to anyone holding its token, signed in or not (apps/team/views.py
    // invite_preview), for the join screen (reader/reader_team_join.js).
    fetch_team_invite_preview: function (token, callback, error_callback) {
        this.make_request('/team/invite_preview', { token: token }, callback, error_callback, {
            request_type: 'GET', retry: false
        });
    },

    // assetmodel.js: the stories of these sites that are unread now, by site, each with its timestamp, newest first
    // or, for order 'oldest', oldest first (apps/reader/views.py unread_story_hashes), for an open list following a
    // whole team site marked or put back elsewhere (reader.js follow_team_bulk_change). The timestamps say how far
    // back a site's list reaches when it holds as many stories as the server lists.
    fetch_unread_story_hashes: function (feed_ids, order, callback) {
        this.make_request('/reader/unread_story_hashes', {
            feed_id: feed_ids,
            include_timestamps: true,
            order: order
        }, callback, null, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    // assetmodel.js: the team folders the feed list shows this person (apps/reader/views.py _team_folder_keys), the
    // team sites they read with the team with their read mode (team_sites, shared and read receipts), every team
    // site they get in any mode, personal ones among them (team_site_modes), who shares each shared one's read
    // state, and whose reads of each read receipts one the team records, for its "3 of 5 read"
    // (common/team_read_status.js). An account on no team has none of them (common/team_feed_list.js), and a feed
    // list from before team_site_modes leaves it null (team_site_mode).
    set_team_folders: function (subscriptions) {
        this.team_folders = subscriptions.team_folders || null;
        this.team_sites = subscriptions.team_sites || {};
        this.team_site_modes = subscriptions.team_site_modes || null;
        this.team_site_readers = subscriptions.team_site_readers || {};
        this.team_site_receivers = subscriptions.team_site_receivers || {};
        if (subscriptions.team_folders) {
            if (subscriptions.team_saved !== undefined) this.team_saved = subscriptions.team_saved;
            if (subscriptions.team_presence !== undefined) this.team_presence = subscriptions.team_presence || {};
            if (subscriptions.team_presence_hidden !== undefined) this.team_presence_hidden = !!subscriptions.team_presence_hidden;
            if (subscriptions.team_away_since !== undefined) this.team_away_since = subscriptions.team_away_since;
            if (subscriptions.team_away_hours !== undefined) this.team_away_hours = subscriptions.team_away_hours;
            if (subscriptions.team_handoffs !== undefined) this.team_handoffs = subscriptions.team_handoffs || {};
            if (subscriptions.team_time_off !== undefined) this.team_time_off = subscriptions.team_time_off || [];
        } else {
            this.team_saved = null;
            this.team_presence = {};
            this.team_presence_hidden = false;
            this.team_away_since = null;
            this.team_notices_unread = 0;
            this.team_handoffs = {};
            this.team_time_off = [];
        }
    },

    // assetmodel.js: active teammates who see feed_id on this team (all active members for a caller's private site,
    // or the union of effective audiences of the team folders holding feed_id).
    team_site_viewers: function (feed_id, is_private) {
        var team = this.team_root();
        if (!team) return [];
        var members = team.members || [];
        if (is_private || !this.is_team_site(feed_id)) {
            return NEWSBLUR.team_story_state.site_viewers({ members: members, is_private: true });
        }
        var feed = this.get_feed(feed_id);
        var root_title = this.team_root_title();
        var entries = [];
        if (feed && feed.folders) {
            _.each(feed.folders, _.bind(function (folder_collection) {
                var path = _.compact(folder_collection.parent_folder_names()).reverse();
                if (path[0] === root_title) {
                    var entry = this.team_folder_for_path(path);
                    if (entry) entries.push(entry);
                }
            }, this));
        }
        return NEWSBLUR.team_story_state.site_viewers({
            members: members,
            folder_entries: entries,
            is_private: false
        });
    },

    // assetmodel.js: the team folder entry holding feed_id (first match), for privacy notes and presence hints.
    team_folder_for_site: function (feed_id) {
        var feed = this.get_feed(feed_id);
        var root_title = this.team_root_title();
        if (!feed || !feed.folders || !root_title) return null;
        for (var i = 0; i < feed.folders.length; i++) {
            var path = _.compact(feed.folders[i].parent_folder_names()).reverse();
            if (path[0] === root_title) {
                var entry = this.team_folder_for_path(path);
                if (entry) return entry;
            }
        }
        return this.team_root();
    },

    // assetmodel.js: Reading together story actions (apps/team/story_views.py): claim, release, status, must_read,
    // acknowledge, react, comment, edit_comment, delete_comment, assign, unassign, assignment_done.
    team_story_action: function (action, data, callback, error_callback) {
        this.make_request('/team/stories/' + action, data || {}, callback, error_callback, { retry: false });
    },

    fetch_team_story_comments: function (story_hash, before, callback, error_callback) {
        var params = { story_hash: story_hash };
        if (before) params.before = before;
        this.make_request('/team/stories/comments', params, _.bind(function (data) {
            this.take_team_former_readers(data);
            if (callback) callback(data);
        }, this), error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    fetch_team_must_read: function (folder_id, page, callback, error_callback) {
        var params = { page: page || 1 };
        if (folder_id) params.folder_id = folder_id;
        this.make_request('/team/stories/must_read', params, _.bind(function (data) {
            this.take_team_former_readers(data);
            if (callback) callback(data);
        }, this), error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    fetch_team_notices: function (page, mark_seen, callback, error_callback) {
        var params = { page: page || 1 };
        if (mark_seen) params.mark_seen = 1;
        this.make_request('/team/notices', params, _.bind(function (data) {
            this.take_team_former_readers(data);
            if (data && typeof data.unread_count === 'number') {
                this.team_notices_unread = data.unread_count;
                this.feeds.trigger('team:notices_changed');
            }
            if (callback) callback(data);
        }, this), error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    mark_team_notices_seen: function (callback, error_callback) {
        this.make_request('/team/notices/seen', {}, _.bind(function (data) {
            this.team_notices_unread = 0;
            this.feeds.trigger('team:notices_changed');
            if (callback) callback(data);
        }, this), error_callback, { retry: false });
    },

    fetch_team_notice_choices: function (callback, error_callback) {
        this.make_request('/team/notices/choices', {}, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    save_team_notice_choices: function (choices, callback, error_callback) {
        this.make_request('/team/notices/choices', choices || {}, callback, error_callback, { retry: false });
    },

    fetch_team_board_stories: function (page, tag, untagged, callback, error_callback, first_load) {
        var self = this;
        var pre_callback = function (data) {
            if (data && data.team_saved) {
                self.team_saved = data.team_saved;
                self.feeds.trigger('team:saved_changed');
            }
            return self.load_feed_precallback(data, 'team:board', callback, first_load);
        };
        this.feed_id = 'team:board';
        var params = {
            page: page || 1,
            team: 1,
            order: this.view_setting('starred', 'order'),
            v: 2
        };
        if (tag) params.tag = tag;
        if (untagged) params.untagged = 1;
        this.make_request('/reader/starred_stories', params, pre_callback, error_callback, {
            ajax_group: (page > 1 ? 'feed_page' : 'feed'),
            request_type: 'GET'
        });
    },

    team_board_action: function (action, data, callback, error_callback) {
        this.make_request('/team/board/' + action, data || {}, _.bind(function (res) {
            if (res && res.team_saved) {
                this.team_saved = res.team_saved;
                this.feeds.trigger('team:saved_changed');
            }
            if (callback) callback(res);
        }, this), error_callback, { retry: false });
    },

    fetch_team_shares: function (page, callback, error_callback) {
        this.make_request('/team/shares', { page: page || 1 }, _.bind(function (data) {
            this.take_team_former_readers(data);
            if (callback) callback(data);
        }, this), error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    save_team_presence_hidden: function (hidden, callback, error_callback) {
        this.make_request('/team/presence', { hidden: hidden ? 1 : 0 }, _.bind(function (data) {
            if (data && data.code > 0) {
                this.team_presence_hidden = !!data.presence_hidden;
            }
            if (callback) callback(data);
        }, this), error_callback, { retry: false });
    },

    fetch_team_while_away: function (since, callback, error_callback) {
        var params = {};
        if (since) params.since = since;
        this.make_request('/team/while_away', params, _.bind(function (data) {
            this.take_team_former_readers(data);
            if (callback) callback(data);
        }, this), error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    dismiss_team_while_away: function (callback, error_callback) {
        this.make_request('/team/while_away/dismiss', {}, _.bind(function (data) {
            this.team_away_since = null;
            if (callback) callback(data);
        }, this), error_callback, { retry: false });
    },

    save_team_away_hours: function (hours, callback, error_callback) {
        this.make_request('/team/while_away/settings', { away_hours: hours }, _.bind(function (data) {
            if (data && data.code > 0) {
                this.team_away_hours = data.away_hours;
            }
            if (callback) callback(data);
        }, this), error_callback, { retry: false });
    },

    // assetmodel.js: Coverage and schedules endpoints (Step 18: apps/team/views.py, story_views.py).
    fetch_team_coverage_trend: function (team_id, folder_id, callback, error_callback) {
        this.make_request('/team/coverage/trend', { team_id: team_id, folder_id: folder_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    save_team_schedule: function (params, callback, error_callback) {
        this.make_request('/team/schedules/save', params || {}, callback, error_callback, { retry: false });
    },

    delete_team_schedule: function (team_id, folder_id, callback, error_callback) {
        var params = { team_id: team_id };
        if (folder_id !== null && folder_id !== undefined) params.folder_id = folder_id;
        this.make_request('/team/schedules/delete', params, callback, error_callback, { retry: false });
    },

    turn_team_rotation: function (team_id, folder_id, to_user_id, callback, error_callback) {
        var params = { team_id: team_id };
        if (folder_id !== null && folder_id !== undefined) params.folder_id = folder_id;
        if (to_user_id) params.to_user_id = to_user_id;
        this.make_request('/team/schedules/turn', params, callback, error_callback, { retry: false });
    },

    save_team_time_off: function (params, callback, error_callback) {
        this.make_request('/team/time_off/save', params || {}, callback, error_callback, { retry: false });
    },

    end_team_time_off: function (params, callback, error_callback) {
        this.make_request('/team/time_off/end', params || {}, callback, error_callback, { retry: false });
    },

    add_team_handoff: function (team_id, folder_id, text, callback, error_callback) {
        this.make_request('/team/handoffs/add', { team_id: team_id, folder_id: folder_id, text: text }, _.bind(function (data) {
            if (data && data.code > 0 && data.note) {
                this.team_handoffs = this.team_handoffs || {};
                this.team_handoffs[String(folder_id)] = data.note;
            }
            if (callback) callback(data);
        }, this), error_callback, { retry: false });
    },

    fetch_team_handoffs: function (team_id, folder_id, page, callback, error_callback) {
        this.make_request('/team/handoffs', { team_id: team_id, folder_id: folder_id, page: page || 1 }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    delete_team_handoff: function (team_id, note_id, callback, error_callback) {
        this.make_request('/team/handoffs/delete', { team_id: team_id, note_id: note_id }, _.bind(function (data) {
            if (data && data.code > 0 && data.folder_id) {
                this.team_handoffs = this.team_handoffs || {};
                if (data.latest) {
                    this.team_handoffs[String(data.folder_id)] = data.latest;
                } else {
                    delete this.team_handoffs[String(data.folder_id)];
                }
            }
            if (callback) callback(data);
        }, this), error_callback, { retry: false });
    },

    save_team_schedule_notice_choices: function (choices, callback, error_callback) {
        this.make_request('/team/notices/schedule_choices', choices || {}, callback, error_callback, { retry: false });
    },

    save_team_coverage_report: function (team_id, on, callback, error_callback) {
        this.make_request('/team/coverage/report', { team_id: team_id, on: on ? 1 : 0 }, callback, error_callback, { retry: false });
    },

    // assetmodel.js: Step 19 (Alerts and delivery) endpoints — team alert settings (dedup + broken feeds),
    // team/personal quiet hours, keyword/spike alerts, additional channel providers, and delivery log + replay.
    fetch_team_alert_settings: function (team_id, callback, error_callback) {
        this.make_request('/team/alerts/settings', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_alert_settings: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        if (_.isArray(params.broken_feed_channel_ids) && !params.broken_feed_channel_ids.length) {
            params.broken_feed_channel_ids = '';
        }
        this.make_request('/team/alerts/settings', params, callback, error_callback, { retry: false });
    },

    fetch_team_quiet_hours: function (team_id, callback, error_callback) {
        this.make_request('/team/quiet_hours', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_quiet_hours: function (team_id, scope, data, callback, error_callback) {
        var endpoint = scope === 'team' ? '/team/quiet_hours/team' : '/team/quiet_hours/personal';
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request(endpoint, params, callback, error_callback, { retry: false });
    },

    fetch_team_keyword_alerts: function (team_id, callback, error_callback) {
        this.make_request('/team/keyword_alerts', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_keyword_alert: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/keyword_alerts/save', params, callback, error_callback, { retry: false });
    },

    delete_team_keyword_alert: function (team_id, alert_id, callback, error_callback) {
        this.make_request('/team/keyword_alerts/delete', { team_id: team_id, alert_id: alert_id }, callback, error_callback, { retry: false });
    },

    connect_team_channel_provider: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/channels/provider', params, callback, error_callback, { retry: false });
    },

    fetch_team_channel_deliveries: function (team_id, channel_id, callback, error_callback) {
        this.make_request('/team/channels/deliveries', { team_id: team_id, channel_id: channel_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    replay_team_channel_delivery: function (team_id, channel_id, delivery_id, callback, error_callback) {
        this.make_request('/team/channels/deliveries/replay', {
            team_id: team_id,
            channel_id: channel_id,
            delivery_id: delivery_id
        }, callback, error_callback, { retry: false });
    },

    // assetmodel.js: Step 20 (Digests and reports) endpoints — team branding & Enterprise White Label,
    // scheduled email digests + preview + send + stats, AI daily team briefing, weekly reports, and
    // per-folder external publishing (public page, RSS/JSON feed, intranet widget).
    load_team_branding: function (team_id, callback, error_callback) {
        this.make_request('/team/branding', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_branding: function (team_id, data, callback, error_callback) {
        var is_form_data = typeof FormData !== 'undefined' && data instanceof FormData;
        var has_file = !is_form_data && data && data.logo && typeof data.logo !== 'string';
        if (is_form_data || has_file) {
            var form = is_form_data ? data : new FormData();
            if (!is_form_data) {
                form.append('team_id', team_id);
                _.each(data, function (val, key) {
                    if (val === undefined || val === null) return;
                    if (key === 'logo') {
                        form.append('logo', val);
                    } else if (typeof val === 'boolean') {
                        form.append(key, val ? '1' : '0');
                    } else {
                        form.append(key, String(val));
                    }
                });
            }
            $.ajax({
                url: '/team/branding',
                type: 'POST',
                data: form,
                processData: false,
                contentType: false,
                success: function (res) {
                    if (res && res.code < 0 && error_callback) {
                        error_callback(res);
                    } else if (callback) {
                        callback(res);
                    }
                },
                error: function (xhr) {
                    if (error_callback) error_callback(xhr);
                }
            });
            return;
        }
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/branding', params, callback, error_callback, { retry: false });
    },

    load_team_digests: function (team_id, callback, error_callback) {
        this.make_request('/team/digests', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_digest: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/digests/save', params, callback, error_callback, { retry: false });
    },

    delete_team_digest: function (team_id, digest_id, callback, error_callback) {
        this.make_request('/team/digests/delete', {
            team_id: team_id,
            digest_id: digest_id
        }, callback, error_callback, { retry: false });
    },

    preview_team_digest: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/digests/preview', params, callback, error_callback, {
            ajax_group: 'rapid', retry: false, timeout: 30000
        });
    },

    send_team_digest: function (team_id, digest_id, callback, error_callback) {
        this.make_request('/team/digests/send', {
            team_id: team_id,
            digest_id: digest_id
        }, callback, error_callback, { retry: false, timeout: 30000 });
    },

    load_team_digest_stats: function (team_id, digest_id, callback, error_callback) {
        this.make_request('/team/digests/stats', {
            team_id: team_id,
            digest_id: digest_id
        }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    load_team_briefing: function (team_id, callback, error_callback) {
        this.make_request('/team/briefing', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_briefing_settings: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/briefing/settings', params, callback, error_callback, { retry: false });
    },

    generate_team_briefing: function (team_id, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        var params = _.extend({ team_id: team_id }, options || {});
        this.make_request('/team/briefing/generate', params, callback, error_callback, {
            ajax_group: 'rapid', retry: false, timeout: 60000
        });
    },

    load_team_weekly_report: function (team_id, days, callback, error_callback) {
        if (_.isFunction(days)) {
            error_callback = callback;
            callback = days;
            days = 7;
        }
        this.make_request('/team/reports/weekly', {
            team_id: team_id,
            days: days || 7
        }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    load_team_folder_publish: function (team_id, folder_id, callback, error_callback) {
        if (_.isFunction(folder_id)) {
            error_callback = callback;
            callback = folder_id;
            folder_id = null;
        }
        var params = { team_id: team_id };
        if (folder_id !== null && folder_id !== undefined && folder_id !== '') {
            params.folder_id = folder_id;
        }
        this.make_request('/team/folders/publish', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_folder_publish: function (team_id, folder_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id, folder_id: folder_id }, data || {});
        this.make_request('/team/folders/publish', params, callback, error_callback, { retry: false });
    },

    rotate_team_folder_publish: function (team_id, folder_id, surface, callback, error_callback) {
        this.make_request('/team/folders/publish/rotate', {
            team_id: team_id,
            folder_id: folder_id,
            surface: surface
        }, callback, error_callback, { retry: false });
    },

    // assetmodel.js: Step 21 (Sources) endpoints — Team Library & flat-team Suggestions, Team Newsletter Addresses,
    // Page Change Watchers & Shared Web Feeds, Google Alerts & OPML import/export, Starter Folders & Folder
    // Suggestions, Reddit/YouTube/Podcast media sources, and team-searchable podcast/video transcripts.
    load_team_library: function (team_id, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        var params = { team_id: team_id };
        if (options && options.q) params.q = options.q;
        if (options && options.category) params.category = options.category;
        if (options && options.status) params.status = options.status;
        this.make_request('/team/library', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    submit_team_library_site: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/library/submit', params, callback, error_callback, { retry: false });
    },

    remove_team_library_site: function (team_id, entry_id, callback, error_callback) {
        this.make_request('/team/library/remove', {
            team_id: team_id,
            entry_id: entry_id
        }, callback, error_callback, { retry: false });
    },

    add_team_library_site_to_folder: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/library/add_to_folder', params, callback, error_callback, { retry: false });
    },

    suggest_team_site: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/suggestions/create', params, callback, error_callback, { retry: false });
    },

    resolve_team_suggestion: function (team_id, suggestion_id, decision, folder_id, callback, error_callback) {
        if (_.isFunction(folder_id)) {
            error_callback = callback;
            callback = folder_id;
            folder_id = null;
        }
        var params = {
            team_id: team_id,
            suggestion_id: suggestion_id,
            decision: decision
        };
        if (folder_id !== null && folder_id !== undefined && folder_id !== '') {
            params.folder_id = folder_id;
        }
        this.make_request('/team/suggestions/resolve', params, callback, error_callback, { retry: false });
    },

    load_team_newsletters: function (team_id, callback, error_callback) {
        this.make_request('/team/newsletters', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_newsletter: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/newsletters/save', params, callback, error_callback, { retry: false });
    },

    rotate_team_newsletter: function (team_id, address_id, callback, error_callback) {
        this.make_request('/team/newsletters/rotate', {
            team_id: team_id,
            address_id: address_id
        }, callback, error_callback, { retry: false });
    },

    delete_team_newsletter: function (team_id, address_id, callback, error_callback) {
        this.make_request('/team/newsletters/delete', {
            team_id: team_id,
            address_id: address_id
        }, callback, error_callback, { retry: false });
    },

    load_team_watchers: function (team_id, callback, error_callback) {
        this.make_request('/team/watchers', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_watcher: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/watchers/save', params, callback, error_callback, { retry: false });
    },

    delete_team_watcher: function (team_id, watcher_id, callback, error_callback) {
        this.make_request('/team/watchers/delete', {
            team_id: team_id,
            watcher_id: watcher_id
        }, callback, error_callback, { retry: false });
    },

    check_team_watcher: function (team_id, watcher_id, callback, error_callback) {
        this.make_request('/team/watchers/check', {
            team_id: team_id,
            watcher_id: watcher_id
        }, callback, error_callback, { retry: false, timeout: 30000 });
    },

    share_team_webfeed: function (team_id, feed_id, folder_id, callback, error_callback) {
        if (_.isFunction(folder_id)) {
            error_callback = callback;
            callback = folder_id;
            folder_id = null;
        }
        var params = { team_id: team_id, feed_id: feed_id };
        if (folder_id !== null && folder_id !== undefined && folder_id !== '') {
            params.folder_id = folder_id;
        }
        this.make_request('/team/webfeeds/share', params, callback, error_callback, { retry: false });
    },

    import_team_google_alerts: function (team_id, data, callback, error_callback) {
        var is_form_data = typeof FormData !== 'undefined' && data instanceof FormData;
        var has_file = !is_form_data && data && data.file && typeof data.file !== 'string';
        if (is_form_data || has_file) {
            var form = is_form_data ? data : new FormData();
            if (!is_form_data) {
                form.append('team_id', team_id);
                _.each(data, function (val, key) {
                    if (val === undefined || val === null || val === '') return;
                    if (key === 'file') {
                        form.append('file', val);
                    } else {
                        form.append(key, String(val));
                    }
                });
            }
            $.ajax({
                url: '/team/imports/google_alerts',
                type: 'POST',
                data: form,
                processData: false,
                contentType: false,
                success: function (res) {
                    if (res && res.code < 0 && error_callback) {
                        error_callback(res);
                    } else if (callback) {
                        callback(res);
                    }
                },
                error: function (xhr) {
                    if (error_callback) error_callback(xhr);
                }
            });
            return;
        }
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/imports/google_alerts', params, callback, error_callback, {
            retry: false, timeout: 60000
        });
    },

    import_team_opml: function (team_id, data, callback, error_callback) {
        var is_form_data = typeof FormData !== 'undefined' && data instanceof FormData;
        var file_obj = !is_form_data && data && (data.opml || data.file);
        var has_file = !!(file_obj && typeof file_obj !== 'string');
        if (is_form_data || has_file) {
            var form = is_form_data ? data : new FormData();
            if (!is_form_data) {
                form.append('team_id', team_id);
                _.each(data, function (val, key) {
                    if (val === undefined || val === null || val === '') return;
                    if (key === 'opml' || key === 'file') {
                        form.append('opml', val);
                    } else {
                        form.append(key, String(val));
                    }
                });
            }
            $.ajax({
                url: '/team/opml/import',
                type: 'POST',
                data: form,
                processData: false,
                contentType: false,
                success: function (res) {
                    if (res && res.code < 0 && error_callback) {
                        error_callback(res);
                    } else if (callback) {
                        callback(res);
                    }
                },
                error: function (xhr) {
                    if (error_callback) error_callback(xhr);
                }
            });
            return;
        }
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/opml/import', params, callback, error_callback, {
            retry: false, timeout: 60000
        });
    },

    load_team_starter_folders: function (team_id, callback, error_callback) {
        this.make_request('/team/starter_folders', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    install_team_starter_folder: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/starter_folders/install', params, callback, error_callback, {
            retry: false, timeout: 60000
        });
    },

    load_team_folder_suggestions: function (team_id, folder_id, limit, callback, error_callback) {
        if (_.isFunction(limit)) {
            error_callback = callback;
            callback = limit;
            limit = 12;
        }
        this.make_request('/team/folders/suggestions', {
            team_id: team_id,
            folder_id: folder_id,
            limit: limit || 12
        }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    add_team_media_source: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/sources/add_media', params, callback, error_callback, { retry: false });
    },

    transcribe_team_story: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/transcripts/transcribe', params, callback, error_callback, {
            retry: false, timeout: 60000
        });
    },

    search_team_transcripts: function (team_id, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        var params = { team_id: team_id };
        if (options && options.q) params.q = options.q;
        if (options && options.folder_id !== undefined && options.folder_id !== null && options.folder_id !== '') {
            params.folder_id = options.folder_id;
        }
        if (options && options.media_kind) params.media_kind = options.media_kind;
        if (options && options.limit) params.limit = options.limit;
        this.make_request('/team/transcripts/search', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    // assetmodel.js: Step 22 (Search and AI, Section 16) endpoints — shared AI prompt filters, folder Ask AI,
    // team-cached story translation, unified team archive search, shared saved searches, entity trackers,
    // pooled AI & Listen usage breakdown, and Bring Your Own AI Key (BYOK).
    load_team_ai_prompts: function (team_id, folder_id, callback, error_callback) {
        if (_.isFunction(folder_id)) {
            error_callback = callback;
            callback = folder_id;
            folder_id = null;
        }
        var params = { team_id: team_id };
        if (folder_id !== undefined && folder_id !== null && folder_id !== '') {
            params.folder_id = folder_id;
        }
        this.make_request('/team/ai/prompts', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_ai_prompt: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/ai/prompts/save', params, callback, error_callback, { retry: false });
    },

    delete_team_ai_prompt: function (team_id, filter_id, callback, error_callback) {
        this.make_request('/team/ai/prompts/delete', {
            team_id: team_id,
            filter_id: filter_id
        }, callback, error_callback, { retry: false });
    },

    load_team_folder_asks: function (team_id, folder_id, callback, error_callback) {
        if (_.isFunction(folder_id)) {
            error_callback = callback;
            callback = folder_id;
            folder_id = null;
        }
        var params = { team_id: team_id };
        if (folder_id !== undefined && folder_id !== null && folder_id !== '') {
            params.folder_id = folder_id;
        }
        this.make_request('/team/ai/ask', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    run_team_folder_ask: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/ai/ask/run', params, callback, error_callback, {
            retry: false, timeout: 60000
        });
    },

    delete_team_folder_ask: function (team_id, ask_id, callback, error_callback) {
        this.make_request('/team/ai/ask/delete', {
            team_id: team_id,
            ask_id: ask_id
        }, callback, error_callback, { retry: false });
    },

    load_team_story_translations: function (team_id, story_hash, callback, error_callback) {
        if (_.isFunction(story_hash)) {
            error_callback = callback;
            callback = story_hash;
            story_hash = '';
        }
        var params = { team_id: team_id };
        if (story_hash) params.story_hash = story_hash;
        this.make_request('/team/ai/translate', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    translate_team_story: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/ai/translate/run', params, callback, error_callback, {
            retry: false, timeout: 60000
        });
    },

    search_team_archive: function (team_id, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        var params = { team_id: team_id };
        if (options && options.q !== undefined) params.q = options.q;
        if (options && options.folder_id !== undefined && options.folder_id !== null && options.folder_id !== '') {
            params.folder_id = options.folder_id;
        }
        if (options && options.days !== undefined && options.days !== null && options.days !== '') {
            params.days = options.days;
        }
        if (options && options.include_transcripts !== undefined) {
            params.include_transcripts = options.include_transcripts ? 1 : 0;
        }
        if (options && options.limit) params.limit = options.limit;
        this.make_request('/team/search', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    load_team_saved_searches: function (team_id, callback, error_callback) {
        this.make_request('/team/saved_searches', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_saved_search: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/saved_searches/save', params, callback, error_callback, { retry: false });
    },

    delete_team_saved_search: function (team_id, search_id, callback, error_callback) {
        this.make_request('/team/saved_searches/delete', {
            team_id: team_id,
            search_id: search_id
        }, callback, error_callback, { retry: false });
    },

    load_team_entity_trackers: function (team_id, kind, callback, error_callback) {
        if (_.isFunction(kind)) {
            error_callback = callback;
            callback = kind;
            kind = '';
        }
        var params = { team_id: team_id };
        if (kind) params.kind = kind;
        this.make_request('/team/trackers', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_entity_tracker: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/trackers/save', params, callback, error_callback, { retry: false });
    },

    delete_team_entity_tracker: function (team_id, tracker_id, callback, error_callback) {
        this.make_request('/team/trackers/delete', {
            team_id: team_id,
            tracker_id: tracker_id
        }, callback, error_callback, { retry: false });
    },

    load_team_entity_matches: function (team_id, tracker_id, days, callback, error_callback) {
        if (_.isFunction(days)) {
            error_callback = callback;
            callback = days;
            days = 30;
        }
        this.make_request('/team/trackers/matches', {
            team_id: team_id,
            tracker_id: tracker_id,
            days: days || 30
        }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    load_team_usage_breakdown: function (team_id, days, callback, error_callback) {
        if (_.isFunction(days)) {
            error_callback = callback;
            callback = days;
            days = 30;
        }
        this.make_request('/team/usage', {
            team_id: team_id,
            days: days || 30
        }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    load_team_ai_keys: function (team_id, callback, error_callback) {
        this.make_request('/team/ai/keys', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_ai_key: function (team_id, data, callback, error_callback) {
        var params = _.extend({ team_id: team_id }, data || {});
        this.make_request('/team/ai/keys/save', params, callback, error_callback, { retry: false });
    },

    delete_team_ai_key: function (team_id, provider, callback, error_callback) {
        this.make_request('/team/ai/keys/delete', {
            team_id: team_id,
            provider: provider
        }, callback, error_callback, { retry: false });
    },

    test_team_ai_key: function (team_id, provider, callback, error_callback) {
        this.make_request('/team/ai/keys/test', {
            team_id: team_id,
            provider: provider
        }, callback, error_callback, { retry: false, timeout: 30000 });
    },

    // assetmodel.js: Step 23 (Admin and security, Section 17) endpoints — invite preselections, Team Groups &
    // Enterprise IdP sync, Client Workspaces, Usage Dashboard, Premium Team Google/Microsoft OIDC, built-in
    // TOTP 2FA enrollment/policy, and Enterprise Compliance Suite (SIEM, sign-in history, IP allowlist, retention).
    invite_team: function (team_id, emails, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        options = options || {};
        var params = {
            team_id: team_id,
            emails: emails,
            role: options.role || 'member'
        };
        if (_.isArray(options.folder_ids) && options.folder_ids.length) {
            params['folder_ids[]'] = options.folder_ids;
        }
        if (_.isArray(options.group_ids) && options.group_ids.length) {
            params['group_ids[]'] = options.group_ids;
        }
        this.make_request('/team/invite', params, callback, error_callback, { retry: false });
    },

    load_team_groups: function (team_id, callback, error_callback) {
        this.make_request('/team/groups', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_group: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            name: data.name || '',
            description: data.description || '',
            members_present: 1,
            folders_present: 1
        };
        if (data.group_id) params.group_id = data.group_id;
        if (_.isArray(data.member_ids) && data.member_ids.length) {
            params['member_ids[]'] = data.member_ids;
        }
        if (_.isArray(data.folder_ids) && data.folder_ids.length) {
            params['folder_ids[]'] = data.folder_ids;
        }
        this.make_request('/team/groups/save', params, callback, error_callback, { retry: false });
    },

    delete_team_group: function (team_id, group_id, callback, error_callback) {
        this.make_request('/team/groups/delete', {
            team_id: team_id,
            group_id: group_id
        }, callback, error_callback, { retry: false });
    },

    sync_team_idp_groups: function (team_id, groups_json, callback, error_callback) {
        var raw = _.isString(groups_json) ? groups_json : JSON.stringify(groups_json || []);
        this.make_request('/team/groups/idp_sync', {
            team_id: team_id,
            groups_json: raw
        }, callback, error_callback, { retry: false, timeout: 30000 });
    },

    load_team_workspaces: function (team_id, callback, error_callback) {
        this.make_request('/team/workspaces', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_workspace: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            name: data.name || '',
            client_name: data.client_name || '',
            description: data.description || '',
            color: data.color || ''
        };
        if (data.workspace_id) params.workspace_id = data.workspace_id;
        if (_.isArray(data.folder_ids) && data.folder_ids.length) {
            params['folder_ids[]'] = data.folder_ids;
        }
        if (_.isArray(data.channel_ids) && data.channel_ids.length) {
            params['channel_ids[]'] = data.channel_ids;
        }
        if (_.isArray(data.member_ids) && data.member_ids.length) {
            params['member_ids[]'] = data.member_ids;
        }
        if (_.isArray(data.group_ids) && data.group_ids.length) {
            params['group_ids[]'] = data.group_ids;
        }
        this.make_request('/team/workspaces/save', params, callback, error_callback, { retry: false });
    },

    delete_team_workspace: function (team_id, workspace_id, callback, error_callback) {
        this.make_request('/team/workspaces/delete', {
            team_id: team_id,
            workspace_id: workspace_id
        }, callback, error_callback, { retry: false });
    },

    load_team_usage_dashboard: function (team_id, days, callback, error_callback) {
        if (_.isFunction(days)) {
            error_callback = callback;
            callback = days;
            days = 30;
        }
        this.make_request('/team/usage_dashboard', {
            team_id: team_id,
            days: days || 30
        }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    load_team_auth_security: function (team_id, callback, error_callback) {
        this.make_request('/team/security/auth', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_social_oidc: function (team_id, data, callback, error_callback) {
        data = data || {};
        this.make_request('/team/security/social_oidc', {
            team_id: team_id,
            provider: data.provider || '',
            domain: data.domain || '',
            tenant_id: data.tenant_id || ''
        }, callback, error_callback, { retry: false });
    },

    save_team_require_two_factor: function (team_id, required, callback, error_callback) {
        this.make_request('/team/security/two_factor/require', {
            team_id: team_id,
            required: required ? '1' : '0'
        }, callback, error_callback, { retry: false });
    },

    start_two_factor_enrollment: function (callback, error_callback) {
        this.make_request('/team/security/two_factor/start', {}, callback, error_callback, { retry: false });
    },

    confirm_two_factor_enrollment: function (code, callback, error_callback) {
        this.make_request('/team/security/two_factor/confirm', { code: code }, callback, error_callback, { retry: false });
    },

    disable_two_factor: function (code, callback, error_callback) {
        this.make_request('/team/security/two_factor/disable', { code: code }, callback, error_callback, { retry: false });
    },

    load_team_compliance: function (team_id, callback, error_callback) {
        this.make_request('/team/compliance', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_siem_stream: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            endpoint_url: data.endpoint_url || '',
            format: data.format || 'json',
            enabled: data.enabled === false ? '0' : '1'
        };
        if (data.auth_token !== undefined && data.auth_token !== null && String(data.auth_token).trim() !== '') {
            params.auth_token = String(data.auth_token).trim();
        }
        this.make_request('/team/compliance/siem/save', params, callback, error_callback, { retry: false });
    },

    delete_team_siem_stream: function (team_id, callback, error_callback) {
        this.make_request('/team/compliance/siem/delete', { team_id: team_id }, callback, error_callback, { retry: false });
    },

    test_team_siem_stream: function (team_id, callback, error_callback) {
        this.make_request('/team/compliance/siem/test', { team_id: team_id }, callback, error_callback, {
            retry: false, timeout: 30000
        });
    },

    load_team_sign_in_history: function (team_id, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        options = options || {};
        var params = {
            team_id: team_id,
            limit: options.limit || 100
        };
        if (options.user_id !== undefined && options.user_id !== null && options.user_id !== '') {
            params.user_id = options.user_id;
        }
        this.make_request('/team/compliance/sign_ins', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_ip_allowlist: function (team_id, cidrs, callback, error_callback) {
        var raw = _.isArray(cidrs) ? cidrs.join('\n') : String(cidrs === undefined || cidrs === null ? '' : cidrs);
        this.make_request('/team/compliance/ip_allowlist', {
            team_id: team_id,
            cidrs: raw
        }, callback, error_callback, { retry: false });
    },

    save_team_retention: function (team_id, retention_days, callback, error_callback) {
        this.make_request('/team/compliance/retention', {
            team_id: team_id,
            retention_days: retention_days === null || retention_days === undefined || retention_days === '' ? 'forever' : String(retention_days)
        }, callback, error_callback, { retry: false });
    },

    // assetmodel.js: Step 24 (More billing, Section 18) endpoints — Invoice & PO billing profile,
    // structured Tax IDs on invoices, Purchase Orders, and printable Team Receipts.
    load_team_billing_invoices: function (team_id, callback, error_callback) {
        this.make_request('/team/billing/invoices', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    save_team_billing_profile: function (team_id, data, callback, error_callback) {
        data = data || {};
        this.make_request('/team/billing/profile', {
            team_id: team_id,
            company_name: data.company_name || '',
            billing_email: data.billing_email || '',
            billing_address: data.billing_address || '',
            po_number: data.po_number || '',
            billing_method: data.billing_method || 'card',
            net_days: String(data.net_days || 30),
            notes: data.notes || ''
        }, callback, error_callback, { retry: false });
    },

    add_team_tax_id: function (team_id, tax_type, value, callback, error_callback) {
        this.make_request('/team/billing/tax_ids/add', {
            team_id: team_id,
            tax_type: tax_type || '',
            value: value || ''
        }, callback, error_callback, { retry: false });
    },

    delete_team_tax_id: function (team_id, tax_id, callback, error_callback) {
        this.make_request('/team/billing/tax_ids/delete', {
            team_id: team_id,
            tax_id: tax_id
        }, callback, error_callback, { retry: false });
    },

    create_team_purchase_order: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            po_number: data.po_number || '',
            seat_count: String(data.seat_count || 1),
            billing_months: String(data.billing_months || 12),
            net_days: String(data.net_days || 30),
            notes: data.notes || ''
        };
        if (data.company_name !== undefined && data.company_name !== null && String(data.company_name).trim() !== '') {
            params.company_name = String(data.company_name);
        }
        if (data.billing_email !== undefined && data.billing_email !== null && String(data.billing_email).trim() !== '') {
            params.billing_email = String(data.billing_email);
        }
        if (data.billing_address !== undefined && data.billing_address !== null && String(data.billing_address).trim() !== '') {
            params.billing_address = String(data.billing_address);
        }
        this.make_request('/team/billing/po/create', params, callback, error_callback, {
            retry: false, timeout: 30000
        });
    },

    void_team_purchase_order: function (team_id, po_id, callback, error_callback) {
        this.make_request('/team/billing/po/void', {
            team_id: team_id,
            po_id: po_id
        }, callback, error_callback, { retry: false });
    },

    // assetmodel.js: Step 25 (Integrations, Section 19) endpoints — Team API keys, MCP/CLI config,
    // outbound story connectors (Jira/Linear/Asana/Trello/Notion/Google Sheets/Salesforce/HubSpot),
    // Zapier/IFTTT/n8n REST hooks, Microsoft Teams Workflows channels, and On-Duty .ics calendar feed.
    load_team_integrations: function (team_id, callback, error_callback) {
        this.make_request('/team/integrations', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    create_team_api_key: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            name: data.name || ''
        };
        if (_.isArray(data.scopes) && data.scopes.length) {
            params['scopes[]'] = data.scopes;
        } else {
            params['scopes[]'] = ['read'];
        }
        if (_.isArray(data.folder_ids) && data.folder_ids.length) {
            params['folder_ids[]'] = data.folder_ids;
        }
        this.make_request('/team/integrations/api_keys/create', params, callback, error_callback, { retry: false });
    },

    revoke_team_api_key: function (team_id, key_id, callback, error_callback) {
        this.make_request('/team/integrations/api_keys/revoke', {
            team_id: team_id,
            key_id: key_id
        }, callback, error_callback, { retry: false });
    },

    save_team_connector: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            provider: data.provider || '',
            name: data.name || '',
            enabled: data.enabled === false ? '0' : '1',
            config_json: typeof data.config_json === 'string' ? data.config_json : JSON.stringify(data.config || {}),
            credentials_json: typeof data.credentials_json === 'string' ? data.credentials_json : JSON.stringify(data.credentials || {})
        };
        if (data.connector_id) {
            params.connector_id = data.connector_id;
        }
        this.make_request('/team/integrations/connectors/save', params, callback, error_callback, { retry: false });
    },

    delete_team_connector: function (team_id, connector_id, callback, error_callback) {
        this.make_request('/team/integrations/connectors/delete', {
            team_id: team_id,
            connector_id: connector_id
        }, callback, error_callback, { retry: false });
    },

    test_team_connector: function (team_id, connector_id, callback, error_callback) {
        this.make_request('/team/integrations/connectors/test', {
            team_id: team_id,
            connector_id: connector_id
        }, callback, error_callback, { retry: false, timeout: 30000 });
    },

    push_team_story_to_connector: function (team_id, connector_id, story_hash, note, callback, error_callback) {
        if (_.isFunction(note)) {
            error_callback = callback;
            callback = note;
            note = '';
        }
        this.make_request('/team/integrations/connectors/push', {
            team_id: team_id,
            connector_id: connector_id,
            story_hash: story_hash || '',
            note: note || ''
        }, callback, error_callback, { retry: false, timeout: 30000 });
    },

    load_team_connector_pushes: function (team_id, options, callback, error_callback) {
        if (_.isFunction(options)) {
            error_callback = callback;
            callback = options;
            options = {};
        }
        options = options || {};
        var params = { team_id: team_id };
        if (options.story_hash) params.story_hash = options.story_hash;
        if (options.connector_id) params.connector_id = options.connector_id;
        this.make_request('/team/integrations/connectors/pushes', params, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid', retry: false
        });
    },

    subscribe_team_automation_hook: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            platform: data.platform || 'zapier',
            event: data.event || 'new_story',
            target_url: data.target_url || '',
            name: data.name || ''
        };
        if (data.folder_id !== undefined && data.folder_id !== null && data.folder_id !== '') {
            params.folder_id = data.folder_id;
        }
        this.make_request('/team/integrations/hooks/subscribe', params, callback, error_callback, { retry: false });
    },

    unsubscribe_team_automation_hook: function (team_id, hook_id, callback, error_callback) {
        this.make_request('/team/integrations/hooks/unsubscribe', {
            team_id: team_id,
            hook_id: hook_id
        }, callback, error_callback, { retry: false });
    },

    connect_team_ms_teams_channel: function (team_id, data, callback, error_callback) {
        data = data || {};
        var params = {
            team_id: team_id,
            kind: 'ms_teams',
            name: data.name || '',
            address: data.address || ''
        };
        if (data.channel_label !== undefined && data.channel_label !== null && String(data.channel_label).trim() !== '') {
            params.channel_label = String(data.channel_label).trim();
        }
        this.make_request('/team/channels/provider', params, callback, error_callback, { retry: false });
    },

    rotate_team_calendar_feed: function (team_id, callback, error_callback) {
        this.make_request('/team/integrations/calendar/rotate', {
            team_id: team_id
        }, callback, error_callback, { retry: false });
    },

    // assetmodel.js: a team site's and a team folder's view settings (order, read filter, layout and the rest) are
    // the team's, so a teammate's change shows for everyone once the feed list loads again, which the server asks
    // every teammate who sees the place to do (apps/team/view_settings.py). The feed list answer carries the
    // person's own setting with the team's laid over it, kind by kind, for each such place, keyed as the reader keys
    // view settings (a feed id, or river:<folder title>), and those replace the person's own here. An account on no
    // team gets no team_view_settings, and nothing changes.
    //
    // What a place held before the team's setting first covered it, the person's own setting as the page started
    // with it (templates/base.html) or none, is kept aside in team_view_underneath. A later feed list that no longer
    // names the place, because the team cleared its setting or the person no longer sees the place, puts that back,
    // so their own applies again without a reload. This only changes what the page holds: nothing here is saved, and
    // the person's own saved view settings never take the team's.
    take_team_view_settings: function (subscriptions) {
        if (!subscriptions.team_view_settings && !this.team_view_underneath) return;
        var team_settings = subscriptions.team_view_settings || {};
        var underneath = this.team_view_underneath || {};
        var view_settings = NEWSBLUR.Preferences.view_settings;
        _.each(_.keys(underneath), function (key) {
            if (_.has(team_settings, key)) return;
            if (_.isUndefined(underneath[key])) {
                delete view_settings[key];
            } else {
                view_settings[key] = underneath[key];
            }
            delete underneath[key];
        });
        _.each(team_settings, function (setting, key) {
            if (!_.has(underneath, key)) underneath[key] = _.clone(view_settings[key]);
            // assetmodel.js: collapsed groups ("t") are the person's own on a team place (save_relevance_collapsed),
            // so theirs stays over the team's setting.
            var own = underneath[key];
            view_settings[key] = own && _.isObject(own) && _.has(own, 't') ? _.extend({}, setting, { t: own.t }) : setting;
        });
        this.team_view_underneath = _.isEmpty(underneath) ? null : underneath;
    },

    // assetmodel.js: a story list names the readers of its team stories who have left the team
    // (apps/reader/views.py team_former_readers), and only when some are, so an account on no team takes nothing.
    take_team_former_readers: function (data) {
        if (data.team_former_readers) _.extend(this.team_former_readers, data.team_former_readers);
    },

    team_root: function () {
        return NEWSBLUR.team_feed_list ? NEWSBLUR.team_feed_list.root_entry(this.team_folders) : null;
    },

    team_root_title: function () {
        return NEWSBLUR.team_feed_list ? NEWSBLUR.team_feed_list.root_title(this.team_folders) : null;
    },

    team_folder_for_path: function (path) {
        return NEWSBLUR.team_feed_list ? NEWSBLUR.team_feed_list.entry_for_path(this.team_folders, path) : null;
    },

    // assetmodel.js: the read mode of a team site this person gets, "shared", "receipts" or "personal", in whichever
    // team folders they get it (team_site_modes), or null for a site that isn't the team's. A feed list without
    // team_site_modes, from an older server or a cached page, answers from team_sites as before, which leaves a site
    // they get only in personal folders out.
    team_site_mode: function (feed_id) {
        var modes = this.team_site_modes || this.team_sites || {};
        return modes[feed_id] || null;
    },

    // assetmodel.js: whether a site is the team's in any read mode, so that its training, mute, name, notifications
    // and view settings are the team's, the team's relevance profile ranks it and More and Less on it are the team's
    // (apps/team/site_settings.py, apps/relevance). Whether it is read with the team, for its read pill, "Read by",
    // a mark's question to the team and its Undo, is team_sites, which leaves personal sites out.
    is_team_site: function (feed_id) {
        return !!this.team_site_mode(feed_id);
    },

    // assetmodel.js: one change to the team's folders or their sites, named by its path under /team/folders/
    // (apps/team/urls.py), which answers with the folders as they are now or with a reason and a message. Not
    // retried, since adding or removing a site twice is not harmless.
    team_folder_action: function (action, data, callback, error_callback) {
        var team = this.team_root();
        this.make_request('/team/folders/' + action, _.extend({ team_id: team && team.team_id }, data),
            callback, error_callback, { retry: false });
    },

    // assetmodel.js: the team's folders as this person may see them, for the team dialog's Folders tab
    // (apps/team/views.py folders): every folder for the owner and managers, the ones they get for a member.
    fetch_team_folders: function (team_id, callback, error_callback) {
        this.make_request('/team/folders', { team_id: team_id }, callback, error_callback, {
            request_type: 'GET', ajax_group: 'rapid'
        });
    },

    // assetmodel.js: an image picked for a team folder's icon, sent as a file the way the reader's own folder icon
    // upload sends one (reader_feed_exception.js upload_icon_file). folder_id is left out for the team's top level
    // folder (apps/team/views.py folder_icon).
    upload_team_folder_icon: function (team_id, folder_id, file, callback, error_callback) {
        var form = new FormData();
        form.append('team_id', team_id);
        if (folder_id) form.append('folder_id', folder_id);
        form.append('photo', file);
        $.ajax({
            url: '/team/folders/icon',
            type: 'POST',
            data: form,
            processData: false,
            contentType: false,
            success: callback,
            error: function (xhr) {
                if (error_callback) error_callback(xhr);
            }
        });
    },

    // assetmodel.js: what Move to team would do to one of this person's own folders or sites, changing nothing
    // (apps/team/views.py move_to_team_preview). data is folder_path (JSON titles) or feed_id, and to_folder_id or
    // title with an optional parent_id.
    preview_move_to_team: function (data, callback, error_callback) {
        var team = this.team_root();
        this.make_request('/team/folders/move_to_team_preview', _.extend({ team_id: team && team.team_id }, data),
            callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    move_to_team: function (data, callback, error_callback) {
        this.team_folder_action('move_to_team', data, callback, error_callback);
    },

    delete_saved_stories: function (timestamp, callback, error_callback) {
        var self = this;
        var pre_callback = function (data) {
            if (data.starred_counts) {
                self.starred_feeds.reset(data.starred_counts, { parse: true });
            }
            self.starred_count = data.starred_count;

            if (callback) callback(data);
        };

        this.make_request('/profile/delete_starred_stories', {
            timestamp: timestamp
        }, pre_callback, error_callback);
    },

    count_saved_stories: function (timestamp, callback, error_callback) {
        this.make_request('/profile/count_starred_stories', {
            timestamp: timestamp
        }, callback, error_callback);
    },

    count_shared_stories: function (timestamp, callback, error_callback) {
        this.make_request('/profile/count_shared_stories', {
            timestamp: timestamp
        }, callback, error_callback);
    },

    delete_shared_stories: function (timestamp, callback, error_callback) {
        this.make_request('/profile/delete_shared_stories', {
            timestamp: timestamp
        }, callback, error_callback);
    },

    count_classifiers: function (callback, error_callback) {
        this.make_request('/profile/count_classifiers', {}, callback, error_callback);
    },

    delete_classifiers: function (categories, callback, error_callback) {
        this.make_request('/profile/delete_classifiers', {
            'categories': categories
        }, callback, error_callback);
    },

    delete_all_sites: function (callback, error_callback) {
        this.make_request('/profile/delete_all_sites', {}, callback, error_callback);
    },

    follow_twitter_account: function (username, callback) {
        this.make_request('/oauth/follow_twitter_account', { 'username': username }, callback);
    },

    unfollow_twitter_account: function (username, callback) {
        this.make_request('/oauth/unfollow_twitter_account', { 'username': username }, callback);
    },

    fetch_original_text: function (story_hash, callback, error_callback, options) {
        options = options || {};
        var story = this.get_story(story_hash);
        this.make_request('/rss_feeds/original_text', {
            story_hash: story_hash,
            show_hidden_text: !!options.show_hidden_text
        }, function (data) {
            // assetmodel.js: Read by the Text view header's "Show hidden text" link in
            // media/js/newsblur/views/story_detail_view.js.
            story.set('original_text_has_hidden_text', !!data.has_hidden_text);
            story.set('showing_hidden_original_text', !!options.show_hidden_text && !!data.has_hidden_text);
            story.set('original_text', data.original_text);
            story.set('image_urls', data.image_urls);
            story.set('secure_image_urls', data.secure_image_urls);
            callback(data);
        }, error_callback, {
            request_type: 'GET',
            ajax_group: 'statistics'
        });
    },

    recalculate_story_scores: function (feed_id, options) {
        options = options || {};
        var user_is_pro = NEWSBLUR.Globals.is_pro;

        this.stories.each(_.bind(function (story, i) {
            if (story.get('story_feed_id') != feed_id) return;
            var intelligence = {
                author: 0,
                author_regex: 0,
                feed: 0,
                tags: 0,
                title: 0,
                title_regex: 0,
                text: 0,
                text_regex: 0,
                url: 0,
                url_regex: 0
            };

            _.each(this.classifiers[feed_id].titles, function (classifier_score, classifier_title) {
                if (classifier_score <= -2 || (intelligence.title > -2 && intelligence.title <= 0)) {
                    // media/js/newsblur/common/assetmodel.js: Match title classifiers at word starts,
                    // while allowing trained stems to continue through the end of a word.
                    if (NEWSBLUR.title_classifier_utils.find_match_position(
                        story.get('story_title', ''), classifier_title
                    ) != -1) {
                        intelligence.title = classifier_score;
                    }
                }
            });

            _.each(this.classifiers[feed_id].authors, function (classifier_score, classifier_author) {
                if ((classifier_score <= -2 || (intelligence.author > -2 && intelligence.author <= 0)) &&
                    story.get('story_authors', '').indexOf(classifier_author) != -1) {
                    intelligence.author = classifier_score;
                }
            });

            _.each(this.classifiers[feed_id].tags, function (classifier_score, classifier_tag) {
                if ((classifier_score <= -2 || (intelligence.tags > -2 && intelligence.tags <= 0)) &&
                    story.get('story_tags') && _.contains(story.get('story_tags'), classifier_tag)) {
                    intelligence.tags = classifier_score;
                }
            });

            _.each(this.classifiers[feed_id].feeds, function (classifier_score, classifier_feed_id) {
                if ((classifier_score <= -2 || (intelligence.feed > -2 && intelligence.feed <= 0)) &&
                    story.get('story_feed_id') == classifier_feed_id) {
                    intelligence.feed = classifier_score;
                }
            });

            _.each(this.classifiers[feed_id].texts, function (classifier_score, classifier_text) {
                if (classifier_score <= -2 || (intelligence.text > -2 && intelligence.text <= 0)) {
                    // Standard substring matching against RSS body and full article text
                    var ct = classifier_text.toLowerCase();
                    if (story.get('story_content', '').toLowerCase().indexOf(ct) != -1 ||
                        (story.get('original_text') && story.get('original_text').toLowerCase().indexOf(ct) != -1)) {
                        intelligence.text = classifier_score;
                    }
                }
            });

            // Title regex classifiers (PRO only)
            if (user_is_pro && this.classifiers[feed_id].title_regex) {
                _.each(this.classifiers[feed_id].title_regex, function (classifier_score, pattern) {
                    if (classifier_score <= -2 || (intelligence.title_regex > -2 && intelligence.title_regex <= 0)) {
                        try {
                            var regex = new RegExp(pattern, 'i');
                            if (regex.test(story.get('story_title', ''))) {
                                intelligence.title_regex = classifier_score;
                            }
                        } catch (e) {
                            // Invalid regex, skip
                        }
                    }
                });
            }

            // Text regex classifiers (PRO only)
            if (user_is_pro && this.classifiers[feed_id].text_regex) {
                _.each(this.classifiers[feed_id].text_regex, function (classifier_score, pattern) {
                    if (classifier_score <= -2 || (intelligence.text_regex > -2 && intelligence.text_regex <= 0)) {
                        try {
                            var regex = new RegExp(pattern, 'i');
                            if (regex.test(story.get('story_content', '')) ||
                                (story.get('original_text') && regex.test(story.get('original_text')))) {
                                intelligence.text_regex = classifier_score;
                            }
                        } catch (e) {
                            // Invalid regex, skip
                        }
                    }
                });
            }

            // URL exact phrase classifiers
            _.each(this.classifiers[feed_id].urls, function (classifier_score, classifier_url) {
                if (classifier_score <= -2 || (intelligence.url > -2 && intelligence.url <= 0)) {
                    var permalink = story.get('story_permalink') || '';
                    if (permalink.toLowerCase().indexOf(classifier_url.toLowerCase()) != -1) {
                        intelligence.url = classifier_score;
                    }
                }
            });

            // URL regex classifiers (PRO only)
            if (user_is_pro && this.classifiers[feed_id].url_regex) {
                _.each(this.classifiers[feed_id].url_regex, function (classifier_score, pattern) {
                    if (classifier_score <= -2 || (intelligence.url_regex > -2 && intelligence.url_regex <= 0)) {
                        try {
                            var regex = new RegExp(pattern, 'i');
                            var permalink = story.get('story_permalink') || '';
                            if (regex.test(permalink)) {
                                intelligence.url_regex = classifier_score;
                            }
                        } catch (e) {
                            // Invalid regex, skip
                        }
                    }
                });
            }

            // Author regex classifiers (PRO only)
            if (user_is_pro && this.classifiers[feed_id].author_regex) {
                _.each(this.classifiers[feed_id].author_regex, function (classifier_score, pattern) {
                    if (classifier_score <= -2 || (intelligence.author_regex > -2 && intelligence.author_regex <= 0)) {
                        try {
                            var regex = new RegExp(pattern, 'i');
                            var authors = story.get('story_authors') || '';
                            if (regex.test(authors)) {
                                intelligence.author_regex = classifier_score;
                            }
                        } catch (e) {
                            // Invalid regex, skip
                        }
                    }
                });
            }

            story.set('intelligence', intelligence, options);
        }, this));
    },

    // ===================
    // = Media Playback  =
    // ===================

    // assetmodel.js: The shared media player state, re-read so items queued on another device
    // (a phone's Up Next) show up here.
    fetch_playback_state: function (callback, error_callback) {
        this.make_request('/media_player/playback_state', {}, _.bind(function (response) {
            if (response && _.has(response, 'playback_state')) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback, { request_type: 'GET', ajax_group: 'rapid', retry: false });
    },

    save_playback_state: function (state_data, callback, error_callback) {
        this.make_request('/media_player/save_playback_state', state_data, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    add_to_media_queue: function (media_item, callback, error_callback) {
        this.make_request('/media_player/add_to_media_queue', media_item, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    remove_from_media_queue: function (story_hash, media_url, callback, error_callback) {
        this.make_request('/media_player/remove_from_media_queue', {
            story_hash: story_hash,
            media_url: media_url
        }, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    reorder_media_queue: function (queue_order, callback, error_callback) {
        this.make_request('/media_player/reorder_media_queue', {
            queue_order: JSON.stringify(queue_order)
        }, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    clear_playback_state: function (callback, error_callback) {
        this.make_request('/media_player/clear_playback_state', {}, _.bind(function (response) {
            this.playback_state = null;
            callback && callback(response);
        }, this), error_callback);
    },

    clear_media_queue: function (callback, error_callback) {
        this.make_request('/media_player/clear_media_queue', {}, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    add_to_media_history: function (media_item, callback, error_callback) {
        this.make_request('/media_player/add_to_media_history', media_item, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    remove_from_media_history: function (story_hash, media_url, callback, error_callback) {
        this.make_request('/media_player/remove_from_media_history', {
            story_hash: story_hash,
            media_url: media_url
        }, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    clear_media_history: function (callback, error_callback) {
        this.make_request('/media_player/clear_media_history', {}, _.bind(function (response) {
            if (response.playback_state) {
                this.playback_state = response.playback_state;
            }
            callback && callback(response);
        }, this), error_callback);
    },

    // =============
    // = Relevance =
    // =============

    // assetmodel.js: what a request for a page of a list adds for the relevance order (common/relevance_order.js), or
    // null for a list not asking for it, whose request is exactly what it was. The first page starts a new state,
    // which the answer leaves on the list's stories once the server serves it in relevance order; a later page names
    // that state's snapshot and cursor. The stories keep the state their first page asked with (relevance_asked)
    // from the moment it is asked, so new stories announced before it answers wait for its snapshot
    // (relevance_order.js arrival_step).
    relevance_page_request: function (feed_id, order, first_page, stories) {
        var rules = NEWSBLUR.relevance_order;
        if (!rules || !rules.asks_relevance(order, NEWSBLUR.Globals)) return null;
        var state = first_page ? rules.new_state(feed_id, this.relevance_collapsed(feed_id)) : stories.relevance;
        if (!state || state.place != feed_id) return null;
        if (first_page) stories.relevance_asked = state;
        return { state: state, params: rules.page_params(state, first_page) };
    },

    // assetmodel.js: a refused page of a list in relevance order (an expired snapshot or a cursor the server can't
    // read) is answered as a page, so it ends the list and the reader offers to refresh it, never an error box. Any
    // other failure, and every failure of a list not in relevance order, goes where it always did. A first page of
    // the open list that fails lets the new stories that waited for it go to the pill (settle_waiting_new_stories).
    relevance_error: function (relevance, pre_callback, error_callback) {
        if (!relevance) return error_callback;
        var self = this;
        return function (data) {
            if (NEWSBLUR.relevance_order.refusal(data)) return pre_callback(data);
            var first_page = !relevance.state.answered;
            if (first_page) relevance.state.failed = true;
            if (error_callback) error_callback.apply(this, arguments);
            if (first_page && relevance.state === self.stories.relevance_asked) self.settle_waiting_new_stories();
        };
    },

    // assetmodel.js: the open list's first page in relevance order answered or failed, so the reader moves on the new
    // stories announced while it was out (reader.js settle_waiting_new_stories).
    settle_waiting_new_stories: function () {
        if (NEWSBLUR.reader && NEWSBLUR.reader.settle_waiting_new_stories) NEWSBLUR.reader.settle_waiting_new_stories();
    },

    // assetmodel.js: a page's answer for a list that asked for relevance order. Its first answer says which order the
    // list was served in, for the order control (views/feed_options_popover.js served_order), and leaves the state on
    // the stories when that is relevance. Returns what the answer did, or null for a list served by date.
    take_relevance_answer: function (stories, data, state) {
        if (!state || !data) return null;
        var first = !state.answered;
        var answer = NEWSBLUR.relevance_order.take_answer(state, data);
        state.answered = true;
        if (first) {
            stories.served_order = answer.served;
            stories.relevance = answer.served == NEWSBLUR.relevance_order.RELEVANCE ? state : null;
        }
        return stories.relevance === state ? answer : null;
    },

    // assetmodel.js: stories a group's menu marks read, or Undo marks unread again (reader.js
    // mark_relevance_group_stories), through the endpoints the reader uses for a list of story hashes. A read is sent
    // as one bulk mark for the team (team_bulk), whose answer carries the team's undo (team_undo_id and teammates, or
    // team_undo_reason) when it changed team stories; it is sent for every account, since the server reads it only
    // for one on a team and answers no team keys otherwise (apps/reader/views.py mark_story_hashes_as_read). callback
    // gets the answer, or null when none came.
    mark_relevance_stories: function (story_hashes, read, callback) {
        var answered = function (data) { if (callback) callback(data && data.code >= 0 ? data : null); };
        this.make_request(read ? '/reader/mark_story_hashes_as_read' : '/reader/mark_story_hash_as_unread',
            read ? { story_hash: story_hashes, team_bulk: 1 } : { story_hash: story_hashes },
            answered, function () { answered(null); });
    },

    // assetmodel.js: the person's collapsed groups for a place, the "t" view setting (common/relevance_order.js
    // collapsed_from), all open by default.
    relevance_collapsed: function (place) {
        var setting = NEWSBLUR.Preferences.view_settings[place + ''];
        return NEWSBLUR.relevance_order.collapsed_from(setting && _.isObject(setting) ? setting.t : null);
    },

    // assetmodel.js: stories a page of a list in relevance order brings, before they join the list: each one's group
    // and read state as it loads, for the groups' counts (common/relevance_order.js note_stories). A story the list
    // holds already is left out, and one its group's menu marked read before it loaded comes in read.
    note_relevance_stories: function (state, stories, collection) {
        if (!state || !stories) return stories;
        var fresh = collection ? _.reject(stories, function (attributes) {
            return collection.get_by_story_hash(attributes.story_hash);
        }) : stories;
        var marked = NEWSBLUR.relevance_order.note_stories(state, _.map(fresh, function (attributes) {
            return {
                attributes: attributes,
                get: function (name) { return attributes[name]; },
                score: function () { return NEWSBLUR.utils.compute_story_score(this); }
            };
        }));
        _.each(marked, function (story) { story.attributes.read_status = 1; });
        return fresh;
    },

    // assetmodel.js: a page of one group of the open list in relevance order, in the list's own snapshot and with the
    // parameters the snapshot is bound to (common/relevance_order.js group_params): a group opened again after the
    // list paged past it, or the stories of a group its menu marks read. extra adds to them (a larger page without
    // story content, for the menu). The answer keeps the group's own cursor and the list's counts.
    fetch_relevance_group: function (state, tier, extra, callback, error_callback) {
        var rules = NEWSBLUR.relevance_order;
        var params = _.extend({}, state.list.params, rules.group_params(state, tier), extra, { order: rules.RELEVANCE });
        this.make_request(state.list.url, params, function (data) {
            if (rules.refusal(data)) return error_callback && error_callback(data);
            if (data.relevance_counts) state.counts = data.relevance_counts;
            if ('relevance_hidden' in data) state.hidden = data.relevance_hidden || 0;
            rules.take_newest(state, data);
            callback(data);
        }, function (data) {
            if (rules.refusal(data)) state.refused = data.relevance_reason;
            if (error_callback) error_callback(data);
        }, { 'ajax_group': 'rapid', 'request_type': 'GET', 'retry': false });
    },

    // assetmodel.js: the person collapses or opens a group. It is their own for this place, on a team folder or team
    // site too (apps/profile/views.py set_view_setting, feed_relevance_collapsed_setting, kind "t"), so the copy of
    // their own setting kept under the team's (team_view_underneath) takes it as well, and it survives the team
    // changing the place's order or clearing its setting. The page keeps it for the session whatever the server says.
    save_relevance_collapsed: function (place, collapsed) {
        var value = NEWSBLUR.relevance_order.collapsed_value(collapsed);
        var key = place + '';
        var view_settings = NEWSBLUR.Preferences.view_settings;
        var setting = _.isString(view_settings[key]) ? { v: view_settings[key] } : _.clone(view_settings[key]) || {};
        setting.t = value;
        view_settings[key] = setting;
        if (this.team_view_underneath && _.has(this.team_view_underneath, key)) {
            var own = this.team_view_underneath[key];
            own = _.isString(own) ? { v: own } : _.clone(own) || {};
            own.t = value;
            this.team_view_underneath[key] = own;
        }
        this.make_request('/profile/set_view_setting', { feed_id: key, feed_relevance_collapsed_setting: value }, null, null);
    },

    // assetmodel.js: one More like this or Less like this press (apps/relevance/views.py save_feedback,
    // common/relevance_press.js press_request). Presses have a queue of their own, made with the first one, so they go
    // out one at a time in the order they were made, never wait behind the reader's read and unread writes and never
    // hold them up. A press is not sent again here: resent after a later press of the same story, it would undo that
    // one, so reader.js offers Retry instead. callback hears the server's answer; error_callback hears a refusal
    // ({code: -1, reason, message}), or null when there is no answer to give.
    save_relevance_press: function (data, callback, error_callback) {
        this.send_relevance_change('/relevance/feedback', data, callback, error_callback);
    },

    // assetmodel.js: removes one of the person's own contributions from what relevance learns, or with restore=1
    // puts it back (apps/relevance/views.py remove_contribution, common/relevance_learned.js remove_request). On the
    // presses' queue, so a Remove and its Undo reach the server in the order they were made.
    remove_relevance_contribution: function (data, callback, error_callback) {
        this.send_relevance_change('/relevance/remove_contribution', data, callback, error_callback);
    },

    send_relevance_change: function (url, data, callback, error_callback) {
        if (!this.ajax['relevance']) this.ajax['relevance'] = $.manageAjax.create('relevance', { queue: true });
        this.relevance_request(url, data, callback, error_callback, { ajax_group: 'relevance', retry: false });
    },

    // assetmodel.js: a page of a profile's presses (apps/relevance/views.py feedback_history) or of the person's own
    // contributions to it (contributions), for "What relevance has learned" (reader/reader_relevance.js). params is
    // the profile, personal or team, and the cursor of the page before.
    fetch_relevance_history: function (params, callback, error_callback) {
        this.relevance_request('/relevance/history', params, callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    fetch_relevance_contributions: function (params, callback, error_callback) {
        this.relevance_request('/relevance/contributions', params, callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    // assetmodel.js: why a story sits in its group of the relevance order (apps/relevance/views.py why), scored now,
    // for "Why it's here" (views/relevance_why_popover.js). params is the story's hash.
    fetch_relevance_why: function (params, callback, error_callback) {
        this.relevance_request('/relevance/why', params, callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    // assetmodel.js: what "What relevance has learned" says of a profile in its header (apps/relevance/views.py
    // profile), and a page of the sites its habits rank (sites). params is the profile, personal or team, and for a
    // page of sites the cursor of the page before.
    fetch_relevance_profile: function (params, callback, error_callback) {
        this.relevance_request('/relevance/profile', params, callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    fetch_relevance_sites: function (params, callback, error_callback) {
        this.relevance_request('/relevance/sites', params, callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    // assetmodel.js: a profile's interests (apps/relevance/views.py interests), with the revision an edit names, for
    // the Interests tab of "What relevance has learned". params is the profile, personal or team.
    fetch_relevance_interests: function (params, callback, error_callback) {
        this.relevance_request('/relevance/interests', params, callback, error_callback, { request_type: 'GET', ajax_group: 'rapid' });
    },

    // assetmodel.js: one edit of a profile's interests (apps/relevance/views.py interest, common/relevance_learned.js
    // interest_request): an add, a change, a pause or resume, a removal or a restore. On the presses' queue, so edits
    // reach the server in the order they were made, and never sent again by itself: one the server already made would
    // be refused for the revision it changed, so the dialog offers Try again.
    save_relevance_interest: function (data, callback, error_callback) {
        this.send_relevance_change('/relevance/interest', data, callback, error_callback);
    },

    // assetmodel.js: resets a profile (apps/relevance/views.py reset): params is the profile and the word typed. On the
    // presses' queue, so it reaches the server after every press and removal made before it, and never sent again by
    // itself: the dialog offers Try again.
    reset_relevance: function (params, callback, error_callback) {
        this.send_relevance_change('/relevance/reset', params, callback, error_callback);
    },

    // assetmodel.js: every relevance request ends in exactly one of its two callbacks: callback hears the server's
    // answer, and error_callback a refusal ({code: -1, reason, message}), or null when there is no answer to give.
    relevance_request: function (url, data, callback, error_callback, options) {
        var settled = false;
        var settle = function (answer) {
            if (settled) return;
            settled = true;
            if (answer && _.isNumber(answer.code) && answer.code >= 0) {
                callback(answer);
            } else {
                error_callback(answer && _.isNumber(answer.code) ? answer : null);
            }
        };
        this.make_request(url, data, settle, function (response) {
            settle(response && _.isNumber(response.code) ? response : response && response.responseJSON);
        }, _.extend({ on_abandon: function () { settle(null); } }, options));
    },

    // ==========
    // = Listen =
    // ==========

    // assetmodel.js: Listen (apps/listen) requests go through the unqueued 'rapid' group so a
    // segment request never waits behind mark-as-read or other queued calls, and they don't
    // auto-retry: listen_engine.js decides when a retry is safe.
    listen_request: function (url, data, callback, error_callback, options) {
        this.make_request(url, data, callback, error_callback, _.extend({
            ajax_group: 'rapid',
            retry: false,
            timeout: 30000
        }, options));
    },

    listen_manifest: function (params, callback, error_callback) {
        this.listen_request('/listen/manifest', params, callback, error_callback, { timeout: 60000 });
    },

    listen_segment: function (manifest_id, index, callback, error_callback) {
        this.listen_request('/listen/segment', {
            manifest_id: manifest_id,
            index: index
        }, callback, error_callback, { timeout: 60000 });
    },

    listen_voice_preview: function (params, callback, error_callback) {
        this.listen_request('/listen/preview', params, callback, error_callback, { timeout: 60000 });
    },

    listen_voices: function (language, callback, error_callback) {
        var params = language ? { language: language } : {};
        this.listen_request('/listen/voices', params, callback, error_callback, { request_type: 'GET' });
    },

    listen_library: function (params, callback, error_callback) {
        this.listen_request('/listen/library', params, callback, error_callback, { request_type: 'GET' });
    },

    listen_usage: function (callback, error_callback) {
        this.listen_request('/listen/usage', {}, callback, error_callback, { request_type: 'GET' });
    },

    // assetmodel.js: Listening analytics (listen_engine.js send_progress); never shown to anyone.
    listen_progress: function (params, callback, error_callback) {
        this.listen_request('/listen/progress', params, callback, error_callback, { timeout: 15000 });
    }

});
