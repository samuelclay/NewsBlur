NEWSBLUR.Views.StoryShareView = Backbone.View.extend({

    events: {
        "click .NB-feed-story-share": "toggle_feed_story_share_dialog",
        "click .NB-sideoption-share-save": "mark_story_as_shared",
        "click .NB-sideoption-share-unshare": "mark_story_as_unshared",
        "click .NB-sideoption-share-crosspost-twitter": "toggle_twitter",
        "click .NB-sideoption-share-crosspost-facebook": "toggle_facebook",
        "click .NB-sideoption-share-quote-remove": "remove_quote",
        "click .NB-sideoption-share-highlight-trigger": "click_highlight_trigger",
        "click .NB-sideoption-share-highlight-option": "select_highlight_quote",
        "keypress .NB-sideoption-share-comments": "autosize",
        "keyup .NB-sideoption-share-comments": "update_share_button_label",
        "keydown .NB-sideoption-share-comments": "maybe_close",
        "click .NB-team-share-send": "toggle_team_send_picker"
    },

    initialize: function () {
        this.sideoptions_view = this.options.sideoptions_view;
        this.model.story_share_view = this;
        this.pending_quote = null;
        this.highlight_picker_open = false;
        this.listenTo(this.model, 'change:highlights', this.sync_highlight_picker);
    },

    render: function () {
        this.$el.html(this.render_html());
        return this;
    },

    // story_share_view.js: Single entry point shared by render(), StoryDetailView, and SocialPageStory.
    render_html: function () {
        var state = this.initial_share_state();
        this.pending_quote = state.quote || null;
        this.highlight_picker_open = false;

        return this.template({
            story: this.model,
            social_services: NEWSBLUR.assets.social_services,
            profile: NEWSBLUR.assets.user_profile,
            quote: state.quote,
            comments_without_quote: state.comments,
            highlights: this.story_highlights()
        });
    },

    // story_share_view.js: Prefer structured shared_quote from backend, falling back to leading <blockquote>.
    initial_share_state: function () {
        var shared_comments = this.model.get("shared_comments") || "";
        var extracted = this.extract_quote_from_comments(shared_comments);
        var shared_quote = this.model.get("shared_quote");
        var quote;
        if (shared_quote !== undefined && shared_quote !== null) {
            quote = _.string.trim(String(shared_quote));
        } else {
            quote = extracted.quote;
        }
        return {
            quote: quote,
            comments: extracted.comments
        };
    },

    story_highlights: function () {
        var raw = this.model && this.model.get('highlights');
        if (!_.isArray(raw)) return [];
        return _.chain(raw)
            .map(function (item) {
                return typeof item === 'string' ? _.string.trim(item) : '';
            })
            .filter(Boolean)
            .value();
    },

    template: _.template('\
    <div class="NB-sideoption-share-wrapper">\
        <div class="NB-sideoption-share">\
            <div class="NB-sideoption-share-wordcount"></div>\
            <% if (quote) { %>\
            <div class="NB-sideoption-share-quote">\
                <button type="button" class="NB-sideoption-share-quote-remove" aria-label="<%- gettext("Remove quote") %>" title="<%- gettext("Remove quote") %>">&times;</button>\
                <blockquote><%- quote %></blockquote>\
            </div>\
            <% } %>\
            <div class="NB-sideoption-share-highlights <% if (!highlights.length) { %>NB-hidden<% } %>">\
                <button type="button" class="NB-sideoption-share-highlight-trigger" aria-expanded="false">\
                    <span class="NB-sideoption-share-highlight-icon" aria-hidden="true"></span>\
                    <span class="NB-sideoption-share-highlight-label"><%- gettext("Quote highlight") %></span>\
                    <% if (highlights.length > 1) { %>\
                        <span class="NB-sideoption-share-highlight-count">(<%- highlights.length %>)</span>\
                    <% } %>\
                </button>\
                <div class="NB-sideoption-share-highlight-list NB-hidden" role="listbox" aria-label="<%- gettext("Story highlights") %>"></div>\
            </div>\
            <div class="NB-sideoption-share-title"><%- gettext("Comments:") %></div>\
            <textarea class="NB-sideoption-share-comments"><%- comments_without_quote %></textarea>\
            <div class="NB-menu-manage-story-share-save NB-modal-submit-green NB-sideoption-share-save NB-modal-submit-button"><%- gettext("Share") %></div>\
            <div class="NB-menu-manage-story-share-unshare NB-modal-submit-grey NB-sideoption-share-unshare NB-modal-submit-button <% if (!story.get("shared")) { %>NB-hidden<% } %>"><%- gettext("Delete Share") %></div>\
            <% if (NEWSBLUR.assets && NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root()) { %>\
                <div class="NB-team-share-divider"></div>\
                <button type="button" class="NB-team-share-send">\
                    <span class="NB-team-icon NB-team-icon-paper-plane" aria-hidden="true"></span>\
                    <%- gettext("Send to a teammate instead") %>\
                </button>\
                <div class="NB-team-share-send-slot"></div>\
            <% } %>\
        </div>\
    </div>\
    '),

    // story_share_view.js: inline "Send to a teammate" picker inside the Share panel (W3, Q10).
    toggle_team_send_picker: function (e) {
        e.preventDefault();
        var $slot = this.$('.NB-team-share-send-slot');
        if (this.team_send_picker) {
            this.team_send_picker.remove();
            this.team_send_picker = null;
            $slot.empty();
            this.resize({ resize_open: true });
            return;
        }
        var close = _.bind(function () {
            if (this.team_send_picker) {
                this.team_send_picker.remove();
                this.team_send_picker = null;
            }
            $slot.empty();
            this.resize({ resize_open: true });
        }, this);
        this.team_send_picker = new NEWSBLUR.Views.TeamSendPickerView({
            model: this.model,
            kind: 'send',
            inline: true,
            on_done: close,
            on_cancel: close
        });
        $slot.empty().append(this.team_send_picker.render().$el);
        this.resize({ resize_open: true });
    },

    // story_share_view.js: Single-pass HTML entity decoder so extracted quotes are plain text and never double-escaped.
    decode_html_entities: function (text) {
        if (!text) return '';
        var named = {
            amp: '&',
            lt: '<',
            gt: '>',
            quot: '"',
            apos: "'",
            nbsp: ' ',
            mdash: '\u2014',
            ndash: '\u2013',
            ldquo: '\u201C',
            rdquo: '\u201D',
            lsquo: '\u2018',
            rsquo: '\u2019',
            hellip: '\u2026'
        };
        var decoder = null;
        return String(text).replace(/&(#x[0-9a-f]+|#[0-9]+|[a-z][a-z0-9]+);/gi, function (entity, token) {
            var lower = token.toLowerCase();
            if (Object.prototype.hasOwnProperty.call(named, lower)) {
                return named[lower];
            }
            if (lower.charAt(0) === '#') {
                var is_hex = lower.charAt(1) === 'x';
                var codepoint = parseInt(lower.slice(is_hex ? 2 : 1), is_hex ? 16 : 10);
                if (!isNaN(codepoint) && codepoint >= 0 && codepoint <= 0x10FFFF) {
                    return String.fromCodePoint ? String.fromCodePoint(codepoint) : String.fromCharCode(codepoint);
                }
                return entity;
            }
            if (typeof document !== 'undefined' && document.createElement) {
                if (!decoder) decoder = document.createElement('textarea');
                decoder.innerHTML = entity;
                return decoder.value;
            }
            return entity;
        });
    },

    set_quote: function (text) {
        var clean_quote = _.string.trim(text || '');
        if (!clean_quote) {
            this.remove_quote();
            return;
        }
        this.pending_quote = clean_quote;
        var $share = this.$('.NB-sideoption-share');
        this.$('.NB-sideoption-share-quote').remove();

        var $remove = $(document.createElement('button')).attr({
            type: 'button',
            'aria-label': gettext('Remove quote'),
            title: gettext('Remove quote')
        }).addClass('NB-sideoption-share-quote-remove').text('\u00d7');
        var $blockquote = $(document.createElement('blockquote')).text(clean_quote);
        var $quote = $.make('div', { className: 'NB-sideoption-share-quote' }, [
            $remove[0],
            $blockquote[0]
        ]);
        var $anchor = $share.find('.NB-sideoption-share-highlights');
        if (!$anchor.length) {
            $anchor = $share.find('.NB-sideoption-share-title');
        }
        $anchor.before($quote);
        this.close_highlight_picker();
        this.update_share_button_label();
    },

    remove_quote: function () {
        this.pending_quote = null;
        this.$('.NB-sideoption-share-quote').remove();
        if (this.highlight_picker_open) {
            this.render_highlight_picker_options(this.story_highlights());
        }
        if (this.is_open) {
            this.resize({ resize_open: true });
        }
        this.update_share_button_label();
    },

    click_highlight_trigger: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var highlights = this.story_highlights();
        if (!highlights.length) return;

        if (highlights.length === 1) {
            this.set_quote(highlights[0]);
            if (this.is_open) {
                this.resize({ resize_open: true });
            }
            return;
        }

        if (this.highlight_picker_open) {
            this.close_highlight_picker();
        } else {
            this.open_highlight_picker(highlights);
        }
        if (this.is_open) {
            this.resize({ resize_open: true });
        }
    },

    open_highlight_picker: function (highlights) {
        highlights = highlights || this.story_highlights();
        if (highlights.length <= 1) {
            this.close_highlight_picker();
            return;
        }
        this.highlight_picker_open = true;
        this.render_highlight_picker_options(highlights);
        this.$('.NB-sideoption-share-highlight-list').removeClass('NB-hidden');
        this.$('.NB-sideoption-share-highlight-trigger')
            .addClass('NB-active')
            .attr('aria-expanded', 'true');
    },

    close_highlight_picker: function () {
        this.highlight_picker_open = false;
        this.$('.NB-sideoption-share-highlight-list').addClass('NB-hidden');
        this.$('.NB-sideoption-share-highlight-trigger')
            .removeClass('NB-active')
            .attr('aria-expanded', 'false');
    },

    render_highlight_picker_options: function (highlights) {
        var $list = this.$('.NB-sideoption-share-highlight-list');
        if (!$list.length) return;
        $list.empty();
        _.each(highlights, _.bind(function (text, index) {
            var is_selected = !!(this.pending_quote && this.pending_quote === text);
            var $option = $(document.createElement('button')).attr({
                type: 'button',
                role: 'option',
                'aria-selected': is_selected ? 'true' : 'false',
                'data-highlight-index': index
            }).addClass('NB-sideoption-share-highlight-option' + (is_selected ? ' NB-selected' : ''))
              .text(text);
            $list.append($option);
        }, this));
    },

    select_highlight_quote: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var index = parseInt($(e.currentTarget).attr('data-highlight-index'), 10);
        var highlights = this.story_highlights();
        if (isNaN(index) || !highlights[index]) return;

        this.set_quote(highlights[index]);
        if (this.is_open) {
            this.resize({ resize_open: true });
        }
    },

    sync_highlight_picker: function (options) {
        var $container = this.$('.NB-sideoption-share-highlights');
        if (!$container.length) return;

        var highlights = this.story_highlights();
        $container.toggleClass('NB-hidden', !highlights.length);

        var $trigger = $container.find('.NB-sideoption-share-highlight-trigger');
        $trigger.find('.NB-sideoption-share-highlight-count').remove();
        if (highlights.length > 1) {
            var $count = $(document.createElement('span'))
                .addClass('NB-sideoption-share-highlight-count')
                .text('(' + highlights.length + ')');
            $trigger.append($count);
        }

        if (this.highlight_picker_open) {
            if (highlights.length <= 1) {
                this.close_highlight_picker();
            } else {
                this.render_highlight_picker_options(highlights);
            }
        }

        if (this.is_open && !(options && options.skip_resize)) {
            this.resize({ resize_open: true });
        }
    },

    extract_quote_from_comments: function (comments) {
        if (!comments) return { quote: '', comments: '' };

        var match = comments.match(/^<blockquote>([\s\S]*?)<\/blockquote>\s*/i);
        if (match) {
            var raw_quote = match[1].replace(/<br\s*\/?>/gi, '\n').replace(/<[^>]+>/g, '');
            var decode = (this && this.decode_html_entities)
                ? _.bind(this.decode_html_entities, this)
                : NEWSBLUR.Views.StoryShareView.prototype.decode_html_entities;
            return {
                quote: _.string.trim(decode(raw_quote)),
                comments: comments.substring(match[0].length)
            };
        }
        return { quote: '', comments: comments };
    },

    build_comments_with_quote: function (comments) {
        var quote = _.string.trim(this.pending_quote || '');
        if (quote) {
            var quote_html = '<blockquote>' + _.escape(quote) + '</blockquote>';
            if (comments) {
                return quote_html + '\n' + comments;
            }
            return quote_html;
        }
        return comments;
    },

    toggle_feed_story_share_dialog: function (options) {
        options = options || {};
        var feed_id = this.model.get('story_feed_id');
        var $sideoption = this.$('.NB-sideoption.NB-feed-story-share');
        var $sideoption_container = this.$('.NB-feed-story-sideoptions-container');
        var $share = this.$('.NB-sideoption-share-wrapper');
        var $story_content = this.$('.NB-feed-story-content,.NB-story-content');
        var $story_wrapper = this.$('.NB-story-content-container');
        var $comment_input = this.$('.NB-sideoption-share-comments');
        var $story_comments = this.$('.NB-feed-story-comments');
        var $unshare_button = this.$('.NB-sideoption-share-unshare');
        var $twitter_button = this.$('.NB-sideoption-share-crosspost-twitter');
        var $facebook_button = this.$('.NB-sideoption-share-crosspost-facebook');

        if (options.close ||
            ($sideoption.hasClass('NB-active') && !options.resize_open)) {
            // Close
            this.is_open = false;
            this.close_highlight_picker();
            this.resize({ close: true });
            NEWSBLUR.reader.blur_to_page();
        } else {
            // Open/resize
            this.is_open = true;
            if (!options.resize_open) {
                this.$('.NB-error').remove();
            }
            $sideoption.addClass('NB-active');
            $unshare_button.toggleClass('NB-hidden', !this.model.get("shared"));
            $twitter_button.removeClass('NB-active');
            $facebook_button.removeClass('NB-active');
            this.sync_highlight_picker({ skip_resize: true });
            this.update_share_button_label();
            this.$('textarea').autosize();

            if (options.animate_scroll) {
                var $scroll_container = NEWSBLUR.reader.$s.$story_titles;
                if (_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                    $scroll_container = this.model.latest_story_detail_view.$el.parent();
                }
                $scroll_container.stop().scrollTo(this.$el, {
                    duration: 600,
                    queue: false,
                    easing: 'easeInOutQuint',
                    offset: this.model.latest_story_detail_view.$el.height() -
                        $scroll_container.height()
                });
            }

            this.resize(options);

            var share = _.bind(function (e) {
                e.preventDefault();
                this.mark_story_as_shared({ 'source': 'sideoption' });
            }, this);
            var $comments = $('.NB-sideoption-share-comments', $share);
            $comments.unbind('keydown.story_share').unbind('keypress.story_share')
                .on('keydown.story_share', function (e) {
                    if (NEWSBLUR.KeyboardShortcuts && NEWSBLUR.KeyboardShortcuts.matches_editor_shortcut(e, 'submit_comment')) {
                        share(e);
                    }
                })
                .bind('keypress.story_share', 'esc', blur);
            $comments.focus();
        }
    },

    blur: function () {
        NEWSBLUR.reader.blur_to_page();
    },

    resize: function (options) {
        options = options || {};
        var $sideoption_container = this.$('.NB-feed-story-sideoptions-container');
        var $share_wrapper = this.$('.NB-sideoption-share-wrapper');
        var $share_content = this.$('.NB-sideoption-share');
        var $story_content = this.$('.NB-feed-story-content,.NB-story-content');
        var $story_comments = this.$('.NB-feed-story-comments');
        var $sideoption = this.$('.NB-sideoption.NB-feed-story-share');

        // story_share_view.js: on a phone the form slides up as a sheet instead of opening in
        // the story (mobile_layout_view.js Sideoption sheets), so there is no height to animate.
        if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.sideoption_sheet(this, $share_wrapper, {
            close: options.close,
            dismiss: _.bind(this.toggle_feed_story_share_dialog, this, { close: true })
        })) {
            options.immediate = true;
        }

        // story_share_view.js: Let the manage menu confirm slot expand when quotes or highlight pickers open.
        var $manage_confirm = $share_wrapper.closest('.NB-menu-manage-story-share-confirm');
        if ($manage_confirm.length && !options.close) {
            $manage_confirm.css('height', 'auto');
        }

        var $share_clone = $share_wrapper.clone();
        $share_wrapper.after($share_clone.css({
            'height': options.close ? 0 : 'auto',
            'position': 'absolute',
            'visibility': 'hidden',
            'display': 'block'
        }));
        var sideoption_content_height = $share_clone.height();
        $share_clone.remove();
        var new_sideoptions_height = $sideoption_container.height() - $share_wrapper.height() + sideoption_content_height;

        if (!options.close) {
            $share_wrapper.addClass('NB-active');
            $sideoption.addClass('NB-active');
        }

        $share_wrapper.animate({
            'height': sideoption_content_height
        }, {
            'duration': options.immediate ? 0 : options.duration || 350,
            'easing': 'easeInOutQuint',
            'queue': false,
            'complete': _.bind(function () {
                if (NEWSBLUR.app.story_list) {
                    NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
                }
                if (options.close) {
                    $share_wrapper.removeClass('NB-active');
                    $sideoption.removeClass('NB-active');
                }
                if (this.sideoptions_view && this.sideoptions_view.story_view) {
                    this.sideoptions_view.story_view.update_sideoptions_sticky_state();
                }
            }, this)
        });

        var sideoptions_height = $sideoption_container.height();
        var content_height = $story_content.height();
        var comments_height = $story_comments.height();
        var left_height = content_height + comments_height;
        var original_height = $story_content.data('original_height') || content_height;

        // In sticky-sideoptions mode, the parent .NB-story-content-container's
        // min-height (set in update_sideoptions_sticky_state) handles growing
        // the story area when the sideoptions stack is taller than the story.
        // Growing $story_content directly here would feed back into
        // $sideoption_container.height() on the next autosize keystroke and
        // runaway-grow the story.
        var is_sticky_sideoptions = this.sideoptions_view &&
            this.sideoptions_view.story_view &&
            this.sideoptions_view.story_view.$el.hasClass('NB-story-sideoptions-sticky');

        if (is_sticky_sideoptions) {
            if ($story_content.data('original_height')) {
                $story_content.css('height', '');
                $story_content.removeData('original_height');
            }
            if (this.sideoptions_view &&
                this.sideoptions_view.save_view &&
                this.sideoptions_view.save_view.is_open &&
                !options.from_save_view) {
                this.sideoptions_view.save_view.resize({ from_share_view: true });
            }
        } else if (!NEWSBLUR.reader.flags.narrow_content &&
            !options.close && new_sideoptions_height >= original_height) {
            // Sideoptions too big, embiggen left side
            $story_content.animate({
                'height': new_sideoptions_height
            }, {
                'duration': 350,
                'easing': 'easeInOutQuint',
                'queue': false,
                'complete': function () {
                    if (NEWSBLUR.app.story_list) {
                        NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
                    }
                }
            });
            if (!$story_content.data('original_height')) {
                $story_content.data('original_height', content_height);
            }
        } else if (!NEWSBLUR.reader.flags.narrow_content) {
            // Content is bigger, move content back to normal
            if ($story_content.data('original_height') && !this.sideoptions_view.save_view.is_open) {
                $story_content.animate({
                    'height': $story_content.data('original_height')
                }, {
                    'duration': 300,
                    'easing': 'easeInOutQuint',
                    'queue': false,
                    'complete': function () {
                        if (NEWSBLUR.app.story_list) {
                            NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
                        }
                    }
                });
            } else if (this.sideoptions_view &&
                this.sideoptions_view.save_view &&
                this.sideoptions_view.save_view.is_open &&
                !options.from_save_view) {
                this.sideoptions_view.save_view.resize({ from_share_view: true });
            }
        }

        if (NEWSBLUR.app.story_list) {
            NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
        }
    },

    mark_story_as_shared: function (options) {
        options = options || {};
        var $share_button = this.$('.NB-sideoption-share-save');
        var $share_button_menu = $('.NB-menu-manage .NB-menu-manage-story-share-save');
        var $share_menu = $share_button_menu.closest('.NB-sideoption-share');
        var $twitter_button = this.$('.NB-sideoption-share-crosspost-twitter');
        var $facebook_button = this.$('.NB-sideoption-share-crosspost-facebook');
        var $comments_sideoptions = this.$('.NB-sideoption-share-comments');
        var $comments_menu = $('.NB-sideoption-share-comments', $share_menu);
        var raw_comments = _.string.trim(((options.source == 'menu' ? $comments_menu : $comments_sideoptions).val()) || '');
        var quote = _.string.trim(this.pending_quote || '');
        var comments = this.build_comments_with_quote(raw_comments);
        this._last_submitted_share = {
            quote: quote,
            comments: comments
        };
        if (this.options.on_social_page) {
            var source_user_id = NEWSBLUR.Globals.blurblog_user_id;
        } else if (_.contains(['river:blurblogs', 'river:global'], NEWSBLUR.reader.active_feed)) {
            var friends = this.model.get('friend_user_ids');
            var source_user_id = friends && friends[0];
        } else {
            var feed = NEWSBLUR.assets.get_feed(NEWSBLUR.reader.active_feed);
            var source_user_id = feed && feed.get('user_id');
        }
        var post_to_services = _.compact([
            $twitter_button.hasClass('NB-active') && 'twitter',
            $facebook_button.hasClass('NB-active') && 'facebook',
        ]);

        $share_button.addClass('NB-saving').addClass('NB-disabled').text(gettext('Sharing...'));
        $share_button_menu.addClass('NB-saving').addClass('NB-disabled').text(gettext('Sharing...'));

        var data = {
            story_id: this.model.id,
            story_feed_id: this.model.get('story_feed_id'),
            comments: comments,
            quote: quote,
            source_user_id: source_user_id,
            relative_user_id: NEWSBLUR.Globals.blurblog_user_id,
            post_to_services: post_to_services
        };
        NEWSBLUR.assets.mark_story_as_shared(data, _.bind(this.post_share_story, this, true), _.bind(function (data) {
            this.post_share_error(data, true);
        }, this));

        if (NEWSBLUR.reader) {
            NEWSBLUR.reader.blur_to_page();
        }

        if (_.contains(post_to_services, 'facebook')) {
            NEWSBLUR.reader.open_facebook_modal();
        }
    },

    mark_story_as_unshared: function (options) {
        options = options || {};
        var $unshare_button = this.$('.NB-sideoption-share-unshare');
        var $unshare_button_menu = $('.NB-menu-manage-story-share-unshare');
        var $share_menu = $unshare_button_menu.closest('.NB-sideoption-share');

        $unshare_button.addClass('NB-saving').addClass('NB-disabled').text(gettext('Deleting...'));
        var params = {
            story_id: this.model.id,
            story_feed_id: this.model.get('story_feed_id'),
            relative_user_id: NEWSBLUR.Globals.blurblog_user_id
        };
        NEWSBLUR.assets.mark_story_as_unshared(params, _.bind(this.post_share_story, this, false), _.bind(function (data) {
            this.post_share_error(data, false);
        }, this));

        if (NEWSBLUR.reader) {
            NEWSBLUR.reader.blur_to_page();
        }
    },

    post_share_story: function (shared, data) {
        this.pending_quote = null;
        this.close_highlight_picker();
        if (!shared) {
            this.model.set({
                shared_comments: '',
                shared_quote: ''
            }, { silent: true });
        } else if (data && data.story) {
            var updates = {};
            if (data.story.shared_comments !== undefined) {
                updates.shared_comments = data.story.shared_comments;
            }
            if (data.story.shared_quote !== undefined) {
                updates.shared_quote = data.story.shared_quote;
            }
            if (!_.isEmpty(updates)) {
                this.model.set(updates, { silent: true });
            }
        } else if (this._last_submitted_share) {
            this.model.set({
                shared_comments: this._last_submitted_share.comments,
                shared_quote: this._last_submitted_share.quote
            }, { silent: true });
        }
        this._last_submitted_share = null;

        this.model.set("shared", shared);
        this.model.trigger('change:comments', data);

        var $share_star = this.model.story_title_view && this.model.story_title_view.$('.NB-storytitles-share');
        var $share_button = this.$('.NB-sideoption-share-save');
        var $unshare_button = this.$('.NB-sideoption-share-unshare');
        var $share_sideoption = this.$('.NB-feed-story-share .NB-sideoption-title');
        var $comments_sideoptions = this.$('.NB-sideoption-share-comments');
        var shared_text = this.model.get('shared') ? gettext('Shared') : gettext('Unshared');

        this.toggle_feed_story_share_dialog({ 'close': true });
        $share_button.removeClass('NB-saving').removeClass('NB-disabled').text(gettext('Share'));
        $unshare_button.removeClass('NB-saving').removeClass('NB-disabled').text(gettext('Delete Share'));
        $share_sideoption.text(shared_text).closest('.NB-sideoption');

        // story_share_view.js: Re-sync quote and comment textarea from shared_quote / shared_comments.
        var state = this.initial_share_state();
        $comments_sideoptions.val(state.comments);
        this.$('.NB-sideoption-share-quote').remove();
        if (state.quote) {
            this.set_quote(state.quote);
        } else {
            this.update_share_button_label();
        }

        if (this.options.on_social_page) {
            this.model.social_page_story.$el.toggleClass('NB-story-shared', this.model.get('shared'));
            this.model.social_page_story.replace_shares_and_comments(data);
        } else {
            NEWSBLUR.reader.hide_confirm_story_share_menu_item(true);
        }

        if (NEWSBLUR.ReaderToast) {
            // story_share_view.js confirms share/unshare actions in the unified 6F Top Band-Strip card.
            NEWSBLUR.ReaderToast.show({
                title: shared_text,
                style: this.model.get('shared') ? 'success' : 'info',
                accent_color: NEWSBLUR.ReaderToast.feed_accent_color(this.model),
                auto_dismiss_ms: 1600
            });
        }

        if (this.model.get('shared') && $share_star) {
            $share_star.attr({ 'title': gettext('Shared!') });
            $share_star.tipsy({
                gravity: 'sw',
                fade: true,
                trigger: 'manual',
                offsetOpposite: -1
            });
            var tipsy = $share_star.data('tipsy');
            tipsy.enable();
            tipsy.show();

            _.delay(function () {
                if (tipsy.enabled) {
                    tipsy.hide();
                    tipsy.disable();
                }
            }, 850);
        }

        if (NEWSBLUR.app.story_list) {
            NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
        }


    },

    post_share_error: function (data, shared) {
        var $share_button = this.$('.NB-sideoption-share-save');
        var $unshare_button = this.$('.NB-sideoption-share-unshare');
        var $share_button_menu = $('.NB-menu-manage .NB-menu-manage-story-share-save');
        var message = data && data.message || (shared ?
            gettext("Sorry, this story could not be shared. Probably Adblock.") :
            gettext("Sorry, this story could not be unshared. Probably Adblock."));

        if (!NEWSBLUR.Globals.is_authenticated) {
            message = gettext("You need to be logged in to share a story.");
        }
        var $error = $.make('div', { className: 'NB-error' }, message);

        $share_button.removeClass('NB-saving').removeClass('NB-disabled').text(gettext('Share'));
        $unshare_button.removeClass('NB-saving').removeClass('NB-disabled').text(gettext('Delete Share'));
        $share_button.siblings('.NB-error').remove();
        $share_button.after($error);

        if ($share_button_menu.length) {
            $share_button_menu.removeClass('NB-disabled').text(gettext('Share'));
            $share_button_menu.siblings('.NB-error').remove();
            $share_button_menu.after($error.clone());
        }
        this.toggle_feed_story_share_dialog({ 'resize_open': true });
        NEWSBLUR.log(["post_share_error", data, shared, message, $share_button, $unshare_button, $share_button_menu, $error]);
    },

    autosize: function () {
        this.resize({ duration: 100 });
    },

    update_share_button_label: function () {
        var $comment_input = this.$('.NB-sideoption-share-comments');
        var $share_button = this.$('.NB-sideoption-share-save,.NB-menu-manage-story-share-save');
        var $unshare_button = this.$('.NB-sideoption-share-unshare');
        var has_comment = !_.string.isBlank($comment_input.val() || '');
        var has_quote = !_.string.isBlank(this.pending_quote || '');

        $share_button.removeClass('NB-saving').removeClass('NB-disabled');
        $unshare_button.toggleClass('NB-hidden', !this.model.get('shared'));

        if (has_comment) {
            $share_button.text(gettext('Share with comment'));
        } else if (has_quote) {
            $share_button.text(gettext('Share with quote'));
        } else {
            $share_button.text(gettext('Share'));
        }
    },

    count_selected_words_when_sharing_story: function ($feed_story) {
        var $wordcount = $('.NB-sideoption-share-wordcount', $feed_story);

    },

    toggle_twitter: function () {
        var $twitter_button = this.$('.NB-sideoption-share-crosspost-twitter');

        $twitter_button.toggleClass('NB-active', !$twitter_button.hasClass('NB-active'));
    },

    toggle_facebook: function () {
        var $facebook_button = this.$('.NB-sideoption-share-crosspost-facebook');

        $facebook_button.toggleClass('NB-active', !$facebook_button.hasClass('NB-active'));
    },

    maybe_close: function (e) {
        if (e.which == 27) {
            e.preventDefault();
            e.stopPropagation();
            this.toggle_feed_story_share_dialog({ close: true });
            return false;
        }
    }


});
