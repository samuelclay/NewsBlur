// relevance_why_popover.js: "Why it's here", the popover that says why a story sits in its group of the relevance
// order, opened from "Why it's here" in the story's menu, on its row or in the open story (reader.js
// open_relevance_why). It asks GET /relevance/why once as it opens (common/assetmodel.js fetch_relevance_why) and
// draws the answer with the rules of common/relevance_why.js: the group with its Signal bars, whose taste ranked the
// story, one sentence for each reason, and a link to "What relevance has learned" on that profile. A refusal says
// why; no answer offers Try again.
//
// It is the reader's popover (reader/reader_popover.js), so Esc and a click outside close it and on a phone it is
// the bottom sheet every popover becomes (css/reader/mobile.css). On a desktop it sits beside the row it was opened
// from, over the story pane, with its arrow on the row, or under the open story's header, and finds its place again
// whenever what it holds changes height.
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

    retry: function (e) {
        e && e.preventDefault();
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
        this.rendered = true;
        this.draw();
        this.$('.NB-relevance-why-close').focus();
        return this;
    },

    // relevance_why_popover.js: the popover's content, drawn again when the answer comes, and placed again since its
    // height changed.
    draw: function () {
        if (!this.rendered || !this._open) return;
        var language = document.documentElement.lang || 'en';
        var explained = this.answer && this.rules.explained(this.answer, NEWSBLUR.Globals.user_id,
            _.bind(this.site_title, this), language);
        this.$el.empty().append(_.compact([
            this.make_header(explained),
            $.make('div', { className: 'NB-relevance-why-title', dir: 'auto' }).text(
                NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(this.story.get('story_title') || '') : this.story.get('story_title') || ''),
            explained && this.make_taste(explained.taste),
            explained ? this.make_reasons(explained.lines) : this.make_waiting(),
            explained && $.make('button', { type: 'button', className: 'NB-relevance-why-learned', 'data-scope': explained.learned.scope }).text(explained.learned.text)
        ]));
        this.place();
    },

    make_header: function (explained) {
        return $.make('div', { className: 'NB-relevance-why-header' }, _.compact([
            explained && $.make('span', { className: 'NB-relevance-glyph-signal', 'aria-hidden': 'true' },
                _.map(_.range(4), function (i) { return $.make('i', { className: i < explained.tier.level ? 'NB-on' : '' }); })),
            $.make('span', { className: 'NB-relevance-why-tier' }, explained ? explained.tier.label : gettext("Why it's here")),
            $.make('button', { type: 'button', className: 'NB-relevance-why-close', 'aria-label': gettext('Close') }, [
                $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-x', 'aria-hidden': 'true' })
            ])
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
                this.failure.retry && $.make('button', { type: 'button', className: 'NB-relevance-button NB-relevance-button-quiet NB-relevance-why-retry' },
                    gettext('Try again'))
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
                    line.edit_training && $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-why-edit-training' },
                        gettext('Edit training'))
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
    // arrow on the row's first lines, when there is room; else under it (or over it near the bottom of the window),
    // its arrow near the row's start. The open story's header always has it under. A phone's sheet ignores all of
    // this (css/reader/mobile.css).
    place: function () {
        if (!this.$popover) return;
        var anchor = this.anchor()[0];
        if (!anchor || !$.contains(document.documentElement, anchor)) return;
        var rect = anchor.getBoundingClientRect();
        var width = this.$popover.outerWidth();
        var height = this.$popover.outerHeight();
        var view_width = document.documentElement.clientWidth;
        var view_height = window.innerHeight;
        var rtl = NEWSBLUR.utils.is_rtl();
        var gap = 12;
        var margin = 8;
        var clamp = function (value, low, high) { return Math.max(low, Math.min(value, high)); };
        var beside = rtl ? rect.left - gap - width : rect.right + gap;
        var fits_beside = rtl ? beside >= margin : beside + width <= view_width - margin;
        var is_row = $(anchor).is('.NB-story-title');
        var placement, left, top;
        var $arrow = this.$popover.children('.arrow');
        $arrow.css({ top: '', left: '', right: '' });
        if (is_row && fits_beside) {
            placement = 'right';
            left = beside;
            var point = rect.top + Math.min(rect.height, 56) / 2;
            top = clamp(point - 28, margin, Math.max(margin, view_height - height - margin));
            $arrow.css({ top: clamp(point - top, 18, height - 18) });
        } else {
            var below = rect.bottom + gap;
            var fits_below = below + height <= view_height - margin || rect.top - gap - height < margin;
            placement = fits_below ? 'bottom-left' : 'top-left';
            top = fits_below ? below : rect.top - gap - height;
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
        this.$popover.removeClass('right left top bottom bottom-left bottom-right top-left top-right').addClass(placement);
        this.$popover.css({ top: top + window.pageYOffset, left: left + window.pageXOffset, right: 'auto', bottom: 'auto' });
    },

    // ===========
    // = Actions =
    // ===========

    close_popover: function (e) {
        e && e.preventDefault();
        this.close();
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
