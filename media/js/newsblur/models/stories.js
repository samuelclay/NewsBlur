NEWSBLUR.Models.Story = Backbone.Model.extend({

    initialize: function () {
        this.bind('change:shared_comments', this.populate_comments);
        this.bind('change:comments', this.populate_comments);
        this.bind('change:comment_count', this.populate_comments);
        this.bind('change:starred', this.change_starred);
        this.bind('change:user_tags', this.change_user_tags);
        this.bind('change:selected', this.select_story);
        this.bind('change:highlights', this.update_highlights);
        this.bind('change:user_notes', this.update_notes);
        this.populate_comments();
        this.story_permalink = this.get('story_permalink');
        this.story_title = this.get('story_title');
    },

    select_story: function (story, selected) {
        // console.log(['select_story', this, this.collection, story, selected]);
        if (this.collection) this.collection.detect_selected_story(this, selected);
    },

    populate_comments: function (story, collection) {
        this.friend_comments = new NEWSBLUR.Collections.Comments(this.get('friend_comments'));
        this.friend_shares = new NEWSBLUR.Collections.Comments(this.get('friend_shares'));
        this.public_comments = new NEWSBLUR.Collections.Comments(this.get('public_comments'));
    },

    feed: function () {
        return NEWSBLUR.assets.get_feed(this.get('story_feed_id'));
    },

    has_persisted_hash: function () {
        return /^[1-9]\d{0,9}:\w{6}$/.test(this.get('story_hash'));
    },

    score: function () {
        if (NEWSBLUR.reader.flags['starred_view']) {
            return 2;
        } else {
            return NEWSBLUR.utils.compute_story_score(this);
        }
    },

    score_name: function (score) {
        score = !_.isUndefined(score) ? score : this.score();
        var score_name = 'neutral';
        if (score > 0) score_name = 'positive';
        if (score < 0) score_name = 'negative';
        return score_name;
    },

    content_preview: function (attribute, length, preserve_paragraphs) {
        var content = this.get(attribute);
        if (!attribute || !content) content = this.story_content();
        // First do a naive strip, which is faster than rendering which makes network calls
        content = content && content
            .replace(/<p(>| [^>]+>)/ig, '\n\n')
            .replace(/(<br(\s*\/)?>\s*){3,}/igm, '\n\n')
            .replace(/<(\/)?h[1-6].*?>/igm, '\n\n')
            .replace(/<(div).*?>/igm, '\n\n')
            .replace(/<blockquote.*?>/igm, '\n\n&gt; ')
            .replace(/<[^>]+>/ig, ' ')
            .replace(/&nbsp;/ig, ' ')
            .replace(/[\u00a0\u200c]/g, ' ') // Invisible space, boo
            .replace(/(\n\s*\n){1,}/gm, '\n\n')
            .replace(/\n\n&gt;\s+/gm, '\n\n&gt; ')
            .replace(/([^\n])\n([^\n])/gm, '$1 $2');

        if (!preserve_paragraphs) {
            content = content && content.replace(/\s+/gm, ' ');
        }

        content = _.string.prune(_.string.trim(content), length || 150, "...");
        if (preserve_paragraphs) {
            content = content.replace(/\n/gm, '<br>')
        }
        return content
    },

    image_url: function (index) {
        if (!index) index = 0;
        if (this.get('image_urls') && this.get('image_urls').length >= index + 1) {
            var url = this.get('image_urls')[index];
            if (window.location.protocol == 'https:' &&
                _.str.startsWith(url, "http://")) {
                var secure_urls = this.get('secure_image_urls');
                var secure_url = secure_urls && secure_urls[url];
                if (secure_url) url = secure_url;
            }
            return url;
        }
    },

    story_content: function () {
        return this.secure_content('story_content');
    },

    original_text: function () {
        return this.secure_content('original_text');
    },

    secure_content: function (content_attr) {
        var content = this.get(content_attr);

        if (window.location.protocol == 'https:') {
            _.each(this.get('secure_image_urls'), function (secure_url, url) {
                if (_.str.startsWith(url, "http://")) {
                    // console.log(['Securing image url', url, secure_url]);
                    content = content.split(url).join(secure_url);
                }
            });
        }

        return content;
    },

    story_authors: function () {
        let authors = this.get('story_authors') || "";
        return authors.replace(/</g, '&lt;').replace(/>/g, '&gt;');
    },

    user_highlights: function () {
        var highlights = this.get('highlights');
        return highlights;
    },

    // stories.js keeps NewsBlur's English date style; other languages use the browser's Intl formats.
    uses_english_dates: function () {
        return (document.documentElement.lang || 'en').indexOf('en') === 0;
    },

    localized_date_parts: function (date) {
        // Latin digits match the server's dates and Inflector.commas counts.
        var language = document.documentElement.lang + '-u-nu-latn';
        // The locale's own clock convention applies unless the reader chose 24-hour time.
        var hour12 = NEWSBLUR.assets.preference('dateformat') == "24" ? false : undefined;
        return {
            time: date.toLocaleTimeString(language, { hour: 'numeric', minute: '2-digit', hour12: hour12 }),
            short_date: date.toLocaleDateString(language, { day: 'numeric', month: 'short', year: 'numeric' }),
            date: date.toLocaleDateString(language, { day: 'numeric', month: 'long', year: 'numeric' }),
            weekday: date.toLocaleDateString(language, { weekday: 'long' })
        };
    },

    _header_date_formatters: {},

    // stories.js: reuse Intl formatters across stories by language and clock preference so
    // rendering a feed of stories does not rebuild six locale formatters per story header.
    header_date_formatters: function (language, hour12) {
        var key = language + '|' + (hour12 === false ? '24' : 'locale');
        var cached = this._header_date_formatters[key];
        if (!cached) {
            var relative = null;
            try {
                relative = new Intl.RelativeTimeFormat(language, { numeric: 'auto' });
            } catch (e) {
                relative = null;
            }
            var make_date_formatter = function (options) {
                try {
                    return new Intl.DateTimeFormat(language, options);
                } catch (e) {
                    return null;
                }
            };
            cached = this._header_date_formatters[key] = {
                relative: relative,
                short_date: make_date_formatter({ day: 'numeric', month: 'short', year: 'numeric' }),
                time: make_date_formatter({ hour: 'numeric', minute: '2-digit', hour12: hour12 }),
                month: make_date_formatter({ month: 'short' }),
                day: make_date_formatter({ day: 'numeric' }),
                weekday: make_date_formatter({ weekday: 'short' })
            };
        }
        return cached;
    },

    // stories.js: the other ways a story header can write its date (css/reader/story_detail/headers.css):
    // a short date, how long ago, a sortable one, the time alone, and the parts of a calendar leaf.
    header_dates: function () {
        var date = new Date(parseInt(this.get('story_timestamp'), 10) * 1000);
        var valid_date = !isNaN(date.getTime());
        var language = (document.documentElement.lang || 'en') + '-u-nu-latn';
        var hour12 = NEWSBLUR.assets.preference('dateformat') == "24" ? false : undefined;
        var formatters = this.header_date_formatters(language, hour12);
        var pad = function (number) { return (number < 10 ? '0' : '') + number; };
        var seconds = Math.round((date.getTime() - Date.now()) / 1000);
        var units = [['year', 31536000], ['month', 2592000], ['day', 86400], ['hour', 3600], ['minute', 60]];
        var unit = _.find(units, function (u) { return Math.abs(seconds) >= u[1]; }) || ['minute', 60];
        var relative;
        try {
            if (!valid_date || !formatters.relative) throw new Error('unavailable');
            relative = formatters.relative.format(Math.round(seconds / unit[1]), unit[0]);
        } catch (e) {
            relative = this.formatted_short_date();
        }
        var format_part = function (formatter, fallback) {
            return valid_date && formatter ? formatter.format(date) : fallback();
        };
        return {
            short_date: format_part(formatters.short_date, function () { return date.toLocaleDateString(language, { day: 'numeric', month: 'short', year: 'numeric' }); }),
            relative: relative,
            sortable: valid_date ? date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes()) : '',
            time: format_part(formatters.time, function () { return date.toLocaleTimeString(language, { hour: 'numeric', minute: '2-digit', hour12: hour12 }); }),
            month: format_part(formatters.month, function () { return date.toLocaleDateString(language, { month: 'short' }); }),
            day: format_part(formatters.day, function () { return date.toLocaleDateString(language, { day: 'numeric' }); }),
            weekday: format_part(formatters.weekday, function () { return date.toLocaleDateString(language, { weekday: 'short' }); })
        };
    },

    // stories.js: minutes to read the story at 240 words a minute, never less than one; cached
    // per story_content string and scanned without allocating temporary word arrays.
    reading_minutes: function () {
        var content = this.get('story_content') || '';
        if (this._reading_minutes_content === content && this._reading_minutes) {
            return this._reading_minutes;
        }
        var words = 0;
        var in_word = false;
        for (var i = 0; i < content.length; i++) {
            var code = content.charCodeAt(i);
            if (code === 60) {
                var close = content.indexOf('>', i + 1);
                if (close !== -1) {
                    i = close;
                    in_word = false;
                    continue;
                }
            }
            if (code === 32 || (code >= 9 && code <= 13) || (code >= 160 && /\s/.test(content.charAt(i)))) {
                in_word = false;
            } else if (!in_word) {
                in_word = true;
                words++;
            }
        }
        this._reading_minutes_content = content;
        this._reading_minutes = Math.max(1, Math.round(words / 240));
        return this._reading_minutes;
    },

    formatted_short_date: function () {
        var timestamp = this.get('story_timestamp');
        var dateformat = NEWSBLUR.assets.preference('dateformat');
        var date = new Date(parseInt(timestamp, 10) * 1000);
        var midnight_today = function () {
            var midnight = new Date();
            midnight.setHours(0);
            midnight.setMinutes(0);
            midnight.setSeconds(0);
            return midnight;
        };
        var midnight_tomorrow = function (midnight, days) {
            if (!days) days = 1;
            return new Date(midnight.getTime() + days * 60 * 60 * 24 * 1000);
        };
        var midnight_yesterday = function (midnight) {
            return midnight_tomorrow(midnight, -1);
        };
        var midnight = midnight_today();
        if (!this.uses_english_dates()) {
            var parts = this.localized_date_parts(date);
            if (date > midnight_tomorrow(midnight) && date < midnight_tomorrow(midnight, 2)) {
                return interpolate(gettext("Tomorrow, %(time)s"), parts, true);
            } else if (date > midnight && date <= midnight_tomorrow(midnight)) {
                return parts.time;
            } else if (date > midnight_yesterday(midnight) && date <= midnight) {
                return interpolate(gettext("Yesterday, %(time)s"), parts, true);
            }
            return interpolate(gettext("%(date)s, %(time)s"), { date: parts.short_date, time: parts.time }, true);
        }
        var time = date.format(dateformat == "24" ? "H:i" : "g:ia");

        if (date > midnight) {
            if (date > midnight_tomorrow(midnight)) {
                if (date < midnight_tomorrow(midnight, 2)) {
                    return "Tomorrow, " + time;
                } else {
                    return date.format("d M Y, ") + time;
                }
            } else {
                return time;
            }
        } else if (date > midnight_yesterday(midnight)) {
            return "Yesterday, " + time;
        } else {
            return date.format("d M Y, ") + time;
        }
    },

    formatted_long_date: function () {
        var timestamp = this.get('story_timestamp');
        var dateformat = NEWSBLUR.assets.preference('dateformat');
        var date = new Date(parseInt(timestamp, 10) * 1000);
        var midnight_today = function () {
            var midnight = new Date();
            midnight.setHours(0);
            midnight.setMinutes(0);
            midnight.setSeconds(0);
            return midnight;
        };
        var midnight_tomorrow = function (midnight, days) {
            if (!days) days = 1;
            return new Date(midnight.getTime() + days * 60 * 60 * 24 * 1000);
        };
        var midnight_yesterday = function (midnight) {
            return midnight_tomorrow(midnight, -1);
        };
        var beginning_of_month = function () {
            var month = new Date();
            month.setHours(0);
            month.setMinutes(0);
            month.setSeconds(0);
            month.setDate(1);
            return month;
        };
        var midnight = midnight_today();
        if (!this.uses_english_dates()) {
            var parts = this.localized_date_parts(date);
            if (date > midnight_tomorrow(midnight) && date < midnight_tomorrow(midnight, 2)) {
                return interpolate(gettext("Tomorrow, %(date)s %(time)s"), parts, true);
            } else if (date > midnight && date <= midnight_tomorrow(midnight)) {
                return interpolate(gettext("Today, %(date)s %(time)s"), parts, true);
            } else if (date > midnight_yesterday(midnight) && date <= midnight) {
                return interpolate(gettext("Yesterday, %(date)s %(time)s"), parts, true);
            }
            return interpolate(gettext("%(weekday)s, %(date)s %(time)s"), parts, true);
        }
        var time = date.format(dateformat == "24" ? "H:i" : "g:ia");
        if (date > midnight) {
            if (date > midnight_tomorrow(midnight)) {
                if (date < midnight_tomorrow(midnight, 2)) {
                    return "Tomorrow, " + date.format("F jS ") + time;
                } else {
                    return date.format("l, F jS Y ") + time;
                }
            } else {
                return "Today, " + date.format("F jS ") + time;
            }
        } else if (date > midnight_yesterday(midnight)) {
            return "Yesterday, " + date.format("F jS ") + time;
        } else if (date > beginning_of_month()) {
            return date.format("l, F jS ") + time;
        } else {
            return date.format("l, F jS Y ") + time;
        }
    },

    mark_read: function (options) {
        return NEWSBLUR.assets.stories.mark_read(this, options);
    },

    toggle_read_status: function () {
        if (this.get('read_status')) {
            NEWSBLUR.assets.stories.mark_unread(this);
        } else {
            this.mark_read({ skip_delay: true });
        }
    },

    open_story_in_new_tab: function (background) {
        this.mark_read({ skip_delay: true });

        // Safari browser on Linux is an impossibility, and thus we're actually
        // on a WebKit-based browser (WebKitGTK or QTWebKit). These can't handle
        // background tabs. Work around it by disabling backgrounding if we
        // think we're on Safari and we're also on X11 or Linux
        if ($.browser.safari && (/(\(X11|Linux)/.test(navigator.userAgent))) {
            background = false;
        }

        if (background && $.browser.webkit) {
            var event = new CustomEvent("openInNewTab", {
                bubbles: true,
                detail: { background: background }
            });
            var success = !this.story_title_view.$st.find('a')[0].dispatchEvent(event);
            if (!success) {
                success = this.story_title_view.$st.hasClass('NB-story-webkit-opened');
            }
            if (success) {
                // console.log(['Used safari extension to open link in background', success]);
                return;
            } else {
                // console.log(['Safari extension failed to open link in background', success, this.story_title_view.$st.find('a')[0]]);
            }
        }

        if (background && !$.browser.mozilla && false) {
            var anchor, event;

            anchor = document.createElement("a");
            anchor.href = this.get('story_permalink');
            event = document.createEvent("MouseEvents");
            event.initMouseEvent("click", true, true, window, 0, 0, 0, 0, 0, true, false, false, true, 0, null);
            var success = anchor.dispatchEvent(event);
            if (success) {
                console.log(['Opened link in background', anchor.href]);
                return success;
            } else {
                console.log(['Failed to open link in background', anchor.href]);
            }
        }

        window.open(this.get('story_permalink'), '_blank');
        if (!background) {
            window.focus();
        }
    },

    open_share_dialog: function (e, view) {
        if (view == 'title') {
            var $story_title = this.story_title_view.$st;
            this.story_title_view.mouseenter_manage_icon();
            NEWSBLUR.reader.show_manage_menu('story', $story_title, { story_id: this.id });
            NEWSBLUR.reader.show_confirm_story_share_menu_item(this.id);
        } else {
            var $story = this.latest_story_detail_view.$el;
            this.latest_story_detail_view.share_view.toggle_feed_story_share_dialog({
                animate_scroll: true
            });
        }
    },

    // =================
    // = Saved Stories =
    // =================

    toggle_starred: function (force_starred) {
        this.set('user_tags', this.existing_tags(), { silent: true });

        var saving = !this.get('starred');
        if (saving) {
            NEWSBLUR.assets.starred_count += 1;
            this.set('starred', true);
        } else {
            NEWSBLUR.assets.starred_count -= 1;
            this.set('starred', false);
        }
        NEWSBLUR.reader.update_starred_count();
        if (NEWSBLUR.ReaderToast) {
            // stories.js confirms user save/unsave toggles in the unified 6F Top Band-Strip card.
            NEWSBLUR.ReaderToast.show({
                title: saving ? gettext('Saved') : gettext('Unsaved'),
                style: saving ? 'saved' : 'info',
                accent_color: NEWSBLUR.ReaderToast.feed_accent_color(this),
                auto_dismiss_ms: 1500
            });
        }
    },

    update_highlights: function () {
        console.log(['update_highlights', this.get('highlights')]);
        if (!this.get('starred')) {
            NEWSBLUR.assets.starred_count += 1;
            this.set('starred', true);
        } else {
            NEWSBLUR.assets.mark_story_as_starred(this.id);
        }
        NEWSBLUR.reader.update_starred_count();
    },

    update_notes: function () {
        NEWSBLUR.assets.mark_story_as_starred(this.id);
    },

    change_starred: function () {
        if (this.get('starred')) {
            NEWSBLUR.assets.mark_story_as_starred(this.id);
        } else {
            NEWSBLUR.assets.mark_story_as_unstarred(this.id);
        }
    },

    change_user_tags: function (tags, options, etc) {
        NEWSBLUR.assets.mark_story_as_starred(this.id);
    },

    existing_tags: function () {
        var tags = this.get('user_tags');

        if (!tags) {
            tags = this.folder_tags();
        }

        return tags || [];
    },

    unused_story_tags: function () {
        var tags = _.reduce(this.get('user_tags') || [], function (m, t) {
            return _.without(m, t);
        }, this.get('story_tags'));
        return tags;
    },

    folder_tags: function () {
        var folder_tags = [];
        var feed_id = this.get('story_feed_id');
        var feed = NEWSBLUR.assets.get_feed(feed_id);
        if (feed) {
            folder_tags = feed.parent_folder_names();
        }
        return folder_tags;
    },

    all_tags: function () {
        var tags = [];
        var story_tags = this.get('story_tags') || [];
        var user_tags = this.get('user_tags') || [];
        var folder_tags = this.folder_tags();
        var existing_tags = NEWSBLUR.assets.starred_feeds.all_tags();
        var all_tags = _.unique(_.compact(_.reduce([
            story_tags, user_tags, folder_tags, existing_tags
        ], function (x, m) {
            return m.concat(x);
        }, [])));

        return all_tags;
    },

    has_cluster: function () {
        var cluster = this.get('cluster_stories');
        return cluster && cluster.length > 0;
    },

    cluster_count: function () {
        var cluster = this.get('cluster_stories');
        return cluster ? cluster.length + 1 : 1;
    }

});

NEWSBLUR.Collections.Stories = Backbone.Collection.extend({

    model: NEWSBLUR.Models.Story,

    read_stories: [],

    previous_stories_stack: [],

    active_story: null,

    page_fill_outs: 0,

    no_more_stories: false,

    initialize: function () {
        // this.bind('change:selected', this.detect_selected_story, this); // Handled in the Story model so it fires first
        this.bind('reset', this.clear_previous_stories_stack, this);
        // this.bind('change:selected', this.change_selected);
    },

    // ===========
    // = Actions =
    // ===========

    deselect_other_stories: function (selected_story) {
        this.any(function (story) {
            if (story.get('selected') && story.id != selected_story.id) {
                story.set('selected', false);
                return true;
            }
        });
    },

    mark_read: function (story, options) {
        options = options || {};
        var previously_read = story.get('read_status');
        var delay = NEWSBLUR.assets.preference('read_story_delay');
        if (options.skip_delay) {
            delay = 0;
        } else if (options.force) {
            delay = 0;
        } else if (delay == -1 || delay == -2) {
            return;
        }

        clearTimeout(this.read_story_delay);

        var _mark_read = _.bind(function () {
            if (!delay || (delay && this.active_story.id == story.id)) {
                var previous;
                if (options.skip_delay && !previously_read) {
                    var hash = story.get('story_hash');
                    previous = NEWSBLUR.reader.story_read_contexts([hash])[hash];
                }
                // stories.js: when this client last changed the story's read state itself, so a list following a
                // teammate's change of the whole site (reader.js follow_team_bulk_change) leaves it as this client set it.
                story.local_read_change_at = Date.now();
                NEWSBLUR.assets.mark_story_hash_as_read(story, null, _.bind(function () {
                    this.store_failed_marked_read_story(story);
                }, this));

                this.update_read_count(story, { previously_read: previously_read, previous: previous });
                this.add_own_team_read(story);
            }
        }, this);

        if (delay) {
            this.read_story_delay = _.delay(_mark_read, delay * 1000);
        } else {
            _mark_read();
        }
    },

    // stories.js: Adds stories that arrived over the socket (reader.js insert_realtime_new_stories) at the top of a
    // newest-first list, or the end of an oldest-first one, where the new stories pill sits. They keep date order
    // among themselves, but not next to the stories already listed: a story published days ago and fetched just now
    // still arrives at the top, and takes its dated place the next time the list loads. The iOS and Android apps do
    // the same. It leaves no_more_stories and paging alone: the server pages from the snapshot it took when the list
    // opened, which never held these stories.
    insert_realtime_stories: function (stories, oldest_first) {
        var arriving = _.sortBy(_.reject(stories, function (attributes) {
            return this.get_by_story_hash(attributes.story_hash);
        }, this), function (attributes) {
            return parseInt(attributes.story_timestamp, 10);
        });
        if (!oldest_first) arriving.reverse();
        var start = oldest_first ? this.length : 0;
        var inserted = _.map(arriving, function (attributes, offset) {
            this.add(attributes, { at: start + offset, silent: true });
            return this.at(start + offset);
        }, this);
        if (inserted.length) this.trigger('add', { added: inserted.length, inserted: inserted });
        return inserted;
    },

    // stories.js: a team story the viewer reads lists them among its readers at once. The server keeps each
    // teammate's first read of a team story (apps/team/reads.py), and team_reads is only on stories whose reads it
    // keeps, so a story without it stays as it is.
    add_own_team_read: function (story) {
        if (!_.isArray(story.get('team_reads'))) return;
        var team_reads = NEWSBLUR.team_read_status.with_reader(story.get('team_reads'), NEWSBLUR.Globals.user_id,
            Math.floor(Date.now() / 1000));
        if (team_reads) story.set('team_reads', team_reads);
    },

    // stories.js: a teammate's read of a loaded team story, heard as it happens (reader.js handle_realtime_update,
    // team:read), lists them among its readers, which redraws its row's pill and its open story's Read by line. A
    // story this list hasn't loaded is left alone.
    add_team_reader: function (story_hash, user_id, time) {
        var story = this.get_by_story_hash(story_hash);
        if (!story) return;
        var team_reads = NEWSBLUR.team_read_status.with_reader(story.get('team_reads'), user_id, time);
        if (team_reads) story.set('team_reads', team_reads);
    },

    // stories.js: this list's copy of a story takes a More like this (1) or Less like this (-1) press, or 0 for none
    // (reader.js press_relevance), with who made it on a team story (relevance_voted_by, null for none; undefined
    // leaves it alone, as on a person's own site), which redraws its row's arrows and its open story's More and Less.
    // Its read state and whether it is selected stay as they are. A story this list hasn't loaded is left alone.
    set_relevance_vote: function (story_hash, value, voted_by) {
        var story = this.get_by_story_hash(story_hash);
        if (!story) return;
        if (voted_by === undefined) {
            story.set('relevance_vote', value);
        } else {
            story.set({ relevance_vote: value, relevance_voted_by: value && voted_by ? voted_by : null });
        }
    },

    // stories.js: the open list's copy of a story the server says is read now (reader.js handle_realtime_update, which
    // then brings every other copy along with NEWSBLUR.reader.apply_story_read_status).
    mark_read_pubsub: function (story_hash) {
        var story = this.get_by_story_hash(story_hash);
        if (!story) return;
        // stories.js: a story read elsewhere, by a teammate on a team site or on another device, lowers the count of
        // the site that is open, whose feed: recount reader.js handle_realtime_update skips. One already read here
        // was counted when it was read.
        var previously_read = story.get('read_status');
        story.set('read_status', 1);
        this.update_read_count(story, { previously_read: previously_read });
        this.sync_briefing_read_status(story_hash, 1);
    },

    mark_unread_pubsub: function (story_hash) {
        var story = this.get_by_story_hash(story_hash);
        if (!story) return;
        // stories.js: a story marked unread elsewhere, by a teammate on a team site or on another device, raises the
        // count of the site that is open, as a read lowers it (mark_read_pubsub). One already unread here, such as
        // one this client marked unread itself (mark_unread), was counted then.
        var previously_unread = !story.get('read_status');
        story.set('read_status', 0);
        if (!previously_unread) this.update_read_count(story, { unread: true });
        this.sync_briefing_read_status(story_hash, 0);
    },

    set_story_read_status: function (story_hash, read_status, options, fallback_context) {
        var story = this.get_by_story_hash(story_hash);
        if (!story) return;
        if (options && 'read_context' in options &&
            options.read_context !== NEWSBLUR.assets.story_read_context(story, fallback_context)) return;
        story.set('read_status', read_status, options);
    },

    // stories.js: Keep briefing_data in sync with read_status changes so
    // that any re-render of the briefing view preserves the current state.
    sync_briefing_read_status: function (story_hash, read_status) {
        var data = NEWSBLUR.assets.briefing_data;
        if (!data || !data.briefings) return;
        _.each(data.briefings, function (briefing) {
            if (briefing.summary_story && briefing.summary_story.story_hash == story_hash) {
                briefing.summary_story.read_status = read_status;
            }
            _.each(briefing.curated_stories || [], function (s) {
                if (s.story_hash == story_hash) {
                    s.read_status = read_status;
                }
            });
        });
    },

    mark_unread: function (story) {
        var feed = story.feed();
        var story_hash = story.get('story_hash');
        var counts = this.story_read_counts(story);
        var previous = NEWSBLUR.reader.story_read_contexts([story_hash])[story_hash];
        // stories.js: as mark_read keeps it (reader.js follow_team_bulk_change).
        story.local_read_change_at = Date.now();

        NEWSBLUR.reader.apply_story_read_status(story_hash, 0);
        story.set('read_status', 0);
        NEWSBLUR.assets.mark_story_as_unread(story, _.bind(function () {
            this.update_read_count(story, { unread: true, counts: counts, previous: previous });
            if (feed) feed.force_update_counts();
        }, this), _.bind(function (data, statuses, http_read, origin) {
            var error = data && { error_marking_unread: true, message: data.message };
            if (statuses) {
                function apply(context, status) {
                    var read = status == null ? http_read : status;
                    var options = _.extend({ read_context: context }, read && error);
                    NEWSBLUR.reader.apply_story_read_status(story_hash, read, options);
                }
                _.each(statuses, function (status, context) { apply(context, status); });
                apply(null, http_read);
            } else {
                NEWSBLUR.reader.apply_story_read_status(story_hash, http_read, error);
            }
            if (!story.collection) {
                var original_read = statuses && statuses[origin];
                if (original_read == null) original_read = http_read;
                story.set('read_status', original_read, original_read && error);
            }
            this.update_read_count(story, { counts: counts, statuses: statuses, http_read: http_read });
            if (feed) feed.force_update_counts();
        }, this));
    },

    // stories.js: Capture the badges changed by this click before navigation changes the active feed or score.
    story_read_counts: function (story) {
        var score = story.score();
        var feed = story.feed();
        var active = story.collection === NEWSBLUR.assets.stories ? NEWSBLUR.assets.get_feed(NEWSBLUR.reader.active_feed) : null;
        if (story.collection && /^social:/.test(story.collection.read_context)) {
            active = NEWSBLUR.assets.get_feed(story.collection.read_context);
        }
        return {
            feed: feed,
            field: score > 0 ? 'ps' : score < 0 ? 'ng' : 'nt',
            feeds: _.uniq(_.compact([feed, active].concat(NEWSBLUR.assets.get_friend_feeds(story))))
        };
    },

    update_read_count: function (story, options) {
        options = options || {};
        if (options.previously_read) return;
        var counts = options.counts || this.story_read_counts(story);
        // stories.js: Each badge follows its subscription. Saved/Briefing status cannot undo an RSS count.
        function badge_status(feed, statuses, fallback) {
            if (!statuses) return fallback;
            var status = statuses[feed.id];
            if (feed === counts.feed) status = statuses.feed == null ? statuses.single_feed : statuses.feed;
            return status == null ? fallback : status;
        }
        var read = options.http_read == null ? (options.unread ? 0 : 1) : options.http_read;
        _.each(counts.feeds, function (feed) {
            var before = badge_status(feed, options.previous, options.unread ? 1 : 0);
            var after = badge_status(feed, options.statuses, read);
            if (before !== after) {
                feed.set(counts.field, Math.max(feed.get(counts.field) + before - after, 0), { instant: true });
            }
        });
    },

    store_failed_marked_read_story: function (story) {
        console.log(['Failed to mark story as read, storing for later', story, story.get('story_hash')]);

        var failed_stories = JSON.parse(localStorage.getItem("NB:failed_marked_read_stories")) || [];

        if (!_.contains(failed_stories, story.get('story_hash'))) {
            failed_stories.push(story.get('story_hash'));
        }

        localStorage.setItem("NB:failed_marked_read_stories", JSON.stringify(failed_stories));
    },

    retry_failed_marked_read_stories: function (failed_stories) {
        if (!failed_stories) {
            failed_stories = JSON.parse(localStorage.getItem("NB:failed_marked_read_stories")) || [];
        }
        if (failed_stories.length == 0) return;

        var failed_story = _.first(failed_stories);
        console.log(['Retrying failed marked read stories', failed_stories, failed_story]);
        var story = new NEWSBLUR.Models.Story({ 'story_hash': failed_story, read_status: 0 });

        NEWSBLUR.assets.mark_story_hash_as_read(story, _.bind(function (read) {
            localStorage.setItem("NB:failed_marked_read_stories",
                JSON.stringify(_.without(failed_stories, failed_story)));
            this.retry_failed_marked_read_stories();
        }, this), _.bind(function () {
            this.store_failed_marked_read_story(story);
        }, this), { retrying_failed: true });

        this.update_read_count(story, { previously_read: story.get('read_status') });
    },

    clear_previous_stories_stack: function () {
        this.previous_stories_stack = [];
        this.active_story = null;
    },

    select_previous_story: function () {
        if (this.previous_stories_stack.length) {
            var previous_story = this.previous_stories_stack.pop();
            if (previous_story.get('selected') ||
                previous_story.score() < NEWSBLUR.reader.get_unread_view_score()) {
                this.select_previous_story();
                return;
            }

            previous_story.set('selected', true);
        }
    },

    // ==================
    // = Model Managers =
    // ==================

    visible: function (score) {
        score = _.isUndefined(score) ? this.unread_view_score() : score;
        var relevance = this.relevance;

        return this.select(function (story) {
            if (relevance && NEWSBLUR.relevance_order.hides(relevance, story)) return false;
            return story.score() >= score || story.get('visible');
        });
    },

    last_visible: function (score) {
        score = _.isUndefined(score) ? this.unread_view_score() : score;
        var size = this.size();
        if (!size || size <= 0) return;

        for (var i = size - 1; i >= 0; i--) {
            var story = this.at(i);
            if (this.relevance && NEWSBLUR.relevance_order.hides(this.relevance, story)) continue;
            if (story.score() >= score || story.get('visible')) {
                return story;
            }
        }
    },

    visible_and_unread: function (score, include_active_story) {
        var active_story_id = this.active_story && this.active_story.id;
        score = _.isUndefined(score) ? this.unread_view_score() : score;
        var relevance = this.relevance;

        return this.select(function (story) {
            // stories.js: next unread goes group by group in a list in relevance order and skips collapsed groups.
            if (relevance && NEWSBLUR.relevance_order.hides(relevance, story)) return false;
            var visible = story.score() >= score || story.get('visible');
            var same_story = include_active_story && story.id == active_story_id;
            var read = !!story.get('read_status');

            return visible && (!read || same_story);
        });
    },

    hidden: function (score) {
        score = _.isUndefined(score) ? this.unread_view_score() : score;

        return this.select(function (story) {
            return story.score() < score && !story.get('visible');
        });
    },

    // stories.js: the intelligence a story needs to be listed. A list in relevance order (common/assetmodel.js
    // take_relevance_answer), the open list's or a dashboard module's, lists every story: training puts a story in
    // a group there and hides nothing. Any other list follows the reader's slider.
    unread_view_score: function () {
        if (this.relevance) return -2;
        return NEWSBLUR.reader.get_unread_view_score();
    },

    // stories.js: stories that join a list in relevance order inside it (an arrival at the top of its group, a page
    // of a group opened again), each at its place in the server's order. A story the list holds already is left out.
    // Returns the stories added, for views/story_titles_view.js to draw in place.
    insert_by_rank: function (stories) {
        var arriving = _.reject(stories, function (attributes) {
            return this.get_by_story_hash(attributes.story_hash);
        }, this);
        var inserted = _.map(arriving, function (attributes) {
            var at = NEWSBLUR.relevance_order.rank_index(this.models, attributes.relevance_rank);
            this.add(attributes, { at: at, silent: true });
            return this.at(at);
        }, this);
        if (inserted.length) this.trigger('add', { added: inserted.length, inserted: inserted });
        return inserted;
    },

    // stories.js: stories of a list in relevance order that a press moved take their new group and place, and go to
    // that place among the stories loaded (reader.js place_relevance_moves). places are each {story_hash, tier, rank}.
    // Returns the stories moved, in the list's order.
    move_by_rank: function (places) {
        var moved = _.compact(_.map(places, function (place) {
            var story = this.get_by_story_hash(place.story_hash);
            if (!story) return null;
            story.set({ relevance_tier: place.tier, relevance_rank: place.rank });
            this.models.splice(this.models.indexOf(story), 1);
            this.models.splice(NEWSBLUR.relevance_order.rank_index(this.models, place.rank), 0, story);
            return story;
        }, this));
        return _.sortBy(moved, function (story) { return this.indexOf(story); }, this);
    },

    // stories.js: stories of a list in relevance order that a press moved below where the list's paging has got to
    // leave it, for the page that reaches their new place to bring them (reader.js place_relevance_moves). Returns
    // the stories that left.
    remove_moved: function (story_hashes) {
        var left = _.compact(_.map(story_hashes, function (story_hash) {
            return this.get_by_story_hash(story_hash);
        }, this));
        if (left.length) this.remove(left, { silent: true });
        return left;
    },

    limit: function (count) {
        this.models = this.models.slice(0, count);
    },

    limit_visible_on_dashboard: function (count) {
        if (!NEWSBLUR.Globals.is_premium) count = 3;
        // var score = NEWSBLUR.reader.get_unread_view_score();

        while (this.models.length) {
            if (this.models.length <= count) return;
            var visible = this.visible();
            if (visible.length <= count) return;

            this.models.pop();
        }
    },

    // ===========
    // = Getters =
    // ===========

    get_next_story: function (direction, options) {
        options = options || {};
        if (direction == -1) return this.get_previous_story(options);

        var visible_stories = this.visible(options.score);
        console.log(['get_next_story', this.active_story, this == NEWSBLUR.assets.stories ? "stories" : "dashboard"]);
        if (!this.active_story) {
            return visible_stories[0];
        }

        var current_index = _.indexOf(visible_stories, this.active_story);

        if (current_index + 1 <= visible_stories.length) {
            return visible_stories[current_index + 1];
        }
    },

    get_previous_story: function (options) {
        options = options || {};
        var visible_stories = this.visible(options.score);

        if (!this.active_story) {
            return visible_stories[0];
        }

        var current_index = _.indexOf(visible_stories, this.active_story);

        if (current_index - 1 >= 0) {
            return visible_stories[current_index - 1];
        }
    },

    get_next_unread_story: function (options) {
        options = options || {};
        var visible_stories = this.visible_and_unread(options.score, true);
        if (!visible_stories.length) return;

        if (!this.active_story) {
            return visible_stories[0];
        }

        var current_index = _.indexOf(visible_stories, this.active_story);

        // The +1+1 is because the currently selected story is included, so it
        // counts for more than what is available.
        if (current_index + 1 + 1 <= visible_stories.length) {
            if (visible_stories[current_index + 1])
                return visible_stories[current_index + 1];
        } else if (current_index - 1 >= 0) {
            return visible_stories[current_index - 1];
        } else if (visible_stories.length == 1 && visible_stories[0] == this.active_story && !this.active_story.get('read_status')) {
            // If the current story is unread yet selected, switch it back.
            visible_stories[current_index].set('selected', false);
            return visible_stories[current_index];
        }
    },

    get_last_unread_story: function (unread_count, options) {
        options = options || {};
        var visible_stories = this.visible_and_unread(options.score);
        if (!visible_stories.length || visible_stories.length < unread_count) return;

        return _.last(visible_stories);
    },

    get_by_story_hash: function (story_hash) {
        return this.detect(function (s) { return s.get('story_hash') == story_hash; });
    },

    deselect: function () {
        this.each(function (story) {
            if (story.get('selected')) {
                story.set('selected', false);
            }
        });
    },

    // ==========
    // = Events =
    // ==========

    detect_selected_story: function (selected_story, selected) {
        if (selected) {
            // console.log(['detect_selected_story', selected, selected_story, this.active_story, this == NEWSBLUR.assets.stories ? "stories" : "dashboard"]);

            // Track read time for trending feeds feature
            var previous_story = this.active_story;
            if (previous_story && NEWSBLUR.ReadTimeTracker) {
                var prev_hash = previous_story.get('story_hash');
                var read_time = NEWSBLUR.ReadTimeTracker.get_and_reset_read_time(prev_hash);
                if (read_time > 0) {
                    // Queue the read time to be sent with next mark-as-read call
                    NEWSBLUR.assets.queue_read_time(prev_hash, read_time);
                }
            }

            this.deselect_other_stories(selected_story);
            this.active_story = selected_story;
            NEWSBLUR.reader.active_story = selected_story;
            this.previous_stories_stack.push(selected_story);

            // Start tracking read time for the new story
            if (NEWSBLUR.ReadTimeTracker) {
                NEWSBLUR.ReadTimeTracker.start_tracking(selected_story.get('story_hash'));
            }

            if (!selected_story.get('read_status')) {
                this.mark_read(selected_story);
            }
        } else {
            clearTimeout(this.read_story_delay);
        }
    }

});
