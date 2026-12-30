// relevance_why_popover.js: "Why it's here", the popover that says why a story sits in its group of the relevance
// order, opened from "Why it's here" in the story's menu, on its row or in the open story (reader.js
// open_relevance_why). It asks GET /relevance/why once as it opens (common/assetmodel.js fetch_relevance_why) and
// draws the answer with the rules of common/relevance_why.js: the group with its Signal bars, whose taste ranked the
// story, one sentence for each reason, and a link to "What relevance has learned" on that profile. A refusal says
// why; no answer offers Try again.
//
// It is the reader's popover (reader/reader_popover.js), so Esc and a click outside close it and on a phone it is
// the bottom sheet every popover becomes (css/reader/mobile.css). On a desktop it sits beside the row it was opened
// from, over the story pane, with its arrow on the row, or under or over the row or the open story's header, and
// finds its place again whenever what it holds changes height. It is never taller than the window has room for:
// its header and its link stay in view and what is between them scrolls. The keyboard stays in it while it is open
// (Tab goes round its controls) and goes back to where it was when it closes by Esc or Close.
NEWSBLUR.RelevanceWhyPopover = NEWSBLUR.ReaderPopover.extend({

    className: 'NB-relevance-why',

    options: {
        width: 336,
        placement: 'right',
        popover_class: 'NB-relevance-why-popover'
    },

    events: {
        'click .NB-relevance-why-close': 'close_popover',
        'click .NB-relevance-why-learned': 'open_learned',
        'click .NB-relevance-why-edit-training': 'edit_training',
        'click .NB-relevance-why-interests': 'open_interests',
        'click .NB-relevance-why-retry': 'retry'
    },

    // relevance_why_popover.js: options.story is the story asked about, options.$item what its menu was opened
    // from: its row, or the open story.
    initialize: function (options) {
        this.options = _.extend({}, this.options, options, {
            anchor: _.bind(this.anchor_element, this)
        });
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        this.rules = NEWSBLUR.relevance_why;
        this.story = this.options.story;
        this.story_hash = this.story.get('story_hash');
        this.answer = null;
        this.failure = null;
        // relevance_why_popover.js: the control that had the keyboard as the note opened, which gets it back when the
        // note closes by Esc or its Close button.
        var active = document.activeElement;
        this.opener = active && active !== document.body ? active : null;
        this.ask();
        // relevance_why_popover.js: drawn once the click that chose the menu item is over, so the popover's own
        // click outside (reader/reader_popover.js autohide) doesn't hear it.
        _.defer(_.bind(this.render, this));
    },

    // relevance_why_popover.js: the one request of an opening, or of Try again. An answer that comes after the
    // popover closed is left alone.
    ask: function () {
        this.asking = true;
        this.failure = null;
        NEWSBLUR.assets.fetch_relevance_why(this.rules.request(this.story_hash), _.bind(function (answer) {
            this.asking = false;
            this.answer = answer;
            this.draw();
        }, this), _.bind(function (response) {
            this.asking = false;
            this.failure = this.rules.refusal(response);
            this.draw();
        }, this));
    },

    // relevance_why_popover.js: the click stops here, since drawing the note again takes Try again off the page before
    // the click reaches the document, where the reader popover's click outside (vendor/jquery.newsblur.js autohide)
    // would find it outside the note and close it.
    retry: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        if (this.asking) return;
        this.ask();
        this.draw();
    },

    render: function () {
        // relevance_why_popover.js: only the latest opening draws, when two were chosen before either drew.
        if (this.closed_early || NEWSBLUR.ReaderPopover._popover !== this) {
            $(document).unbind('keydown', this.handle_esc);
            return this;
        }
        NEWSBLUR.ReaderPopover.prototype.render.call(this);
        this.$popover.attr({ role: 'dialog', 'aria-label': gettext("Why it's here") });
        this.$overlay.addClass('NB-relevance-why-overlay');
        // relevance_why_popover.js: the header with its Close button is made once and stays, so the keyboard's place
        // on it lasts through the answer and Try again; what is under it is drawn again (draw).
        this.$header = this.make_header();
        this.$body = $.make('div', { className: 'NB-relevance-why-body' });
        this.$footer = $.make('div', { className: 'NB-relevance-why-footer' });
        this.$el.empty().append(this.$header, this.$body, this.$footer);
        // relevance_why_popover.js: Enter and Space press the note's own controls, not the reader's shortcuts, and
        // Tab goes round the note's controls while it is open, as in the settings dialogs (common/settings_dialog.js,
        // whose helpers read only the element they keep the keys in).
        var keys = { $modal: this.$popover };
        NEWSBLUR.SettingsDialog.keep_keys_in_dialog.call(keys);
        NEWSBLUR.SettingsDialog.keep_tab_in_dialog.call(keys);
        this.rendered = true;
        this.draw();
        this.$('.NB-relevance-why-close').focus();
        return this;
    },

    // relevance_why_popover.js: the note bounds its own height wherever it is placed (place), so the reader popover's
    // check of the window's height, made while only the loading line is drawn, is left out.
    check_height: function () {},

    // relevance_why_popover.js: what is under the header, drawn again when the answer comes, and placed again since
    // its height changed. When the keyboard was on a control drawn again here, it goes to the same control drawn anew,
    // or to Close when there is none like it (Try again while it asks again).
    draw: function () {
        if (!this.rendered || !this._open) return;
        var language = document.documentElement.lang || 'en';
        var explained = this.answer && this.rules.explained(this.answer, NEWSBLUR.Globals.user_id,
            _.bind(this.site_title, this), language);
        var active = document.activeElement;
        var redrawn = !!active && ($.contains(this.$body[0], active) || $.contains(this.$footer[0], active));
        var focus_key = redrawn ? $(active).attr('data-focus') : null;
        this.draw_header(explained);
        this.$body.empty().append(_.compact([
            $.make('div', { className: 'NB-relevance-why-title', dir: 'auto' }).text(
                NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(this.story.get('story_title') || '') : this.story.get('story_title') || ''),
            explained && this.make_taste(explained.taste),
            explained ? this.make_reasons(explained.lines) : this.make_waiting()
        ]));
        this.$footer.empty().append(_.compact([
            explained && $.make('button', { type: 'button', className: 'NB-relevance-why-learned', 'data-scope': explained.learned.scope,
                'data-focus': 'learned' }).text(explained.learned.text)
        ]));
        if (redrawn) {
            var $same = focus_key ? this.$('[data-focus="' + focus_key + '"]').first() : $();
            ($same.length ? $same : this.$('.NB-relevance-why-close')).focus();
        }
        this.place();
    },

    make_header: function () {
        return $.make('div', { className: 'NB-relevance-why-header' }, [
            $.make('button', { type: 'button', className: 'NB-relevance-why-close', 'aria-label': gettext('Close') }, [
                $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-x', 'aria-hidden': 'true' })
            ])
        ]);
    },

    // relevance_why_popover.js: the group's name with its Signal bars once the answer says them, ahead of Close.
    draw_header: function (explained) {
        this.$header.children(':not(.NB-relevance-why-close)').remove();
        this.$header.prepend(_.compact([
            explained && $.make('span', { className: 'NB-relevance-glyph-signal', 'aria-hidden': 'true' },
                _.map(_.range(4), function (i) { return $.make('i', { className: i < explained.tier.level ? 'NB-on' : '' }); })),
            $.make('span', { className: 'NB-relevance-why-tier' }, explained ? explained.tier.label : gettext("Why it's here"))
        ]));
    },

    // relevance_why_popover.js: whose taste ranked the story: the team's, with the team's corner icon and name, or
    // the person's own.
    make_taste: function (taste) {
        return $.make('div', { className: 'NB-relevance-why-taste' + (taste.team ? ' NB-relevance-why-taste-team' : '') }, _.compact([
            taste.team ? $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }) :
                $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-sort', 'aria-hidden': 'true' }),
            $.make('span', taste.text),
            taste.team_name && $.make('span', { className: 'NB-relevance-why-team-name', dir: 'auto' }).text(taste.team_name)
        ]));
    },

    make_waiting: function () {
        if (this.failure) {
            return $.make('div', { className: 'NB-relevance-why-state', role: 'alert' }, _.compact([
                $.make('div', { className: 'NB-relevance-error', dir: 'auto' }).text(this.failure.text),
                this.failure.retry && $.make('button', { type: 'button', className: 'NB-relevance-button NB-relevance-button-quiet NB-relevance-why-retry',
                    'data-focus': 'retry' }, gettext('Try again'))
            ]));
        }
        return $.make('div', { className: 'NB-relevance-why-state NB-relevance-why-loading', role: 'status', 'aria-label': gettext('Loading...') }, [
            $.make('div', { className: 'NB-modal-loading NB-active' })
        ]);
    },

    make_reasons: function (lines) {
        return $.make('ul', { className: 'NB-relevance-why-reasons' }, _.map(lines, function (line) {
            return $.make('li', { className: 'NB-relevance-why-reason NB-relevance-why-' + line.kind + (line.tone ? ' NB-relevance-why-' + line.tone : '') }, [
                $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-' + line.icon + ' NB-relevance-why-icon', 'aria-hidden': 'true' }),
                $.make('div', { className: 'NB-relevance-why-reason-body' }, _.compact([
                    $.make('div', { className: 'NB-relevance-why-sentence', dir: 'auto' }, this.make_sentence(line.message, line.values)),
                    line.facts && $.make('div', { className: 'NB-relevance-why-facts', dir: 'auto' }).text(line.facts),
                    line.examples && line.examples.length && this.make_examples(line.examples),
                    line.note && $.make('div', { className: 'NB-relevance-why-note', dir: 'auto' }).text(line.note),
                    line.edit_training && $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-why-edit-training',
                        'data-focus': 'edit-training' }, gettext('Edit training')),
                    line.interests_link && $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-why-interests',
                        'data-scope': line.interests_link.scope, 'data-focus': 'interests' }, line.interests_link.text)
                ]))
            ]);
        }, this));
    },

    // relevance_why_popover.js: a sentence drawn from its message and values (common/relevance_why.js): a name or
    // site bold, a trained word as the trainer's pill, and a value that is a message of its own drawn the same way.
    make_sentence: function (message, values) {
        var nodes = {};
        _.each(values || {}, function (value, name) {
            if (value.message) {
                nodes[name] = $.make('span', this.make_sentence(value.message, value.values))[0];
            } else if (value.trained) {
                nodes[name] = $.make('span', { className: 'NB-relevance-trained NB-relevance-trained-' + value.trained }, [
                    $.make('span', { className: 'NB-relevance-trained-thumb', 'aria-hidden': 'true' }),
                    $.make('span', { className: 'NB-relevance-trained-text', dir: 'auto' }).text(value.text)
                ])[0];
            } else if (value.strong) {
                nodes[name] = $.make('b', { dir: 'auto' }).text(value.text)[0];
            } else {
                nodes[name] = String(value.text);
            }
        }, this);
        return NEWSBLUR.utils.interpolate_nodes(message, nodes);
    },

    // relevance_why_popover.js: the stories a similar reason names, each a link to the story in a new tab, with its
    // site, what it was when its examples are of different kinds, and whether it is no longer in the person's feeds.
    make_examples: function (examples) {
        return $.make('ul', { className: 'NB-relevance-why-titles' }, _.map(examples, function (example) {
            var title = example.title || gettext('Untitled story');
            return $.make('li', _.compact([
                example.link ? $.make('a', { className: 'NB-relevance-why-story', href: example.link, target: '_blank', rel: 'noopener noreferrer', dir: 'auto' }).text(title) :
                    $.make('span', { className: 'NB-relevance-why-story', dir: 'auto' }).text(title),
                $.make('span', { className: 'NB-relevance-why-example-meta' }, _.compact([
                    $.favicon_el(example.feed_id, { image_class: 'feed_favicon' }),
                    example.site_title && $.make('span', { className: 'NB-relevance-why-site', dir: 'auto' }).text(example.site_title),
                    example.tag && $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet' }).text(example.tag),
                    example.expired && $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet NB-relevance-tag-gone' }, gettext('No longer in your feeds'))
                ]))
            ]));
        }));
    },

    site_title: function (feed_id) {
        var feed = NEWSBLUR.assets.get_feed(feed_id);
        return feed ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title') || '') : '';
    },

    // ===========
    // = Placing =
    // ===========

    // relevance_why_popover.js: what the popover points at: the row, or the open story's header, its title and
    // date line.
    anchor_element: function () {
        var $item = this.options.$item;
        if (!$item || !$item.length) return $('body');
        var $header = $item.find('.NB-feed-story-header-info').first();
        if ($header.length) return $header;
        var $row = $item.is('.NB-story-title') ? $item : $item.find('.NB-story-title').first();
        return $row.length ? $row : $item;
    },

    // relevance_why_popover.js: beside the row, toward the reading side (the right, or the left right to left), its
    // arrow on the row's first lines, when there is room; else under or over the row or the open story's header, on
    // the side common/relevance_why.js note_fit chooses, its arrow near the row's start. Wherever it goes it is held to
    // the room the window has there, and what is under its header scrolls (bound). A phone's sheet places and scrolls
    // itself (css/reader/mobile.css).
    place: function () {
        if (!this.$popover) return;
        var anchor = this.anchor()[0];
        if (!anchor || !$.contains(document.documentElement, anchor)) return;
        if ($('body').hasClass('NB-mobile')) {
            this.bound(null);
            return;
        }
        var rect = anchor.getBoundingClientRect();
        var view_width = document.documentElement.clientWidth;
        var view_height = window.innerHeight;
        var rtl = NEWSBLUR.utils.is_rtl();
        var gap = 12;
        var margin = 8;
        var clamp = function (value, low, high) { return Math.max(low, Math.min(value, high)); };
        // relevance_why_popover.js: the note's height as it would be with nothing held back, and the part of it that
        // isn't what scrolls (its header, link and edges).
        this.$body.css('max-height', '');
        var natural = this.$popover.outerHeight();
        var chrome = natural - this.$body.outerHeight();
        var width = this.$popover.outerWidth();
        var beside = rtl ? rect.left - gap - width : rect.right + gap;
        var fits_beside = rtl ? beside >= margin : beside + width <= view_width - margin;
        var is_row = $(anchor).is('.NB-story-title');
        var placement, left, top, height;
        var $arrow = this.$popover.children('.arrow');
        $arrow.css({ top: '', left: '', right: '' });
        // relevance_why_popover.js: how far each side's class moves the note down from where it is put, the room its
        // arrow takes (css/reader/reader.css .popover.bottom-left), so the room on that side counts it.
        var placements = 'right left top bottom bottom-left bottom-right top-left top-right';
        var shift = _.bind(function (side_class) {
            this.$popover.removeClass(placements).addClass(side_class);
            return parseFloat(this.$popover.css('margin-top')) || 0;
        }, this);
        var below_shift = shift('bottom-left');
        var above_shift = shift('top-left');
        if (is_row && fits_beside) {
            placement = 'right';
            left = beside;
            height = this.bound(view_height - 2 * margin - chrome);
            var point = rect.top + Math.min(rect.height, 56) / 2;
            top = clamp(point - 28, margin, Math.max(margin, view_height - height - margin));
            $arrow.css({ top: clamp(point - top, 18, height - 18) });
        } else {
            var fit = this.rules.note_fit(rect.top - gap - margin + above_shift,
                view_height - margin - rect.bottom - gap - below_shift, natural);
            height = this.bound(fit.max_height - chrome);
            placement = fit.side == 'below' ? 'bottom-left' : 'top-left';
            top = fit.side == 'below' ? rect.bottom + gap : rect.top - gap - height;
            // relevance_why_popover.js: from the row's start, a little in, or from the start of the open story's
            // title, with the arrow on the first words.
            var start = rtl ? rect.right : rect.left;
            var inset = is_row ? 40 : 0;
            var reach = is_row ? 60 : 24;
            left = clamp(rtl ? start - inset - width : start + inset, margin, view_width - width - margin);
            var arrow_left = clamp((rtl ? start - reach : start + reach) - left, 18, width - 18);
            // relevance_why_popover.js: placed by its physical side, which the mirrored stylesheet of a right to left
            // page (utils/rtl_css.py) would otherwise flip.
            $arrow.css(rtl ? { right: width - arrow_left, left: 'auto' } : { left: arrow_left, right: 'auto' });
        }
        this.$popover.removeClass(placements).addClass(placement);
        this.$popover.css({ top: top + window.pageYOffset, left: left + window.pageXOffset, right: 'auto', bottom: 'auto' });
    },

    // relevance_why_popover.js: holds what is under the header to max_height pixels, never less than a few lines, or
    // lets it be as tall as it is (null). When it is held back it scrolls, and Tab can reach it to scroll it by key.
    // Returns the note's height after.
    bound: function (max_height) {
        if (max_height === null) {
            this.$body.css('max-height', '').removeAttr('tabindex');
        } else {
            this.$body.css('max-height', Math.max(96, Math.floor(max_height)));
            var body = this.$body[0];
            if (body.scrollHeight > body.clientHeight + 1) this.$body.attr('tabindex', '0');
            else this.$body.removeAttr('tabindex');
        }
        return this.$popover.outerHeight();
    },

    // ===========
    // = Actions =
    // ===========

    close_popover: function (e) {
        e && e.preventDefault();
        this.close();
        this.return_focus();
    },

    handle_esc: function (e) {
        var open = this._open;
        var result = NEWSBLUR.ReaderPopover.prototype.handle_esc.call(this, e);
        if (open) this.return_focus();
        return result;
    },

    // relevance_why_popover.js: the keyboard goes back to the control the note was opened from, when it is still on
    // the page. A click outside, or a link to another dialog, leaves it where that put it.
    return_focus: function () {
        var opener = this.opener;
        if (opener && opener.focus && $.contains(document.documentElement, opener) && $(opener).is(':visible')) opener.focus();
    },

    // relevance_why_popover.js: "What relevance has learned" on the profile that ranked the story
    // (reader/reader_relevance.js).
    open_learned: function (e) {
        e.preventDefault();
        var scope = $(e.currentTarget).attr('data-scope');
        this.close(function () {
            NEWSBLUR.reader.open_relevance_modal({ scope: scope });
        });
    },

    // relevance_why_popover.js: the Interests tab of "What relevance has learned" on the profile that ranked the
    // story, from the first interest the story matches.
    open_interests: function (e) {
        e.preventDefault();
        var scope = $(e.currentTarget).attr('data-scope');
        this.close(function () {
            NEWSBLUR.reader.open_relevance_modal({ tab: 'interests', scope: scope });
        });
    },

    // relevance_why_popover.js: the trainer on this story, where a press overruled its training.
    edit_training: function (e) {
        e.preventDefault();
        var story = this.story;
        this.close(function () {
            NEWSBLUR.reader.open_story_trainer(story.id, story.get('story_feed_id'));
        });
    },

    close: function (e, hide_callback) {
        if (!this.rendered) {
            // relevance_why_popover.js: closed before it was drawn, by another popover opening.
            this.closed_early = true;
            $(document).unbind('keydown', this.handle_esc);
            return false;
        }
        return NEWSBLUR.ReaderPopover.prototype.close.call(this, e, hide_callback);
    }

});
