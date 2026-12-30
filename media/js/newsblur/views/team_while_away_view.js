// team_while_away_view.js: "While you were out" card at the top of the dashboard's story column (W5,
// apps/team/while_away.py). Shows once the teammate has returned after at least their configured absence threshold
// (default 8 hours, Q13) and until dismissed. Zero queries and no DOM when not on a team or when team_away_since is
// unset. When nothing was sent, mentioned, or flagged, draws a single quiet "Welcome back" line with how much the
// team read.
NEWSBLUR.Views.TeamWhileAwayView = Backbone.View.extend({

    className: 'NB-team-away-container',

    events: {
        'click [data-action="away-dismiss"]': 'dismiss',
        'click [data-action="away-open"]': 'open_story',
        'click [data-action="away-open-board"]': 'open_board'
    },

    initialize: function () {
        this.data = null;
        this.loading = false;
        this.dismissed = false;
    },

    icon_el: function (name) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name, 'aria-hidden': 'true' });
    },

    refresh: function () {
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        var since = NEWSBLUR.assets.team_away_since;
        if (!team || !since) {
            this.data = null;
            this.$el.empty();
            return this;
        }
        if (this.loading) return this;
        this.loading = true;
        this.dismissed = false;
        NEWSBLUR.assets.fetch_team_while_away(null, _.bind(function (res) {
            this.loading = false;
            if (res && res.code > 0 && res.since) {
                this.data = res;
                this.render();
            } else {
                this.data = null;
                this.$el.empty();
            }
        }, this), _.bind(function () {
            this.loading = false;
        }, this));
        return this;
    },

    format_since: function (unix_sec) {
        if (!unix_sec) return '';
        var dt = new Date(unix_sec * 1000);
        try {
            return new Intl.DateTimeFormat(document.documentElement.lang || 'en', {
                weekday: 'long',
                hour: 'numeric',
                minute: '2-digit'
            }).format(dt);
        } catch (e) {
            return dt.toLocaleString();
        }
    },

    render: function () {
        this.$el.empty();
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team || !this.data || !this.data.since || this.dismissed) return this;

        var d = this.data;
        var rules = NEWSBLUR.team_story_state;
        var members = team.members || [];
        var me = NEWSBLUR.Globals.user_id;
        var former = NEWSBLUR.assets.team_former_readers;
        var since_label = this.format_since(d.since);
        var total_reads = _.reduce(d.reads || [], function (sum, row) { return sum + (row.total || 0); }, 0);

        var has_personal = (d.must_read && d.must_read.length) ||
            (d.assigned && d.assigned.length) ||
            (d.mentions && d.mentions.length);
        var has_team_activity = (d.activity && ((d.activity.counts && d.activity.counts.length) || (d.activity.stories && d.activity.stories.length))) ||
            (d.saved && d.saved.count > 0);

        if (!has_personal && !has_team_activity) {
            var $empty = $.make('div', {
                className: 'NB-team-away NB-team-away-nothing',
                role: 'region',
                'aria-label': gettext('While you were out')
            }, [
                $.make('span', { className: 'NB-team-away-icon' }, [this.icon_el('team')]),
                $.make('div', { className: 'NB-team-away-nothing-text' }, [
                    $.make('b', gettext('Welcome back.')),
                    ' ',
                    rules.while_away_empty_text(since_label, total_reads)
                ]),
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-away-dismiss',
                    'data-action': 'away-dismiss',
                    'aria-label': gettext('Dismiss')
                }, [this.icon_el('close')])
            ]);
            this.$el.append($empty);
            return this;
        }

        var story_btn = function (item, meta_nodes, kind) {
            return $.make('button', {
                type: 'button',
                className: 'NB-team-away-story' + (kind ? ' NB-team-away-' + kind : ''),
                'data-action': 'away-open',
                'data-story-hash': item.story_hash,
                'data-feed-id': String(item.story_feed_id)
            }, [
                $.make('img', { src: $.favicon(item.story_feed_id), alt: '' }),
                $.make('span', { className: 'NB-team-away-story-text' }, [
                    $.make('span', { className: 'NB-team-away-story-title', dir: 'auto' },
                        NEWSBLUR.text_utils.decode_entities(item.story_title || gettext('Untitled story'))),
                    $.make('span', { className: 'NB-team-away-story-meta' }, meta_nodes)
                ])
            ]);
        };

        var groups = [];

        // 1. Must read for you
        if (d.must_read && d.must_read.length) {
            groups.push({
                key: 'must',
                title: gettext('Must read for you'),
                glyph: 'flag',
                count: d.must_read.length,
                body: _.map(d.must_read, function (item) {
                    var who = rules.person_name(item.by, members, me, former);
                    return story_btn(item, [
                        document.createTextNode(interpolate(gettext('Flagged by %(name)s'), { name: who }, true))
                    ], 'must');
                })
            });
        }

        // 2. Sent to you and mentions
        var for_you = [];
        _.each(d.assigned || [], function (item) {
            var who = rules.person_name(item.by, members, me, former);
            var nodes = [document.createTextNode(item.kind === 'handed' ?
                interpolate(gettext('%(name)s sent you this'), { name: who }, true) :
                (item.due ?
                    interpolate(gettext('%(name)s assigned it to you, due %(due)s'), { name: who, due: rules.format_due(item.due, rules.local_ymd(), document.documentElement.lang || 'en') }, true) :
                    interpolate(gettext('%(name)s assigned it to you'), { name: who }, true)))];
            if (item.note) {
                nodes.push(document.createTextNode(': '));
                nodes.push($.make('q', { className: 'NB-team-note-quote' }, item.note));
            }
            for_you.push(story_btn(item, nodes, 'foryou'));
        });
        _.each(d.mentions || [], function (item) {
            var who = rules.person_name(item.by, members, me, former);
            var nodes = [document.createTextNode(interpolate(gettext('%(name)s mentioned you'), { name: who }, true))];
            if (item.text) {
                nodes.push(document.createTextNode(': '));
                nodes.push($.make('q', { className: 'NB-team-note-quote' }, item.text));
            }
            for_you.push(story_btn(item, nodes, 'foryou'));
        });
        if (for_you.length) {
            groups.push({
                key: 'foryou',
                title: gettext('Sent to you and mentions'),
                glyph: 'foryou',
                count: for_you.length,
                body: for_you
            });
        }

        // 3. What the team claimed and finished
        var act_counts = (d.activity && d.activity.counts) || [];
        var act_stories = (d.activity && d.activity.stories) || [];
        if (act_counts.length || act_stories.length) {
            var act_body = [];
            if (act_counts.length) {
                act_body.push($.make('div', { className: 'NB-team-away-sentence' }, _.map(act_counts, function (row) {
                    var member = rules.member_of(members, row.user_id);
                    var name = rules.person_name(row.user_id, members, me, former);
                    var parts = [];
                    if (row.claimed) parts.push(interpolate(ngettext('claimed %(count)s', 'claimed %(count)s', row.claimed), { count: row.claimed }, true));
                    if (row.done) parts.push(interpolate(ngettext('finished %(count)s', 'finished %(count)s', row.done), { count: row.done }, true));
                    return $.make('span', { className: 'NB-team-away-who' }, _.compact([
                        member && NEWSBLUR.Views.Folder.make_face(member, 'small'),
                        $.make('b', { dir: 'auto' }, name),
                        document.createTextNode(parts.join(', '))
                    ]));
                })));
            }
            _.each(act_stories.slice(0, 6), function (item) {
                var who = rules.person_name(item.by, members, me, former);
                var label = item.action === 'done' ?
                    interpolate(gettext('%(name)s finished it'), { name: who }, true) :
                    interpolate(gettext('%(name)s claimed it'), { name: who }, true);
                act_body.push(story_btn(item, [document.createTextNode(label)]));
            });
            groups.push({
                key: 'acts',
                title: gettext('What the team claimed and finished'),
                glyph: 'status-done',
                body: act_body
            });
        }

        // 4. What the team read
        if (d.reads && d.reads.length) {
            var most = _.max(_.pluck(d.reads, 'total')) || 1;
            var read_rows = _.map(d.reads, _.bind(function (row) {
                var share = Math.max(8, Math.round((row.total / most) * 100));
                return $.make('div', { className: 'NB-team-away-read-row' }, [
                    $.make('span', { className: 'NB-team-away-read-folder', dir: 'auto' }, [
                        this.icon_el('folder'),
                        document.createTextNode(row.folder)
                    ]),
                    $.make('span', { className: 'NB-team-away-read-bar', style: '--nb-share: ' + share + '%' },
                        _.map(row.readers || [], function (r) {
                            var name = rules.person_name(r.user_id, members, me, former);
                            var hue = NEWSBLUR.team_feed_list.hue(name);
                            return $.make('span', {
                                className: 'NB-team-away-read-part',
                                style: '--nb-avatar-hue: ' + hue + '; flex-grow: ' + r.count,
                                'data-tip': interpolate(gettext('%(name)s read %(count)s'), { name: name, count: r.count }, true)
                            });
                        })),
                    $.make('span', { className: 'NB-team-away-read-who' }, _.map(row.readers || [], function (r) {
                        var name = rules.person_name(r.user_id, members, me, former);
                        return $.make('span', [document.createTextNode(name + ' '), $.make('b', String(r.count))]);
                    }))
                ]);
            }, this));
            groups.push({
                key: 'read',
                title: gettext('What the team read'),
                glyph: 'shared',
                count: total_reads,
                body: [$.make('div', { className: 'NB-team-away-read' }, read_rows)]
            });
        }

        // 5. Saved by the team
        if (d.saved && d.saved.count > 0) {
            groups.push({
                key: 'saved',
                title: gettext('Saved by the team'),
                glyph: 'saved',
                count: d.saved.count,
                body: [$.make('button', {
                    type: 'button',
                    className: 'NB-team-link',
                    'data-action': 'away-open-board'
                }, interpolate(ngettext(
                    '%(count)s story saved since, with the team\'s tags. Open the board',
                    '%(count)s stories saved since, with the team\'s tags. Open the board',
                    d.saved.count
                ), { count: d.saved.count }, true))]
            });
        }

        var $card = $.make('div', {
            className: 'NB-team-away',
            role: 'region',
            'aria-label': gettext('While you were out')
        }, [
            $.make('div', { className: 'NB-team-away-head' }, [
                $.make('span', { className: 'NB-team-away-icon' }, [this.icon_el('team')]),
                $.make('div', { className: 'NB-team-away-title' }, [
                    $.make('b', gettext('While you were out')),
                    $.make('span', { dir: 'auto' }, interpolate(gettext('%(team)s since %(since)s'), {
                        team: team.team_name,
                        since: since_label
                    }, true))
                ]),
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-away-dismiss-button',
                    'data-action': 'away-dismiss'
                }, gettext('Dismiss'))
            ]),
            $.make('div', { className: 'NB-team-away-groups' }, _.map(groups, _.bind(function (g, idx) {
                return $.make('section', {
                    className: 'NB-team-away-group NB-team-away-group-' + g.key,
                    style: '--nb-stagger: ' + idx
                }, [
                    $.make('div', { className: 'NB-team-away-group-title' }, _.compact([
                        this.icon_el(g.glyph),
                        $.make('span', g.title),
                        g.count > 0 && $.make('span', { className: 'NB-team-away-count' }, String(g.count))
                    ]))
                ].concat(g.body));
            }, this)))
        ]);

        this.$el.append($card);
        return this;
    },

    dismiss: function (e) {
        e.preventDefault();
        this.dismissed = true;
        var $card = this.$('.NB-team-away');
        $card.addClass('NB-team-away-leave');
        _.delay(_.bind(function () { this.$el.empty(); }, this), 210);
        NEWSBLUR.assets.dismiss_team_while_away();
    },

    open_story: function (e) {
        e.preventDefault();
        var $btn = $(e.currentTarget);
        var hash = $btn.attr('data-story-hash');
        var feed_id = parseInt($btn.attr('data-feed-id'), 10);
        if (hash && NEWSBLUR.reader.open_team_story_by_hash) {
            NEWSBLUR.reader.open_team_story_by_hash(hash, feed_id);
        }
    },

    open_board: function (e) {
        e.preventDefault();
        if (NEWSBLUR.reader.open_team_board) {
            NEWSBLUR.reader.open_team_board();
        }
    }

});
