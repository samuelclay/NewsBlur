// reader_add_feed.js and reader_feed_exception.js use the same write-only login fields.
NEWSBLUR.FeedLogin = {
    privacy_notice: function (show_login_help) {
        var notice = gettext("This feed is private. Other readers can’t find it in search or subscribe to it.");
        if (show_login_help) {
            notice += ' ' + gettext('NewsBlur encrypts and stores your login to fetch this feed. Use a feed-specific password if available.');
        }
        return $.make('div', { className: 'NB-private-feed-notice' }, notice);
    },

    fields: function (cancel) {
        var login = gettext('Feed login');
        var username = gettext('Username or email...');
        var header = gettext('Header name');

        return $.make('div', { className: 'NB-add-input-row NB-feed-auth' }, [
            $.make('select', { className: 'NB-feed-auth-type', 'aria-label': login }, [
                $.make('option', { value: 'basic' }, gettext('HTTP Basic')),
                $.make('option', { value: 'bearer' }, gettext('Bearer token')),
                $.make('option', { value: 'cookie' }, gettext('Cookie')),
                $.make('option', { value: 'header' }, gettext('Custom header'))
            ]),
            $.make('input', {
                type: 'text', className: 'NB-feed-auth-username', autocomplete: 'off',
                placeholder: username, 'aria-label': username, spellcheck: 'false'
            }),
            $.make('input', {
                type: 'text', className: 'NB-feed-auth-header', autocomplete: 'off',
                placeholder: header, 'aria-label': header, spellcheck: 'false'
            }),
            $.make('input', {
                type: 'password', className: 'NB-feed-auth-secret', autocomplete: 'new-password',
                'aria-describedby': cancel ? 'NB-add-error-message' : 'NB-login-error'
            }),
            cancel && $.make('button', { type: 'button', className: 'NB-feed-auth-cancel' }, gettext('Cancel')),
            this.privacy_notice(true)
        ]);
    },

    change_method: function ($fields) {
        var method = $fields.find('.NB-feed-auth-type').val();
        var label = {
            basic: gettext('Password (optional)'), bearer: gettext('Bearer token'),
            cookie: gettext('Cookie'), header: gettext('Header value')
        }[method];
        $fields.find('.NB-feed-auth-username').val('').toggleClass('NB-hidden', method !== 'basic');
        $fields.find('.NB-feed-auth-header').val('').toggleClass('NB-hidden', method !== 'header');
        $fields.find('.NB-feed-auth-secret').val('').attr('placeholder', label).attr('aria-label', label);
    },

    values: function ($fields) {
        var options = {};
        options.feed_auth_type = $fields.find('.NB-feed-auth-type').val();
        options.feed_auth_secret = $fields.find('.NB-feed-auth-secret').val();
        if (options.feed_auth_type === 'basic') {
            options.feed_auth_username = $fields.find('.NB-feed-auth-username').val();
        } else if (options.feed_auth_type === 'header') {
            options.feed_auth_header = $fields.find('.NB-feed-auth-header').val();
        }
        return options;
    }
};

NEWSBLUR.ReaderAddFeed = NEWSBLUR.ReaderPopover.extend({

    className: "NB-add-popover",

    options: {
        'width': 608,
        'popover_class': 'NB-add-popover-container',
        'anchor': function () {
            return NEWSBLUR.reader.$s.$add_button;
        },
        'placement': 'top -left',
        offset: {
            top: 6,
            left: 3
        },
        'onOpen': _.bind(function () {
            this.focus_add_feed();
        }, this)
    },

    events: {
        "click .NB-modal-cancel": "close",
        "click .NB-add-url-submit": "save_add_url",
        "click .NB-add-folder-icon": "open_add_folder",
        "click .NB-add-folder-submit": "save_add_folder",
        "click .NB-add-import-button": "close_and_open_import",
        "click .NB-add-discover-trending": "close_and_open_trending",
        "mouseenter .NB-add-discover-popular": "show_popular_flyout",
        "mouseleave .NB-add-discover-popular": "hide_popular_flyout",
        "click .NB-add-discover-popular-category": "close_and_open_popular_category",
        "click .NB-add-discover-source": "close_and_open_discover_tab",
        "focus .NB-add-url": "handle_focus_add_site",
        "blur .NB-add-url": "handle_blur_add_site",
        "input .NB-add-url": "handle_url_change",
        "click .NB-feed-auth-toggle": "toggle_feed_auth",
        "click .NB-feed-auth-cancel": "toggle_feed_auth",
        "change .NB-feed-auth-type": "change_feed_auth_type",
        "click .NB-feed-auth-upgrade": "upgrade_feed_auth",
        "click .NB-add-open-usage-credits": "open_usage_credits",
        "change .NB-folders": "update_folder_placeholder"
    },

    initialize: function (options) {
        this.options = _.extend({}, this.options, options);
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this);
        this.model = NEWSBLUR.assets;
        this.render();
        this.handle_keystrokes();
        this.setup_autocomplete();
        this.handle_url_change();

        // this.setup_chosen();
        this.focus_add_feed();
    },

    on_show: function () {
        this.options.onOpen();
    },

    close: function () {
        // reader_popover.js keeps the last popover around after dismissal.
        this.$('.NB-add-url').val('');
        this.clear_feed_auth();
        this.options.url = '';
        return NEWSBLUR.ReaderPopover.prototype.close.apply(this, arguments);
    },

    render: function () {
        var self = this;
        var login = gettext('Feed login');

        NEWSBLUR.ReaderPopover.prototype.render.call(this);

        this.$el.html($.make('div', { className: 'NB-add' }, [
            $.make('div', { className: 'NB-add-form' }, [
                $.make('div', { className: 'NB-fieldset NB-modal-submit' }, [
                    $.make('div', { className: 'NB-add-header' }, [
                        $.make('span', { className: 'NB-add-header-icon' }, '+'),
                        $.make('span', gettext('Add any site or feed')),
                        $.make('div', { className: 'NB-add-folder-row' }, [
                            $.make('span', { className: 'NB-add-folder-label' }, gettext('in')),
                            NEWSBLUR.utils.make_folders(this.opened_folder_value(), null, null, null, null, { team_values: true }),
                            $.make('div', { className: 'NB-add-folder-icon', title: gettext("New folder"), role: "button" })
                        ])
                    ]),
                    $.make('div', { className: 'NB-add-input-row' }, [
                        $.make('input', { type: 'text', id: 'NB-add-url', className: 'NB-add-url', name: 'url', value: self.options.url, placeholder: gettext('Site URL, name, or describe what you want to read') }),
                        $.make('div', { className: 'NB-loading' }),
                        $.make('div', { className: 'NB-add-url-submit' }, gettext('Add site'))
                    ]),
                    $.make('button', { type: 'button', className: 'NB-feed-auth-toggle NB-hidden' }, login),
                    NEWSBLUR.FeedLogin.fields(true).addClass('NB-hidden'),
                    $.make('div', { className: 'NB-add-x-hint NB-hidden' }),
                    $.make('div', { className: "NB-add-folder NB-hidden" }, [
                        $.make('div', { className: 'NB-add-folder-input-row' }, [
                            $.make('input', { type: 'text', id: 'NB-add-folder', className: 'NB-add-folder-input', name: 'new_folder_name', placeholder: gettext("New folder name...") }),
                            $.make('div', { className: 'NB-loading' }),
                            $.make('div', { className: 'NB-add-folder-submit' }, gettext('Create'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-group NB-error' }, [
                        $.make('div', { className: 'NB-error-message', id: 'NB-add-error-message', role: 'alert' })
                    ])
                ]),
                $.make('div', { className: 'NB-fieldset NB-add-discover-section' }, [
                    $.make('div', { className: 'NB-add-discover-divider' }, [
                        $.make('span', gettext('Discover more to read'))
                    ]),
                    $.make('div', { className: 'NB-add-discover-sources' }, [
                        $.make('div', { className: 'NB-add-discover-source', 'data-tab': 'youtube' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/lucide/youtube.svg' }),
                            $.make('span', 'YouTube')
                        ]),
                        $.make('div', { className: 'NB-add-discover-source', 'data-tab': 'reddit' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/phosphor-fill/reddit-logo-fill.svg', className: 'NB-mono' }),
                            $.make('span', 'Reddit')
                        ]),
                        $.make('div', { className: 'NB-add-discover-source', 'data-tab': 'newsletters' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/lucide/mail.svg' }),
                            $.make('span', gettext('Newsletters'))
                        ]),
                        $.make('div', { className: 'NB-add-discover-source', 'data-tab': 'podcasts' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/lucide/podcast.svg' }),
                            $.make('span', gettext('Podcasts'))
                        ]),
                        $.make('div', { className: 'NB-add-discover-source', 'data-tab': 'google-news' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/lucide/newspaper.svg', className: 'NB-mono' }),
                            $.make('span', gettext('Google News'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-add-discover-buttons' }, [
                        $.make('div', { className: 'NB-add-discover-btn NB-add-discover-trending' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/nouns/pulse.svg' }),
                            $.make('span', gettext('Trending'))
                        ]),
                        $.make('div', { className: 'NB-add-discover-btn NB-add-discover-popular' }, [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/heroicons-solid/fire.svg' }),
                            $.make('span', gettext('Popular')),
                            $.make('span', { className: 'NB-add-discover-popular-arrow' }, '\u25BE'),
                            $.make('div', { className: 'NB-add-discover-popular-flyout NB-hidden' }, [
                                $.make('div', { className: 'NB-add-discover-popular-flyout-inner' })
                            ])
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-fieldset NB-anonymous-ok NB-modal-submit NB-hidden' }, [
                    $.make('h5', [
                        gettext('Import feeds')
                    ]),
                    $.make('div', { className: 'NB-fieldset-fields' }, [
                        $.make('div', { className: 'NB-add-import-button NB-modal-submit-green NB-modal-submit-button' }, [
                            gettext('Import from Google Reader or upload OPML'),
                            $.make('img', { className: 'NB-add-google-reader-arrow', src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/silk/arrow_right.png' })
                        ]),
                        $.make('div', { className: 'NB-add-danger' }, (NEWSBLUR.Globals.is_authenticated && _.size(this.model.feeds) > 0 && [
                            $.make('img', { src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/silk/server_go.png' }),
                            gettext('This will erase all existing feeds and folders.')
                        ]))
                    ])
                ])
            ])
        ]));

        if (NEWSBLUR.Globals.is_anonymous) {
            this.$el.addClass('NB-signed-out');
        }

        return this;
    },

    focus_add_feed: function () {
        var $add = this.options.init_folder ?
            this.$('.NB-add-folder-input') :
            this.$('.NB-add-url');
        if (!NEWSBLUR.Globals.is_anonymous) {
            _.delay(_.bind(function () {
                if (this.options.init_folder) {
                    this.open_add_folder();
                }
                $add.focus();
            }, this), 200);
        }
    },

    setup_autocomplete: function () {
        var self = this;
        var $add = this.$('.NB-add-url');

        $add.autocomplete({
            minLength: 1,
            appendTo: ".NB-add-form",
            source: function (request, response) {
                if (self.feed_auth_url || self.has_url_credentials(request.term)) {
                    response([]);
                    return;
                }
                // reader_add_feed.js: a term with a space still autocompletes site names, and also offers
                // the Describe search as the row nearest the input (items are prepended, so index 0 sits lowest).
                var describe_item = self.make_describe_item(request.term);
                var with_describe = function (items) {
                    return describe_item ? [describe_item].concat(items) : items;
                };
                $add.addClass('NB-autocomplete-loading');
                $.getJSON('/discover/autocomplete', { term: request.term })
                    .done(function (data) {
                        response(with_describe(data.slice(0, 10)));
                    })
                    .fail(function () {
                        response(with_describe([]));
                    })
                    .always(function () {
                        $add.removeClass('NB-autocomplete-loading');
                    });
            },
            position: {
                my: "left bottom",
                at: "left top",
                collision: "none"
            },
            select: function (e, ui) {
                if (ui.item.describe) {
                    self.open_describe(ui.item.term);
                    return false;
                }
                $add.val(ui.item.value);
                self.handle_url_change();
                return false;
            },
            search: function (e, ui) {
            },
            open: function (e, ui) {
                if (!$add.is(":focus")) {
                    e.preventDefault();
                    $add.autocomplete('close');
                    return false;
                }
            },
            close: function (e, ui) {
            },
            change: function (e, ui) {
            }
        }).data("ui-autocomplete")._renderItem = function (ul, item) {
            if (item.describe) {
                return $.make('li', [
                    $.make('a', { className: 'NB-autocomplete-item NB-autocomplete-describe' }, [
                        $.make('img', { className: 'NB-add-autocomplete-favicon NB-autocomplete-describe-icon', src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/lucide/sparkles.svg' }),
                        $.make('div', { className: 'NB-autocomplete-content' }, [
                            $.make('div', { className: 'NB-autocomplete-top-row' }, [
                                $.make('div', { className: 'NB-add-autocomplete-title' }, interpolate(gettext('Find feeds about \u201c%(term)s\u201d'), {term: _.escape(item.term)}, true))
                            ]),
                            $.make('div', { className: 'NB-autocomplete-bottom-row' }, [
                                $.make('div', { className: 'NB-add-autocomplete-address' }, gettext('Describe what you want to read and let NewsBlur find matching feeds'))
                            ])
                        ])
                    ])
                ]).data("ui-autocomplete-item", item).prependTo(ul);
            }
            var feed = new NEWSBLUR.Models.Feed(item);
            var freshness = self.make_freshness_indicator(item.last_story_date);
            var num_subscribers = Math.max(0, item.num_subscribers);
            var subscriber_text = interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", num_subscribers), {count: Inflector.commas(num_subscribers)}, true);
            return $.make('li', [
                $.make('a', { className: 'NB-autocomplete-item' }, [
                    $.favicon_el(feed, {
                        image_class: 'NB-add-autocomplete-favicon',
                        emoji_class: 'NB-add-autocomplete-favicon NB-feed-emoji',
                        colored_class: 'NB-add-autocomplete-favicon NB-feed-icon-colored'
                    }),
                    $.make('div', { className: 'NB-autocomplete-content' }, [
                        $.make('div', { className: 'NB-autocomplete-top-row' }, [
                            $.make('div', { className: 'NB-add-autocomplete-title' }, item.label),
                            $.make('div', { className: 'NB-add-autocomplete-subscribers' }, subscriber_text)
                        ]),
                        $.make('div', { className: 'NB-autocomplete-bottom-row' }, [
                            $.make('div', { className: 'NB-add-autocomplete-address' }, item.value),
                            freshness
                        ])
                    ])
                ])
            ]).data("ui-autocomplete-item", item).prependTo(ul);
        };
        $add.data("ui-autocomplete")._resizeMenu = function () {
            var ul = this.menu.element;
            ul.outerWidth(self.$('.NB-add-url').outerWidth());
        };
    },

    // reader_add_feed.js: a term with whitespace that isn't a URL reads as a description of feeds to find.
    is_describable: function (term) {
        term = (term || '').trim();
        if (term.length < 3) return false;
        if (!/\s/.test(term)) return false;
        if (term.indexOf('://') !== -1 || this.has_url_credentials(term)) return false;
        return true;
    },

    make_describe_item: function (term) {
        if (!this.is_describable(term)) return null;
        term = term.trim();
        return { describe: true, term: term, label: term, value: term };
    },

    open_describe: function (term) {
        this.close(function () {
            NEWSBLUR.reader.open_add_site({ tab: 'describe', initial_query: term });
        });
    },

    has_url_credentials: function (term) {
        // reader_add_feed.js: leave @user@host and /@user searchable, but never look up URL logins.
        return /^\s*(?:[a-z]+:)?\/\/[^/?#]*(?:@|%40)/i.test(term) ||
            /^\s*[^@/?#\s][^/?#\s]*(?:@|%40)/i.test(term) ||
            /[?&#](?:access_token|api[_-]?key|token|password|auth|signature)=/i.test(term);
    },

    without_url_credentials: function (url) {
        return url.replace(/^(\s*(?:(?:https?:)?\/\/)?)[^/?#]*@/i, '$1');
    },

    handle_url_change: function () {
        if (this.feed_auth_url) this.clear_feed_auth();
        var secure = /^\s*https:\/\/[^/?#\s]+/i.test(this.$('.NB-add-url').val());
        var eligible = NEWSBLUR.Globals.is_archive || NEWSBLUR.Globals.is_pro;
        this.$('.NB-feed-auth-toggle').toggleClass('NB-hidden', !secure || !eligible);
        if (this.$('.NB-error').is(':visible')) this.$('.NB-error').slideUp(100);
        this.update_x_pricing_hint();
    },

    clear_feed_auth: function () {
        this.feed_auth_url = null;
        this.$('.NB-feed-auth').addClass('NB-hidden');
        this.$('.NB-feed-auth-username').val('');
        this.$('.NB-feed-auth-header').val('');
        this.$('.NB-feed-auth-secret').val('');
    },

    toggle_feed_auth: function () {
        if (this.feed_auth_url) {
            this.handle_url_change();
            this.$('.NB-add-url').focus();
        } else if (!this.$('.NB-feed-auth-toggle').hasClass('NB-hidden')) {
            this.show_feed_auth();
        }
    },

    show_feed_auth: function () {
        var $url = this.$('.NB-add-url');
        var url = this.without_url_credentials($url.val().trim());
        if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(url)) url = 'https://' + url.replace(/^\/\//, '');
        if (!/^https:\/\/[^/?#\s]+/i.test(url)) return;
        this.feed_auth_url = url;
        $url.val(this.feed_auth_url).autocomplete('close');
        this.$('.NB-feed-auth-toggle').addClass('NB-hidden');
        this.$('.NB-feed-auth').removeClass('NB-hidden');
        this.$('.NB-feed-auth-type').val('basic');
        this.change_feed_auth_type();
        this.$('.NB-feed-auth-username').focus();
    },

    change_feed_auth_type: function () {
        NEWSBLUR.FeedLogin.change_method(this.$('.NB-feed-auth'));
    },

    upgrade_feed_auth: function () {
        this.close(function () {
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'feed-login' });
        });
    },

    handle_focus_add_site: function () {
        var $add = this.$('.NB-add-url');
        $add.autocomplete('search');
    },

    handle_blur_add_site: function () {
        var $add = this.$('.NB-add-url');
        $add.autocomplete('close');
    },

    setup_chosen: function () {
        var $select = this.$('select');
        // reader_add_feed.js: chosen reads its RTL layout (media/css/controls/chosen.css) from chzn-rtl.
        $select.toggleClass('chzn-rtl', NEWSBLUR.utils.is_rtl());
        $select.chosen();
    },

    handle_keystrokes: function () {
        var self = this;

        this.$('.NB-add-url, .NB-feed-auth input').bind('keyup', 'return', function (e) {
            e.preventDefault();
            self.save_add_url();
        });

        this.$('.NB-add-folder-input').bind('keyup', 'return', function (e) {
            e.preventDefault();
            self.save_add_folder();
        });
    },

    close_and_open_import: function () {
        this.close(function () {
            NEWSBLUR.reader.open_intro_modal({
                'page_number': 2,
                'force_import': true
            });
        });
    },

    close_and_open_trending: function () {
        this.close(function () {
            NEWSBLUR.reader.open_add_site({ tab: 'trending' });
        });
    },

    show_popular_flyout: function () {
        var $flyout = this.$('.NB-add-discover-popular-flyout');
        var $inner = this.$('.NB-add-discover-popular-flyout-inner');
        this.render_popular_categories($inner);
        $flyout.removeClass('NB-hidden');
    },

    hide_popular_flyout: function () {
        var $flyout = this.$('.NB-add-discover-popular-flyout');
        $flyout.addClass('NB-hidden');
    },

    render_popular_categories: function ($container) {
        if (this._popular_categories) {
            if ($container.children().length > 0) return;
            _.each(this._popular_categories, function (cat, index) {
                var is_all = cat.id === 'all';
                var class_name = 'NB-add-discover-popular-category';
                if (is_all) class_name += ' NB-category-all';
                $container.append($.make('div', {
                    className: class_name,
                    'data-category': cat.id
                }, [
                    $.make('span', { className: 'NB-add-discover-popular-category-name' }, cat.name),
                    $.make('span', { className: 'NB-add-discover-popular-category-count' }, cat.count ? interpolate(ngettext("%(count)s site", "%(count)s sites", cat.count), {count: Inflector.commas(cat.count)}, true) : '')
                ]));
                if (is_all) {
                    $container.append($.make('div', { className: 'NB-add-discover-popular-separator' }));
                }
            });
            return;
        }

        $container.html($.make('div', { className: 'NB-add-discover-popular-loading' }, gettext('Loading...')));

        var self = this;
        $.ajax({
            url: '/discover/popular_feeds',
            data: { type: 'all', limit: 1 },
            success: function (data) {
                var categories = [];
                if (data && data.grouped_categories) {
                    categories = _.map(data.grouped_categories, function (cat) {
                        return { id: cat.name, name: cat.name, count: cat.feed_count || 0 };
                    });
                }
                categories.unshift({ id: 'all', name: gettext('All Categories'), count: 0 });
                self._popular_categories = categories;
                $container.empty();
                self.render_popular_categories($container);
            },
            error: function () {
                self._popular_categories = [
                    { id: 'all', name: gettext('All Categories'), count: 0 },
                    { id: 'science', name: gettext('Science'), count: 0 },
                    { id: 'technology', name: gettext('Technology'), count: 0 },
                    { id: 'gaming', name: gettext('Gaming'), count: 0 },
                    { id: 'education', name: gettext('Education'), count: 0 }
                ];
                $container.empty();
                self.render_popular_categories($container);
            }
        });
    },

    close_and_open_popular_category: function (e) {
        e.stopPropagation();
        var category = $(e.currentTarget).data('category');
        this.close(function () {
            NEWSBLUR.reader.open_add_site({ tab: 'popular', category: category });
        });
    },

    close_and_open_discover_tab: function (e) {
        var tab = $(e.currentTarget).data('tab');
        this.close(function () {
            NEWSBLUR.reader.open_add_site({ tab: tab });
        });
    },

    make_freshness_indicator: function (last_story_date) {
        if (!last_story_date) {
            return $.make('div', { className: 'NB-autocomplete-freshness NB-freshness-none' }, [
                $.make('span', { className: 'NB-freshness-dot' }),
                $.make('span', { className: 'NB-freshness-label' }, gettext('No stories'))
            ]);
        }

        var last_date = new Date(last_story_date);
        if (isNaN(last_date.getTime())) return null;

        var now = new Date();
        var days_ago = Math.floor((now - last_date) / (1000 * 60 * 60 * 24));
        var freshness_class = 'NB-autocomplete-freshness';
        var label;

        if (days_ago < 365) {
            freshness_class += ' NB-freshness-active';
            // reader_add_feed.js: Abbreviated ages keep plural forms for languages that inflect them.
            if (days_ago < 1) {
                label = gettext('Updated today');
            } else if (days_ago < 7) {
                label = interpolate(ngettext("%(count)sd ago", "%(count)sd ago", days_ago), {count: days_ago}, true);
            } else if (days_ago < 30) {
                var weeks_ago = Math.floor(days_ago / 7);
                label = interpolate(ngettext("%(count)sw ago", "%(count)sw ago", weeks_ago), {count: weeks_ago}, true);
            } else {
                var months_ago = Math.floor(days_ago / 30);
                label = interpolate(ngettext("%(count)smo ago", "%(count)smo ago", months_ago), {count: months_ago}, true);
            }
        } else {
            freshness_class += ' NB-freshness-stale';
            label = interpolate(gettext("Stale %(date)s"), {date: last_date.toLocaleDateString(document.documentElement.lang || undefined, { month: 'short', year: 'numeric' })}, true);
        }

        return $.make('div', { className: freshness_class }, [
            $.make('span', { className: 'NB-freshness-dot' }),
            $.make('span', { className: 'NB-freshness-label' }, label)
        ]);
    },

    // ===========
    // = Actions =
    // ===========

    save_add_url: function () {
        var $submit = this.$('.NB-add-url-submit');
        var $error = this.$('.NB-error');
        var $loading = this.$('.NB-add-site .NB-loading');

        var url = this.$('.NB-add-url').val();
        var folder = this.$('.NB-folders').val();
        // reader_add_feed.js: common/team_feed_list.js comes before this file in the reader's bundle
        // (newsblur_web/assets.yml). A page that loads this popover without it has no team folders to pick, so the
        // site goes into the person's own folder, as it does for an account on no team.
        var team_folder = null;
        if (NEWSBLUR.team_feed_list) {
            team_folder = this.picked_team_folder(folder);
            if (!team_folder && NEWSBLUR.team_feed_list.is_option_value(folder)) return this.team_folder_gone();
        }

        if ($submit.hasClass('NB-disabled')) return;
        if (this.is_describable(url)) {
            this.open_describe(url);
            return;
        }

        // Check feed limit before adding
        var add_limit = NEWSBLUR.Globals.add_feed_limit;
        var active_feeds = NEWSBLUR.assets.feeds.active().length;
        if (add_limit && active_feeds >= add_limit) {
            this.error({
                message: interpolate(gettext("You've reached your limit of %(value_1)s sites. Mute some sites or upgrade your account to add more."), {value_1: Inflector.commas(add_limit)}, true)
            });
            return;
        }

        $error.slideUp(300);
        $loading.addClass('NB-active');
        $submit.addClass('NB-disabled').text(gettext('Adding site...'));

        NEWSBLUR.reader.flags['reloading_feeds'] = true;
        if (team_folder) {
            // reader_add_feed.js: a team folder picked, the site goes into it for everyone (apps/team/views.py
            // add_site).
            this.model.team_folder_action('add_site', _.extend({ url: url },
                NEWSBLUR.reader.team_folder_param(team_folder, 'folder_id')), _.bind(function (data) {
                    this.post_save_add_url(url, this.feed_auth_url, { code: 1, feed: { id: data.feed_id } });
                }, this), _.bind(this.team_error, this));
            return;
        }
        var options = url === this.feed_auth_url ? NEWSBLUR.FeedLogin.values(this.$('.NB-feed-auth')) : {};
        this.model.save_add_url(url, folder, _.bind(this.post_save_add_url, this, url, this.feed_auth_url), options);
    },

    // reader_add_feed.js: the folder picked first, the team folder whose menu opened this (reader.js
    // make_team_menu_item), or else the folder of the person's own named by title.
    opened_folder_value: function () {
        var team_folder = this.options.team_folder;
        return team_folder ? NEWSBLUR.team_feed_list.option_value(team_folder) : this.options.folder_title;
    },

    // reader_add_feed.js: the team folder a picked option names, added to through the team endpoints, or null for
    // one of the person's own folders, even one with a team folder's name.
    picked_team_folder: function (folder_value) {
        return NEWSBLUR.team_feed_list.entry_for_option_value(this.model.team_folders, folder_value);
    },

    // reader_add_feed.js: a team folder picked here that the team no longer has (deleted while the popover was
    // open, the feed list having read the team's folders again since) is a destination that changed. Nothing is
    // sent: the picker is drawn again from the folders as they are now, and the person is asked to pick again.
    team_folder_gone: function () {
        var $error = this.$('.NB-error');
        this.$('.NB-folders').replaceWith(NEWSBLUR.utils.make_folders(this.opened_folder_value(), null, null, null, null, { team_values: true }));
        this.update_folder_placeholder();
        $('.NB-error-message', $error).text(gettext('That team folder is no longer there. Pick a folder again.'));
        $error.slideDown(300);
    },

    team_error: function (data) {
        this.$('.NB-loading').removeClass('NB-active');
        this.$('.NB-add-url-submit, .NB-add-folder-submit').removeClass('NB-disabled');
        this.$('.NB-add-folder-submit').text(gettext('Create'));
        this.error(data || {});
    },

    post_save_add_url: function (url, auth_url, data) {
        NEWSBLUR.log(['Data', data]);
        var $submit = this.$('.NB-add-url-submit');
        var $loading = this.$('.NB-add-site .NB-loading');
        $loading.removeClass('NB-active');
        NEWSBLUR.reader.flags['reloading_feeds'] = false;

        if (data.code > 0) {
            NEWSBLUR.assets.load_feeds(function () {
                if (data.feed) {
                    NEWSBLUR.reader.open_feed(data.feed.id);
                }
                // Show growth prompt after feed is added (if eligible)
                if (NEWSBLUR.growth_prompts) {
                    NEWSBLUR.growth_prompts.on_feed_added();
                }
            });
            NEWSBLUR.reader.load_recommended_feed();
            NEWSBLUR.reader.handle_mouse_indicator_hover();
            $submit.text(gettext('Added!'));
            this.close();
            this.model.preference('has_setup_feeds', true);
            NEWSBLUR.reader.check_hide_getting_started();
        } else {
            $submit.removeClass('NB-disabled');
            if (url === this.$('.NB-add-url').val() && auth_url === this.feed_auth_url) {
                this.handle_add_failure(url, data);
            } else {
                $submit.text(gettext('Add site'));
            }
        }
    },

    is_x_profile_input: function (raw) {
        var value = $.trim(raw || '');
        if (!value || value.indexOf(' ') !== -1) return false;
        var match = value.match(/^(?:https?:\/\/)?(?:(?:www|mobile)\.)?(?:x|twitter)\.com\/([A-Za-z0-9_]{1,15})\/?(?:\?.*)?$/i);
        if (!match) return false;
        var reserved = ['home', 'explore', 'search', 'notifications', 'messages', 'settings', 'i', 'intent', 'login', 'signup', 'tos', 'privacy'];
        return _.indexOf(reserved, match[1].toLowerCase()) === -1;
    },

    update_x_pricing_hint: function () {
        var $hint = this.$('.NB-add-x-hint');
        if (!$hint.length || !NEWSBLUR.AICredits) return;
        var state = NEWSBLUR.AICredits.state();
        var url = this.$('.NB-add-url').val();
        if (!this.is_x_profile_input(url) || !NEWSBLUR.AICredits.is_counted(state)) {
            $hint.addClass('NB-hidden').empty();
            return;
        }
        var x = NEWSBLUR.AICredits.x_feeds_info(state);
        // reader_add_feed.js: a teammate's credits are the team's (apps/profile/models.py credits_payloads
        // is_managed_by_team_owner), while can_manage_usage_billing controls whether they can turn billing on.
        var is_teammate = !!state.is_managed_by_team_owner;
        var can_manage_billing = NEWSBLUR.AICredits.can_manage_usage_billing(state);
        // reader_add_feed.js: What X posts cost, from the usage_credits prices the server sends.
        var text = NEWSBLUR.AICredits.x_prices_text(NEWSBLUR.AICredits.prices(state), is_teammate);
        if (!x.enabled || !text) {
            $hint.addClass('NB-hidden').empty();
            return;
        }
        $hint.empty().append(document.createTextNode(text));
        if (!state.is_usage_billing && !can_manage_billing) {
            $hint.append(document.createTextNode(' ' + gettext("Your team's usage billing is off, and only your team's owner can turn it on.")));
        } else if (!state.is_usage_billing) {
            $hint.append($.make('a', { href: '#', className: 'NB-add-open-usage-credits' }, gettext('Turn on usage billing')));
        }
        $hint.removeClass('NB-hidden');
    },

    open_usage_credits: function (e) {
        if (e) e.preventDefault();
        this.close(function () {
            NEWSBLUR.reader.open_account_modal({ tab: 'aicredits' });
        });
    },

    handle_add_failure: function (input, data) {
        if (data.requires_feed_auth || input === this.feed_auth_url || this.has_url_credentials(input)) {
            this.$('.NB-add-url').val(this.without_url_credentials(input));
            this.$('.NB-feed-auth-secret').val('');
            if (data.requires_feed_auth && !data.feed_auth_allowed) {
                this.clear_feed_auth();
                this.$('.NB-feed-auth-toggle').addClass('NB-hidden');
            } else if (data.feed_auth_allowed && !this.feed_auth_url) {
                this.show_feed_auth();
            }
            this.error(data);
            return;
        }

        // X usage-billing and limit errors stay inline with a link to Account > Usage credits
        // instead of redirecting to the Web Feed tab.
        if (data && (data.requires_usage_billing || data.x_billing_reason)) {
            this.error(data);
            return;
        }

        // Feed limit errors should always show inline
        var add_limit = NEWSBLUR.Globals.add_feed_limit;
        var active_feeds = NEWSBLUR.assets.feeds.active().length;
        if (add_limit && active_feeds >= add_limit) {
            this.error(data);
            return;
        }

        input = (input || '').trim();
        if (input && input.indexOf('.') !== -1 && input.indexOf(' ') === -1) {
            // Looks like a URL - redirect to Web Feed tab
            this.close(function () {
                NEWSBLUR.reader.open_add_site({ tab: 'web-feed', initial_url: input });
            });
        } else if (input) {
            // Looks like a search term - redirect to Search tab
            this.close(function () {
                NEWSBLUR.reader.open_add_site({ tab: 'search', initial_query: input });
            });
        } else {
            this.error(data);
        }
    },

    error: function (data) {
        data = data || {};
        var $submit = this.$('.NB-add-url-submit');
        var $error = this.$('.NB-error');
        var $message = $(".NB-error-message", $error);

        $message.empty().append(document.createTextNode(
            data.message || gettext("Oh no, there was a problem grabbing that URL and there's no good explanation for what happened.")
        ));
        if ((data.requires_usage_billing || data.x_billing_reason) && NEWSBLUR.AICredits) {
            $message.append(NEWSBLUR.AICredits.make_x_billing_action(data));
        }
        if (data.feed_auth_upgrade) {
            $message.append($.make('button', { type: 'button', className: 'NB-feed-auth-upgrade' }, gettext('Upgrade to Premium Archive')));
        }
        $error.slideDown(300);
        $submit.text(gettext('Add site'));
        NEWSBLUR.reader.flags['reloading_feeds'] = false;
    },

    update_folder_placeholder: function () {
        var parent_folder = this.$('.NB-folders option:selected').text().trim() || gettext('Top Level');
        this.$('.NB-add-folder-input').attr('placeholder', interpolate(gettext("New folder under %(folder)s..."), {folder: parent_folder}, true));
    },

    open_add_folder: function () {
        var $folder = this.$(".NB-add-folder");
        var $icon = this.$(".NB-add-folder-icon");

        if (this._open_folder) {
            $folder.slideUp(300);
            $icon.removeClass('NB-active');
            this._open_folder = false;
        } else {
            this._open_folder = true;
            $icon.addClass('NB-active');
            this.update_folder_placeholder();
            $folder.slideDown(300);
        }
    },

    save_add_folder: function () {
        var $submit = this.$('.NB-add-folder-submit');
        var $error = this.$('.NB-error');
        var $loading = this.$('.NB-add-folder .NB-loading');

        var folder = $('.NB-add-folder-input').val();
        var parent_folder = this.$('.NB-folders').val();
        var team_parent = this.picked_team_folder(parent_folder);
        if (!team_parent && NEWSBLUR.team_feed_list.is_option_value(parent_folder)) return this.team_folder_gone();

        $error.slideUp(300);
        $loading.addClass('NB-active');
        $submit.addClass('NB-disabled').text(gettext('Adding site...'));

        if (team_parent) {
            // reader_add_feed.js: a new folder inside a team folder is the team's (apps/team/views.py create_folder).
            this.model.team_folder_action('create', _.extend({ title: folder },
                NEWSBLUR.reader.team_folder_param(team_parent, 'parent_id')), _.bind(function (data) {
                    this.made_team_folder_id = data.folder_id;
                    this.post_save_add_folder(null, { code: 1 });
                }, this), _.bind(this.team_error, this));
            return;
        }
        this.model.save_add_folder(folder, parent_folder, $.rescope(this.post_save_add_folder, this));
    },

    post_save_add_folder: function (e, data) {
        var $submit = this.$('.NB-add-folder-submit');
        var $error = this.$('.NB-error');
        var $loading = this.$('.NB-add-folder .NB-loading');
        var $folder = $('.NB-add-folder-input');
        $loading.removeClass('NB-active');
        $submit.removeClass('NB-disabled');

        if (data.code > 0) {
            $submit.text(gettext('Added!'));
            // reader_add_feed.js: the folder just made is picked, a new team folder by its id.
            var made = this.made_team_folder_id ? NEWSBLUR.team_feed_list.option_value({ id: this.made_team_folder_id }) : $folder.val();
            this.made_team_folder_id = null;
            NEWSBLUR.assets.load_feeds(_.bind(function () {
                var $folders = NEWSBLUR.utils.make_folders(made, null, null, null, null, { team_values: true });
                this.$(".NB-folders").replaceWith($folders);
                this.open_add_folder();
                $submit.text(gettext('Add Folder'));
                $folder.val('');
                this.$('.NB-add-url').focus();
            }, this));
        } else {
            $(".NB-error-message", $error).text(data.message);
            $error.slideDown(300);
            $submit.text(gettext('Add Folder'));
        }
    }

});
