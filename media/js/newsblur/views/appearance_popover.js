// appearance_popover.js: the Feeds, Story titles and Style menus' appearance settings.
//
// NEWSBLUR.Appearance describes every setting once: which area it belongs to (feeds, titles or
// detail), its preference, its options, and its icons. From that description it puts one body
// class per setting on the page (NB-<prefix>-<setting>-<value>, styled by
// css/reader/feed_list_options.css, css/reader/story_titles_options.css and
// css/reader/story_detail/*.css), draws the controls, and names the preset a reader is on.
//
// A setting with `pref` is an older preference (density, image preview, feed font and so on) whose
// body class reader.js apply_story_styling already handles; it is only shown and changed here.
// NEWSBLUR.AppearancePopover is the menu itself for feeds and titles; the Style menu
// (views/story_options_popover.js) draws the detail settings inside itself with attach().

NEWSBLUR.Appearance = {

    // appearance_popover.js: icons are drawn on a 16px grid in the current text color. shapes()
    // takes rounded bars as [x, y, width, height, radius, opacity].
    svg: function (inner) {
        return '<svg class="NB-appearance-icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false">' + inner + '</svg>';
    },

    shapes: function (list) {
        return this.svg(_.map(list, function (s) {
            return '<rect x="' + s[0] + '" y="' + s[1] + '" width="' + s[2] + '" height="' + s[3] +
                '" rx="' + (s[4] || 0) + '"' + (s[5] ? ' opacity="' + s[5] + '"' : '') + '/>';
        }).join(''));
    },

    icon: function (name) {
        var line = 'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"';
        var rows = [[6, 4, 8, 1.6, .8, .45], [6, 7.2, 8, 1.6, .8, .45], [6, 10.4, 5, 1.6, .8, .45]];
        var text = [[2, 4, 6.5, 1.6, .8, .4], [2, 7.2, 6.5, 1.6, .8, .4], [2, 10.4, 4.5, 1.6, .8, .4]];
        var icons = {
            preset: this.svg('<path d="M8 1.8l1.7 3.8 4.1.4-3.1 2.8.9 4.1L8 10.8l-3.6 2.1.9-4.1L2.2 6l4.1-.4z"/>'),
            title: this.shapes([[2, 3, 12, 3.2, 1], [2, 8.5, 9, 1.6, .8, .45], [2, 11.5, 6, 1.6, .8, .45]]),
            byline: this.shapes([[2, 7, 3, 2, 1], [6, 7, 4, 2, 1, .5], [11, 7, 3, 2, 1, .5]]),
            place: this.shapes([[2, 3, 12, 2, 1, .4], [2, 7, 12, 2, 1, .4], [2, 11, 7, 2, 1]]),
            'place-below': this.shapes([[2, 3, 12, 2, 1, .4], [2, 7, 12, 2, 1, .4], [2, 11, 7, 2, 1]]),
            'place-between': this.shapes([[2, 3, 12, 2, 1, .4], [2, 7, 7, 2, 1], [2, 11, 12, 2, 1, .4]]),
            'place-above': this.shapes([[2, 3, 7, 2, 1], [2, 7, 12, 2, 1, .4], [2, 11, 12, 2, 1, .4]]),
            show: this.svg('<path d="M1.5 8s2.4-4.5 6.5-4.5S14.5 8 14.5 8s-2.4 4.5-6.5 4.5S1.5 8 1.5 8z" ' + line + '/><circle cx="8" cy="8" r="2"/>'),
            preview: this.shapes([[2, 3, 12, 1.6, .8], [2, 6, 12, 1.6, .8, .5], [2, 9, 12, 1.6, .8, .5], [2, 12, 8, 1.6, .8, .5]]),
            'lines-0': this.shapes([[2, 7, 12, 2.2, 1]]),
            'lines-1': this.shapes([[2, 4.5, 12, 2.2, 1], [2, 9, 12, 1.6, .8, .5]]),
            'lines-2': this.shapes([[2, 3, 12, 2.2, 1], [2, 7.5, 12, 1.6, .8, .5], [2, 10.5, 9, 1.6, .8, .5]]),
            'lines-3': this.shapes([[2, 2, 12, 2.2, 1], [2, 6, 12, 1.4, .7, .5], [2, 8.6, 12, 1.4, .7, .5], [2, 11.2, 12, 1.4, .7, .5], [2, 13.8, 7, 1.4, .7, .5]]),
            image: this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><path d="M4.2 11l2.8-3.4 2 2.1 1.4-1.4 1.6 2.7z"/>'),
            'image-none': this.shapes([[2, 4, 12, 1.6, .8, .4], [2, 7.2, 12, 1.6, .8, .4], [2, 10.4, 8, 1.6, .8, .4]]),
            'image-small-left': this.shapes([[2, 4.5, 4.5, 7, 1]].concat([[8, 4, 6, 1.6, .8, .4], [8, 7.2, 6, 1.6, .8, .4], [8, 10.4, 4, 1.6, .8, .4]])),
            'image-large-left': this.shapes([[2, 3, 7, 10, 1], [10.5, 4, 3.5, 1.6, .8, .4], [10.5, 7.2, 3.5, 1.6, .8, .4], [10.5, 10.4, 2.5, 1.6, .8, .4]]),
            'image-large-right': this.shapes([[7, 3, 7, 10, 1], [2, 4, 3.5, 1.6, .8, .4], [2, 7.2, 3.5, 1.6, .8, .4], [2, 10.4, 2.5, 1.6, .8, .4]]),
            'image-small-right': this.shapes(text.concat([[9.5, 4.5, 4.5, 7, 1]])),
            'image-tall': this.shapes(text.concat([[10, 2.5, 4, 11, 1]])),
            'image-square': this.shapes(text.concat([[9.5, 3.5, 4.5, 4.5, 1]])),
            'image-wide': this.shapes(text.concat([[9, 3.5, 5, 3.4, 1]])),
            bar: this.shapes([[2, 2, 2.2, 12, 1]].concat(rows)),
            'bar-bar': this.shapes([[2, 1.5, 2.2, 13, 0]].concat(rows)),
            'bar-inset': this.shapes([[2.4, 3.5, 2.2, 9, 1.1]].concat(rows)),
            'bar-hair': this.shapes([[2.6, 1.5, 1, 13, 0]].concat(rows)),
            'bar-none': this.shapes([[1.6, 6.2, 3.4, 3.4, 1]].concat(rows)),
            color: this.svg('<circle cx="5" cy="8" r="3.4" opacity=".3"/><circle cx="11" cy="8" r="3.4"/>'),
            weight: this.svg('<text x="1" y="12.5" font-size="12" font-weight="300" font-family="Helvetica, Arial, sans-serif">A</text><text x="8" y="12.5" font-size="12" font-weight="900" font-family="Helvetica, Arial, sans-serif">A</text>'),
            read: this.svg('<path d="M3 8.5l3.2 3.2L13 4.8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'),
            'read-fade': this.shapes([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, .22]]),
            'read-soft': this.shapes([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, .5]]),
            'read-dim': this.shapes([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, .13]]),
            'read-ghost': this.shapes([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, .07]]),
            'read-weight': this.shapes([[2, 4, 12, 2.8, 1], [2, 10, 12, 1.3, .65]]),
            density: this.shapes([[2, 3, 12, 2, 1], [2, 7, 12, 2, 1], [2, 11, 12, 2, 1]]),
            'density-compact': this.shapes([[2, 3.5, 12, 1.8, .9], [2, 6.2, 12, 1.8, .9], [2, 8.9, 12, 1.8, .9], [2, 11.6, 12, 1.8, .9]]),
            'density-comfortable': this.shapes([[2, 3, 12, 2, 1], [2, 7, 12, 2, 1], [2, 11, 12, 2, 1]]),
            list: this.shapes([[2, 4, 12, 1.6, .8], [2, 7.2, 12, 1.6, .8], [2, 10.4, 12, 1.6, .8]]),
            'list-stacked': this.shapes([[2, 3, 9, 2, 1], [2, 6.2, 12, 1.4, .7, .45], [2, 10, 9, 2, 1], [2, 13.2, 12, 1.4, .7, .45]]),
            'list-single': this.shapes([[2, 4, 4, 1.8, .9], [7, 4, 7, 1.8, .9, .45], [2, 7.2, 4, 1.8, .9], [7, 7.2, 7, 1.8, .9, .45], [2, 10.4, 4, 1.8, .9], [7, 10.4, 7, 1.8, .9, .45]]),
            font: this.svg('<text x="0.5" y="12.5" font-size="11.5" font-weight="700" font-family="Georgia, serif">A</text><text x="9" y="12.5" font-size="11.5" font-weight="700" font-family="Georgia, serif">a</text>'),
            size: this.svg('<text x="1" y="12.5" font-size="8" font-weight="700" font-family="Helvetica, Arial, sans-serif">A</text><text x="7" y="12.5" font-size="12.5" font-weight="700" font-family="Helvetica, Arial, sans-serif">A</text>'),
            tags: this.svg('<path d="M2 2.5h5.2l6.3 6.3-5 5L2.2 7.5z" ' + line + '/><circle cx="5" cy="5.3" r="1.1"/>'),
            tagsat: this.shapes([[2, 3.5, 9, 2, 1, .4], [2, 8.5, 4, 3, 1.5], [7, 8.5, 4, 3, 1.5]]),
            'tagsat-line': this.shapes([[2, 3.5, 9, 2, 1, .4], [2, 8.5, 4, 3, 1.5], [7, 8.5, 4, 3, 1.5]]),
            'tagsat-inline': this.shapes([[1.5, 7, 5, 2, 1, .4], [7.5, 6.5, 3.2, 3, 1.5], [11.3, 6.5, 3.2, 3, 1.5]]),
            search: this.svg('<circle cx="7" cy="7" r="4" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.2 10.2L14 14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
            arrow: this.svg('<path d="M3 8h9M8.5 4.5L12 8l-3.5 3.5" ' + line + '/>'),
            lede: this.shapes([[2, 2.5, 12, 3, 1], [2, 7.5, 12, 1.4, .7, .45], [2, 10, 12, 1.4, .7, .45], [2, 12.5, 7, 1.4, .7, .45]]),
            actions: this.shapes([[1.5, 6, 3.6, 4, 1.2], [6.2, 6, 3.6, 4, 1.2], [10.9, 6, 3.6, 4, 1.2]]),
            labels: this.shapes([[2, 5, 4, 6, 1.2], [7.5, 7.2, 6.5, 1.6, .8]]),
            counts: this.shapes([[3, 4, 10, 8, 2.4]]),
            'counts-square': this.shapes([[3, 4, 10, 8, 2]]),
            'counts-round': this.shapes([[2.5, 4, 11, 8, 4]]),
            favicon: this.svg('<rect x="3" y="3" width="10" height="10" rx="2.5" ' + line + '/><circle cx="8" cy="8" r="2"/>'),
            folder: this.svg('<path d="M2 4.5c0-.6.4-1 1-1h3l1.5 1.5H13c.6 0 1 .4 1 1V12c0 .6-.4 1-1 1H3c-.6 0-1-.4-1-1z"/>'),
            dot: this.svg('<circle cx="8" cy="8" r="3.2"/>'),
            clock: this.svg('<circle cx="8" cy="8" r="5.5" ' + line + '/><path d="M8 5v3.2l2 1.3" ' + line + '/>'),
            author: this.svg('<circle cx="8" cy="5.5" r="2.6"/><path d="M3 13.5c.6-2.6 2.5-4 5-4s4.4 1.4 5 4z"/>'),
            leading: this.shapes([[2, 3, 12, 1.6, .8], [2, 7.2, 12, 1.6, .8], [2, 11.4, 12, 1.6, .8]]),
            'leading-xs': this.shapes([[2, 6, 12, 1.4, .7], [2, 8.6, 12, 1.4, .7]]),
            'leading-s': this.shapes([[2, 5.4, 12, 1.4, .7], [2, 9.2, 12, 1.4, .7]]),
            'leading-m': this.shapes([[2, 4.8, 12, 1.4, .7], [2, 9.8, 12, 1.4, .7]]),
            'leading-l': this.shapes([[2, 4, 12, 1.4, .7], [2, 10.6, 12, 1.4, .7]]),
            'leading-xl': this.shapes([[2, 3, 12, 1.4, .7], [2, 11.6, 12, 1.4, .7]]),
            position: this.shapes([[1, 2, 1.2, 12, .6, .4], [13.8, 2, 1.2, 12, .6, .4], [4.5, 4, 7, 8, 1]]),
            'position-stretch': this.shapes([[1.5, 4, 13, 8, 1]]),
            'position-left': this.shapes([[1, 2, 1.2, 12, .6], [3.4, 4, 7, 8, 1, .7]]),
            'position-center': this.shapes([[7.4, 1.5, 1.2, 13, .6], [3.5, 4, 9, 8, 1, .7]]),
            'position-right': this.shapes([[13.8, 2, 1.2, 12, .6], [5.6, 4, 7, 8, 1, .7]]),
            pane: this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><path d="M6.5 3v10" ' + line + '/>'),
            'pane-west': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="3.6" width="4" height="8.8" rx="1"/>'),
            'pane-north': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="3.6" width="10.8" height="3.4" rx="1"/>'),
            'pane-south': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="9" width="10.8" height="3.4" rx="1"/>'),
            stories: this.shapes([[3, 2, 10, 5, 1], [3, 9, 10, 5, 1, .5]]),
            'stories-all': this.shapes([[3, 2, 10, 5, 1], [3, 9, 10, 5, 1, .5]]),
            'stories-single': this.shapes([[3, 4, 10, 8, 1]]),
            grid: this.shapes([[2, 2, 5.2, 5.2, 1], [8.8, 2, 5.2, 5.2, 1], [2, 8.8, 5.2, 5.2, 1], [8.8, 8.8, 5.2, 5.2, 1]]),
            height: this.svg('<path d="M8 2v12M5 5l3-3 3 3M5 11l3 3 3-3" ' + line + '/>'),
            sliders: this.svg('<path d="M2 4.5h12M2 8h12M2 11.5h12" ' + line + '/><circle cx="5.5" cy="4.5" r="1.7"/><circle cx="10.5" cy="8" r="1.7"/><circle cx="6.5" cy="11.5" r="1.7"/>')
        };
        return icons[name] || '';
    },

    // appearance_popover.js: shown under the Story menu to readers who can't pick the premium fonts.
    premium_note: function () {
        if (NEWSBLUR.Globals.is_premium) return null;
        // One translated sentence; the markers wrap the upgrade link.
        return $.make('span').html(interpolate(
            _.escape(gettext('Premium fonts require a %(link_start)spremium account%(link_end)s')),
            { link_start: '<span class="NB-splash-link NB-premium-link">', link_end: '</span>' }, true));
    },

    // appearance_popover.js: the whole description. Built on demand so its labels are in the
    // reader's language. A control is {key, def} for a setting of this file or {pref} for an older
    // one; `toggles` is a row of on/off settings.
    areas: function () {
        if (this._areas) return this._areas;
        // The sharing services are named by the asset model, which loads after the first styling pass.
        var sharing_services = NEWSBLUR.assets && NEWSBLUR.assets.third_party_sharing_services;
        var sizes = [['xs', 'XS'], ['s', 'S'], ['m', 'M'], ['l', 'L'], ['xl', 'XL']];
        // Every piece of text has the same three choices: how large, how dark and how heavy.
        var tones = [['lighter', gettext('Lighter')], ['light', gettext('Light')], ['gray', gettext('Gray')], ['dark', gettext('Dark')], ['black', gettext('Black')]];
        var weights = [['regular', gettext('Regular')], ['medium', gettext('Medium')], ['semibold', gettext('Semibold')], ['bold', gettext('Bold')]];
        var text_controls = function (keys, defs) {
            return [
                { key: keys[0], def: defs[0], label: gettext('Size'), icon: 'size', options: sizes },
                { key: keys[1], def: defs[1], label: gettext('Color'), icon: 'color', options: tones },
                { key: keys[2], def: defs[2], label: gettext('Weight'), icon: 'weight', options: weights }
            ];
        };
        var feed_font = { pref: 'feed_font', label: gettext('Font'), icon: 'font', options: [['whitney', 'Whitney'], ['lucida', 'Lucida'], ['gotham', 'Gotham']] };
        var feed_size = { pref: 'feed_size', label: gettext('Size'), icon: 'size', options: sizes };
        var density = { pref: 'density', label: gettext('Spacing'), icon: 'density', options: [['compact', gettext('Compact'), 'density-compact'], ['comfortable', gettext('Comfortable'), 'density-comfortable']] };
        // Story titles have their own size and spacing; until a reader sets them they follow the feed list's.
        var title_size = _.extend({}, feed_size, { pref: 'story_title_size', inherit: 'feed_size' });
        var title_density = _.extend({}, density, { pref: 'story_title_density', inherit: 'density' });
        // How an open story's header is built (css/reader/story_detail/headers.css): where the site
        // lives, what the header sits on, how the byline is laid out, and whether the lead image and
        // the reading time take part. Each has a preset of the same name that also sets its text.
        var headers = [
            ['standard', gettext('Standard')], ['reader', gettext('Reader')], ['emblem', gettext('Emblem')],
            ['front', gettext('Front Page')], ['cover', gettext('Cover')], ['tinted', gettext('Tinted')],
            ['poster', gettext('Poster')], ['gazette', gettext('Gazette')], ['ledger', gettext('Ledger')],
            ['margin', gettext('Margin')], ['section', gettext('Section')], ['card', gettext('Card')],
            ['terminal', gettext('Terminal')], ['spine', gettext('Spine')], ['byline', gettext('Byline')],
            ['dateline', gettext('Dateline')], ['quiet', gettext('Quiet')], ['band', gettext('Band')],
            ['longform', gettext('Longform')], ['night', gettext('Night')]
        ];
        var header_text = {
            reader: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'hash' },
            emblem: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'outline' },
            front: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps' },
            cover: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author' },
            tinted: { sd_tsize: 'l', sd_tags: 'outline' },
            poster: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author' },
            gazette: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps' },
            ledger: { sd_tsize: 's', sd_msize: 's', sd_tags: 'hash', sd_tagsat: 'inline' },
            margin: { sd_tsize: 'l', sd_tweight: 'bold', sd_msize: 's', sd_tags: 'caps' },
            section: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'link' },
            card: {},
            terminal: { sd_tweight: 'medium', sd_msize: 's', sd_tags: 'hash' },
            spine: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline' },
            byline: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline' },
            dateline: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'hash' },
            quiet: { sd_tsize: 'xl', sd_tweight: 'regular', sd_tcolor: 'dark', sd_msize: 's', sd_mcolor: 'lighter', sd_showtags: 'off' },
            band: { sd_tsize: 'l', sd_meta: 'author' },
            longform: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'caps' },
            night: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'outline' }
        };
        // The Story presets come in families, each a labelled row of the menu: the reader's own look,
        // plain reading layouts, ones borrowed from print, ones led by the site's color, and ones led
        // by the story's image.
        var story_preset_groups = [
            ['newsblur', 'NewsBlur'], ['plain', gettext('Plain')], ['print', gettext('Print')],
            ['color', gettext('Site color')], ['picture', gettext('Picture')]
        ];
        var header_groups = {
            band: 'newsblur',
            reader: 'plain', emblem: 'plain', byline: 'plain', ledger: 'plain', quiet: 'plain', terminal: 'plain',
            front: 'print', gazette: 'print', section: 'print', margin: 'print', dateline: 'print',
            tinted: 'color', poster: 'color', spine: 'color', night: 'color',
            cover: 'picture', card: 'picture', longform: 'picture'
        };
        var header_presets = _.map(_.rest(headers), function (header) {
            return { name: header[0], label: header[1], group: header_groups[header[0]], layout: true, set: _.extend({ sd_header: header[0] }, header_text[header[0]]) };
        });
        // How the feed list itself is drawn (css/reader/feed_list_layouts.css): where counts, icons and
        // folders sit and what a site's own color does. Each has a preset of the same name that also
        // sets the text and count choices that suit it.
        var feed_layouts = [
            ['standard', gettext('Standard')], ['airy', gettext('Airy')], ['mail', gettext('Mail')],
            ['dots', gettext('Dots')], ['ledger', gettext('Ledger')], ['terminal', gettext('Terminal')],
            ['sidebar', gettext('Sidebar')], ['cards', gettext('Cards')], ['tree', gettext('Tree')],
            ['large', gettext('Large')], ['colordots', gettext('Color dots')],
            ['tintcounts', gettext('Tinted counts')], ['spine', gettext('Spine')]
        ];
        var feed_layout_text = {
            airy: { fl_ssize: 'l', fl_scolor: 'black', fl_sweight: 'regular', fl_folders: 'caps', fl_fsize: 's', fl_fcolor: 'light', fl_counts: 'plain', fl_cweight: 'regular' },
            mail: { fl_counts: 'plain' },
            dots: {},
            ledger: { fl_sweight: 'medium', fl_favicons: 'off', fl_folders: 'caps', fl_fsize: 's', fl_counts: 'plain' },
            terminal: { fl_sweight: 'regular', fl_favicons: 'off', fl_fcolor: 'black', fl_fweight: 'semibold', fl_counts: 'plain', fl_cweight: 'regular' },
            sidebar: { fl_scolor: 'black', fl_sweight: 'medium', fl_fsize: 's', fl_fcolor: 'light', fl_fweight: 'semibold', fl_counts: 'plain', fl_cweight: 'medium' },
            cards: { fl_sweight: 'medium', fl_fcolor: 'black', fl_counts: 'round' },
            tree: { fl_sweight: 'medium', fl_counts: 'plain' },
            large: { fl_ssize: 'l', fl_scolor: 'black', fl_sweight: 'semibold', fl_folders: 'caps', fl_fsize: 's', fl_fcolor: 'light', fl_counts: 'hidden' },
            colordots: { fl_sweight: 'medium', fl_counts: 'plain' },
            tintcounts: { fl_sweight: 'semibold', fl_counts: 'round' },
            spine: { fl_counts: 'plain' }
        };
        // The Feeds presets come in families too: the reader's own look, plain lists, ones that change
        // how folders and sites are built, and ones drawn with each site's color.
        var feed_preset_groups = [
            ['newsblur', 'NewsBlur'], ['plain', gettext('Plain')], ['structure', gettext('Structure')],
            ['color', gettext('Site color')]
        ];
        var feed_layout_groups = {
            airy: 'plain', mail: 'plain', dots: 'plain', ledger: 'plain', terminal: 'plain',
            sidebar: 'structure', cards: 'structure', tree: 'structure', large: 'structure',
            colordots: 'color', tintcounts: 'color', spine: 'color'
        };
        var feed_layout_presets = _.map(_.rest(feed_layouts), function (layout) {
            return { name: layout[0], label: layout[1], group: feed_layout_groups[layout[0]], layout: true, set: _.extend({ fl_list: layout[0] }, feed_layout_text[layout[0]]) };
        });
        // How a story's row is built in the story list (css/reader/story_titles_rows.css): where the
        // site and the time sit, what the row is drawn on, and what the image does. Each has a preset
        // of the same name that also sets the older choices to suit it, and names preview length,
        // image, list style and spacing like the first seven, so every preset lands on the same row.
        var title_rows = [
            ['standard', gettext('Standard')], ['reader', gettext('Reader')], ['inbox', gettext('Inbox')],
            ['timeline', gettext('Timeline')], ['quiet', gettext('Quiet')], ['terminal', gettext('Terminal')],
            ['front', gettext('Front Page')], ['gazette', gettext('Gazette')], ['section', gettext('Section')],
            ['dateline', gettext('Dateline')], ['index', gettext('Index')], ['tinted', gettext('Tinted')],
            ['chip', gettext('Chip')], ['block', gettext('Block')], ['cover', gettext('Cover')],
            ['banner', gettext('Banner')], ['card', gettext('Card')]
        ];
        var title_row_groups = {
            reader: 'plain', inbox: 'plain', timeline: 'plain', quiet: 'plain', terminal: 'plain',
            front: 'print', gazette: 'print', section: 'print', dateline: 'print', index: 'print',
            tinted: 'color', chip: 'color', block: 'color',
            cover: 'picture', banner: 'picture', card: 'picture'
        };
        var title_row_sets = {
            reader: { st_place: 'above', st_meta: 'caps', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right' },
            inbox: { st_title: 'medium', st_place: 'above', st_meta: 'time', st_bar: 'none', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right' },
            timeline: { st_title: 'regular', st_bar: 'none', st_dot: 'off', show_content_preview: 'medium', image_preview: 'large-right' },
            quiet: { st_title: 'medium', st_size: 'l', st_place: 'between', st_meta: 'quiet', st_msize: 's', st_mcolor: 'lighter', st_bar: 'none', st_dot: 'off', st_author: 'off', st_read: 'soft', st_image: 'square', show_content_preview: 'title', image_preview: 'small-right' },
            terminal: { st_title: 'medium', st_place: 'above', st_meta: 'quiet', st_msize: 's', st_bar: 'none', st_dot: 'off', st_image: 'square', show_content_preview: 'title', image_preview: 'small-right' },
            front: { st_title: 'bold', st_size: 'xl', st_bar: 'none', st_dot: 'off', show_content_preview: 'medium', image_preview: 'large-right' },
            gazette: { st_title: 'bold', st_size: 'l', st_psize: 'm', st_meta: 'caps', st_msize: 's', st_mcolor: 'black', st_bar: 'none', st_dot: 'off', show_content_preview: 'medium', image_preview: 'large-right' },
            section: { st_title: 'bold', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right' },
            dateline: { st_bar: 'none', st_dot: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right' },
            index: { st_title: 'bold', st_place: 'between', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'title', image_preview: 'small-right' },
            tinted: { st_place: 'above', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right' },
            chip: { st_place: 'above', st_meta: 'time', st_bar: 'none', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right' },
            block: { st_dot: 'off', st_image: 'square', show_content_preview: 'small', image_preview: 'small-right' },
            cover: { st_title: 'bold', st_bar: 'none', st_dot: 'off', st_author: 'off', show_content_preview: 'title', image_preview: 'large-right' },
            banner: { st_bar: 'none', st_dot: 'off', st_author: 'off', show_content_preview: 'medium', image_preview: 'large-right' },
            card: { st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'large-right' }
        };
        var title_row_presets = _.map(_.rest(title_rows), function (row) {
            return { name: row[0], label: row[1], group: title_row_groups[row[0]], layout: true, set: _.extend({ st_row: row[0], list_style: 'stacked', story_title_density: 'comfortable' }, title_row_sets[row[0]]) };
        });
        this._areas = {
            feeds: {
                label: gettext('Feeds'),
                prefix: 'fl',
                note: gettext('The font is shared with story titles.'),
                presets: [
                    { name: 'standard', label: gettext('Standard'), group: 'newsblur', set: {} },
                    { name: 'rounded', label: gettext('Rounded'), group: 'newsblur', set: { fl_counts: 'round' } },
                    { name: 'quiet', label: gettext('Minimal'), group: 'newsblur', set: { fl_counts: 'plain', fl_fweight: 'medium' } }
                ].concat(feed_layout_presets),
                preset_groups: feed_preset_groups,
                groups: [
                    { title: gettext('Feed list'), controls: [
                        { key: 'list', def: 'standard', label: gettext('Layout'), icon: 'list', wraps: true, options: feed_layouts }
                    ] },
                    { title: gettext('Sites'), controls: [
                        { key: 'lines', def: 'one', label: gettext('Site names'), icon: 'title', options: [['one', gettext('One line'), 'lines-0'], ['two', gettext('Two lines'), 'lines-1']] }
                    ].concat(text_controls(['ssize', 'scolor', 'sweight'], ['m', 'dark', 'bold']), [
                        { label: gettext('Show'), icon: 'show', toggles: [{ key: 'favicons', def: 'on', label: gettext('Site icons'), icon: 'favicon' }] }
                    ]) },
                    { title: gettext('Folders'), controls: [
                        { key: 'folders', def: 'regular', label: gettext('Folder names'), icon: 'folder', options: [['regular', gettext('As written')], ['caps', gettext('Capitals')]] }
                    ].concat(text_controls(['fsize', 'fcolor', 'fweight'], ['m', 'gray', 'bold'])) },
                    { title: gettext('Unread counts'), controls: [
                        { key: 'counts', def: 'square', label: gettext('Shape'), icon: 'counts', options: [['square', gettext('Square'), 'counts-square'], ['round', gettext('Round'), 'counts-round'], ['plain', gettext('Number')], ['hidden', gettext('Hidden')]] }
                    ].concat(text_controls(['csize', 'ccolor', 'cweight'], ['m', 'black', 'bold'])) },
                    { title: gettext('Text'), controls: [feed_font, feed_size, density] }
                ]
            },
            titles: {
                label: gettext('Story titles'),
                prefix: 'st',
                presets: [
                    // Seven rows, each with one idea about how large, dark and heavy its title is beside its byline
                    // and preview. Each names the older settings too (preview length, image, list style and
                    // spacing), so moving between presets always lands on the same row.
                    { name: 'standard', label: gettext('Standard'), group: 'newsblur', set: { show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' } },
                    // Headline: capital byline over a large black title, a big image.
                    { name: 'headline', label: gettext('Headline'), group: 'newsblur', set: { st_title: 'bold', st_size: 'xl', st_place: 'above', st_meta: 'caps', st_psize: 'l', st_pcolor: 'dark', st_bar: 'bar', show_content_preview: 'large', image_preview: 'large-right', list_style: 'stacked', story_title_density: 'comfortable' } },
                    // Magazine: a bold title beside a large image, with a long dark preview to read.
                    { name: 'magazine', label: gettext('Magazine'), group: 'newsblur', set: { st_title: 'bold', st_size: 'l', st_psize: 'm', st_pcolor: 'dark', show_content_preview: 'large', image_preview: 'large-left', list_style: 'stacked', story_title_density: 'comfortable' } },
                    // Large: everything a size up, for reading at a distance.
                    { name: 'large', label: gettext('Large'), group: 'newsblur', set: { st_size: 'xl', st_psize: 'l', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' } },
                    // Soft: nothing shouts. A medium gray title over a pale byline and preview, no site color.
                    { name: 'soft', label: gettext('Soft'), group: 'newsblur', set: { st_title: 'medium', st_color: 'gray', st_psize: 'm', st_pcolor: 'lighter', st_mcolor: 'lighter', st_meta: 'quiet', st_bar: 'none', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' } },
                    // Compact: small text, one line of preview, a small square image and tight spacing.
                    { name: 'compact', label: gettext('Compact'), group: 'newsblur', set: { st_size: 's', st_pcolor: 'light', st_msize: 'xs', st_place: 'between', st_meta: 'time', st_image: 'square', st_author: 'off', show_content_preview: 'small', image_preview: 'small-left', list_style: 'stacked', story_title_density: 'compact' } },
                    // Minimal: a ledger. One line per story in List, no preview or image, and unread is bold
                    // while read is regular, so nothing has to fade.
                    { name: 'minimal', label: gettext('Minimal'), group: 'newsblur', set: { st_title: 'bold', st_meta: 'quiet', st_bar: 'hair', st_read: 'weight', st_author: 'off', show_content_preview: 'title', image_preview: 'none', list_style: 'single', story_title_density: 'compact' } }
                ].concat(title_row_presets),
                preset_groups: story_preset_groups,
                groups: [
                    { title: gettext('Story row'), controls: [
                        { key: 'row', def: 'standard', label: gettext('Layout'), icon: 'list-stacked', wraps: true, options: title_rows }
                    ] },
                    // The title's own size beside the rest of the row; the Text group's Size scales the whole row.
                    { title: gettext('Title'), controls: text_controls(['size', 'color', 'title'], ['m', 'black', 'semibold']) },
                    { title: gettext('Byline'), controls: [
                        { key: 'place', def: 'below', label: gettext('Position'), icon: 'place', options: [['below', gettext('Below preview'), 'place-below'], ['between', gettext('Under title'), 'place-between'], ['above', gettext('Above title'), 'place-above']] },
                        { key: 'meta', def: 'site', label: gettext('Style'), icon: 'byline', options: [['site', gettext('Site in bold')], ['quiet', gettext('Plain')], ['time', gettext('Time on right')], ['caps', gettext('Capitals')]] },
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'site', def: 'on', label: gettext('Site'), icon: 'favicon' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Time'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread mark'), icon: 'dot' }
                        ] }
                    ].concat(text_controls(['msize', 'mcolor', 'mweight'], ['m', 'light', 'regular'])) },
                    { title: gettext('Preview'), controls: [
                        { pref: 'show_content_preview', reset: true, label: gettext('Length'), icon: 'preview', options: [['title', gettext('None'), 'lines-0'], ['small', gettext('Short'), 'lines-1'], ['medium', gettext('Medium'), 'lines-2'], ['large', gettext('Long'), 'lines-3']] }
                    ].concat(text_controls(['psize', 'pcolor', 'pweight'], ['s', 'gray', 'regular'])) },
                    { title: gettext('Image'), controls: [
                        { pref: 'image_preview', reset: true, label: gettext('Placement'), icon: 'image', options: [['none', gettext('None'), 'image-none'], ['small-left', '', 'image-small-left'], ['large-left', '', 'image-large-left'], ['large-right', '', 'image-large-right'], ['small-right', '', 'image-small-right']] },
                        { key: 'image', def: 'tall', label: gettext('Shape'), icon: 'image', options: [['tall', gettext('Story height'), 'image-tall'], ['square', gettext('Square'), 'image-square'], ['wide', gettext('Landscape'), 'image-wide']] }
                    ] },
                    { title: gettext('Row'), controls: [
                        { key: 'bar', def: 'inset', label: gettext('Site color'), icon: 'bar', options: [['inset', gettext('Inset'), 'bar-inset'], ['bar', gettext('Bar'), 'bar-bar'], ['hair', gettext('Hairline'), 'bar-hair'], ['none', gettext('None'), 'bar-none']] },
                        { key: 'read', def: 'fade', label: gettext('Read stories'), icon: 'read', options: [['weight', gettext('Regular weight'), 'read-weight'], ['soft', gettext('Lightly'), 'read-soft'], ['fade', gettext('Faded'), 'read-fade'], ['dim', gettext('Dimmer'), 'read-dim'], ['ghost', gettext('Faintest'), 'read-ghost']] },
                        title_density,
                        { pref: 'list_style', label: gettext('List view'), icon: 'list', options: [['stacked', gettext('Stacked'), 'list-stacked'], ['single', gettext('Single line'), 'list-single']] }
                    ] },
                    { title: gettext('Text'), controls: [feed_font, title_size] }
                ]
            },
            detail: {
                label: gettext('Story'),
                prefix: 'sd',
                presets: [
                    { name: 'standard', label: gettext('Standard'), group: 'newsblur', set: {} }
                ].concat(header_presets, [
                    { name: 'bold', label: gettext('Bold'), group: 'newsblur', set: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'hash', sd_actionsize: 'regular', sd_actionrest: 'full' } },
                    { name: 'magazine', label: gettext('Magazine'), group: 'newsblur', set: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps', sd_lede: 'on', sd_actions: 'pill', sd_actionsize: 'regular', sd_actionrest: 'faded' } },
                    { name: 'minimal', label: gettext('Minimal'), group: 'newsblur', set: { sd_tsize: 'l', sd_tweight: 'medium', sd_showtags: 'off', sd_actions: 'pill', sd_labels: 'off' } }
                ]),
                preset_groups: story_preset_groups,
                note: this.premium_note(),
                groups: [
                    { title: gettext('Header'), controls: [
                        { key: 'header', def: 'standard', label: gettext('Layout'), icon: 'title', wraps: true, options: headers }
                    ] },
                    { title: gettext('Story text'), controls: [
                        { pref: 'story_styling', update: 'update_font_family', label: gettext('Font'), icon: 'font', wraps: true, options: [['sans-serif', 'Helvetica'], ['serif', 'Palatino'], ['gotham', 'Gotham Narrow', null, true], ['sentinel', 'Sentinel', null, true], ['whitney', 'Whitney', null, true], ['chronicle', 'Chronicle', null, true]] },
                        { pref: 'story_size', update: 'update_story_font_size', label: gettext('Size'), icon: 'size', options: sizes },
                        { pref: 'story_line_spacing', update: 'update_line_spacing', label: gettext('Line spacing'), icon: 'leading', options: [['xs', '', 'leading-xs', false, gettext('Extra small')], ['s', '', 'leading-s', false, gettext('Small')], ['m', '', 'leading-m', false, gettext('Medium')], ['l', '', 'leading-l', false, gettext('Large')], ['xl', '', 'leading-xl', false, gettext('Extra large')]] },
                        { pref: 'story_position', update: 'update_story_position', label: gettext('Position'), icon: 'position', options: [['stretch', gettext('Full width'), 'position-stretch'], ['left', gettext('Left'), 'position-left'], ['center', gettext('Center'), 'position-center'], ['right', gettext('Right'), 'position-right']] },
                        { label: gettext('First paragraph'), icon: 'lede', toggles: [{ key: 'lede', def: 'off', label: gettext('Larger lede'), icon: 'lede' }] }
                    ] },
                    { title: gettext('Title'), controls: text_controls(['tsize', 'tcolor', 'tweight'], ['m', 'black', 'semibold']) },
                    { title: gettext('Byline'), controls: [
                        { key: 'meta', def: 'inline', label: gettext('Order'), icon: 'byline', options: [['inline', gettext('Date · Author')], ['author', gettext('Author · Date')], ['stacked', gettext('Stacked')], ['caps', gettext('Capitals')]] },
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'date', def: 'on', label: gettext('Date'), icon: 'clock' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'showtags', def: 'on', label: gettext('Tags'), icon: 'tags' }
                        ] }
                    ].concat(text_controls(['msize', 'mcolor', 'mweight'], ['m', 'light', 'regular'])) },
                    { title: gettext('Tags'), controls: [
                        { key: 'tags', def: 'pill', label: gettext('Style'), icon: 'tags', options: [['pill', gettext('Filled')], ['outline', gettext('Outlined')], ['hash', gettext('#tags')], ['caps', gettext('Capitals')], ['link', gettext('Links')]] },
                        { key: 'tagsat', def: 'line', label: gettext('Position'), icon: 'tagsat', options: [['line', gettext('Own line'), 'tagsat-line'], ['inline', gettext('After byline'), 'tagsat-inline']] },
                        { key: 'related', def: 'hover', label: gettext('Matching stories'), icon: 'search', options: [['hover', gettext('On hover'), 'search'], ['always', gettext('Always'), 'search'], ['arrow', gettext('Arrow'), 'arrow']] }
                    ].concat(text_controls(['gsize', 'gcolor', 'gweight'], ['m', 'gray', 'regular'])) },
                    { title: gettext('Actions'), controls: [
                        { key: 'actions', def: 'soft', label: gettext('Shape'), icon: 'actions', options: [['soft', gettext('Filled')], ['round', gettext('Round')], ['pill', gettext('Outlined')], ['ios', gettext('Bordered')]] },
                        { key: 'actionsize', def: 'small', label: gettext('Size'), icon: 'size', options: [['small', gettext('Small')], ['regular', gettext('Regular')]] },
                        { key: 'actionrest', def: 'ghost', label: gettext('At rest'), icon: 'read-fade', options: [['ghost', gettext('Ghost')], ['faded', gettext('Faded')], ['full', gettext('Full')]] },
                        { label: gettext('Show'), icon: 'show', toggles: [{ key: 'labels', def: 'on', label: gettext('Names'), icon: 'labels' }] },
                        // Which buttons a story has. These are the account's own preferences (the same ones
                        // Preferences > Stories shows), so they follow the reader to every device.
                        { label: gettext('Buttons'), icon: 'actions', switches: _.map({ email: gettext('Email'), save: gettext('Save'), train: gettext('Train'), share: gettext('Share'), related: gettext('Related'), ask_ai: gettext('Ask AI'), listen: gettext('Listen') }, function (label, key) {
                            return { pref: 'show_sideoption_' + key, label: label };
                        }) },
                        { label: gettext('Sharing'), icon: 'arrow', switches: _.map(sharing_services || {}, function (label, key) {
                            return { pref: 'story_share_' + key, label: label };
                        }) }
                    ] },
                    { title: gettext('Split layout'), layout: 'split', controls: [
                        { pref: 'story_pane_anchor', update: 'update_story_titles_pane', label: gettext('Story titles'), icon: 'pane', options: [['west', gettext('Left'), 'pane-west'], ['north', gettext('Top'), 'pane-north'], ['south', gettext('Bottom'), 'pane-south']] },
                        { pref: 'feed_view_single_story', update: 'update_single_story', label: gettext('Stories'), icon: 'stories', options: [['0', gettext('All stories'), 'stories-all'], ['1', gettext('Single story'), 'stories-single']] }
                    ] },
                    { title: gettext('Grid layout'), layout: 'grid', controls: [
                        { pref: 'grid_columns', update: 'update_grid_columns', label: gettext('Columns'), icon: 'grid', options: [['0', gettext('Auto')], ['1', '1'], ['2', '2'], ['3', '3'], ['4', '4']] },
                        { pref: 'grid_height', update: 'update_grid_height', label: gettext('Card height'), icon: 'height', options: [['xs', 'XS'], ['s', gettext('Short')], ['m', gettext('Medium')], ['l', gettext('Tall')], ['xl', 'XL']] }
                    ] }
                ]
            }
        };
        var areas = this._areas;
        // Described again once the services are known, so the Sharing row is never left empty.
        if (!sharing_services) this._areas = null;
        return areas;
    },

    // appearance_popover.js: every setting of an area as a flat list of {pref, def, values, own}.
    settings: function (area_name) {
        var area = this.areas()[area_name];
        var settings = [];
        _.each(area.groups, function (group) {
            _.each(group.controls, function (control) {
                if (control.switches) {
                    // On or off, kept as a true or false account preference; no preset touches these.
                    _.each(control.switches, function (item) {
                        settings.push({ pref: item.pref, switched: true });
                    });
                } else if (control.toggles) {
                    _.each(control.toggles, function (toggle) {
                        settings.push({ pref: area.prefix + '_' + toggle.key, key: toggle.key, def: toggle.def, values: ['on', 'off'], own: true, prefix: area.prefix });
                    });
                } else if (control.key) {
                    settings.push({ pref: area.prefix + '_' + control.key, key: control.key, def: control.def, values: _.pluck(control.options, 0), own: true, prefix: area.prefix });
                } else {
                    settings.push({ pref: control.pref, values: _.pluck(control.options, 0), reset: control.reset, update: control.update, inherit: control.inherit });
                }
            });
        });
        return settings;
    },

    value: function (setting) {
        var value = NEWSBLUR.Preferences[setting.pref];
        // Listen shows unless it was turned off, as views/story_detail_view.js draws it.
        if (setting.switched) return (setting.pref == 'show_sideoption_listen' ? value !== false : !!value) ? 'on' : 'off';
        if (setting.inherit && !value) value = NEWSBLUR.Preferences[setting.inherit];
        // Choices saved before a setting was split in two still read as they looked.
        // Weight and size were one choice: Larger was the bold, largest one.
        if (setting.pref == 'st_title' && value == 'larger') return 'bold';
        if (!value && setting.pref == 'st_size' && NEWSBLUR.Preferences.st_title == 'larger') return 'xl';
        // The preview's one Text choice became its color and size.
        var old_preview = NEWSBLUR.Preferences.st_preview;
        if (!value && setting.pref == 'st_pcolor' && _.contains(['light', 'dark'], old_preview)) return old_preview == 'light' ? 'lighter' : 'dark';
        if (!value && setting.pref == 'st_psize' && old_preview == 'small') return 's';
        // The story header's one Title choice became its size and weight.
        var old_title = { medium: ['l', 'medium'], large: ['l', 'semibold'], bold: ['l', 'bold'], heavy: ['xl', 'bold'] }[NEWSBLUR.Preferences.sd_title];
        if (!value && old_title && setting.pref == 'sd_tsize') return old_title[0];
        if (!value && old_title && setting.pref == 'sd_tweight') return old_title[1];
        // Folder names had Bold, Medium and Capitals in one row: Medium is now a weight.
        if (!value && setting.pref == 'fl_fweight' && NEWSBLUR.Preferences.fl_folders == 'quiet') return 'medium';
        if (setting.own && !_.contains(setting.values, value)) return setting.def;
        // Accounts older than the preview lengths hold true, which draws as Medium.
        if (setting.pref == 'show_content_preview' && (value === true || value === 1)) return 'medium';
        if (value === true) return 1;
        if (value === false) return 0;
        return value;
    },

    // appearance_popover.js: called by reader.js apply_story_styling. One body class per setting.
    apply: function () {
        var self = this;
        var $body = $('body');
        _.each(this.areas(), function (area, area_name) {
            _.each(self.settings(area_name), function (setting) {
                if (!setting.own) return;
                var current = self.value(setting);
                _.each(setting.values, function (value) {
                    $body.toggleClass('NB-' + setting.prefix + '-' + setting.key + '-' + value, value == current);
                });
            });
        });
        this.label_triggers();
    },

    change: function (area_name, pref, value) {
        var setting = _.find(this.settings(area_name), function (s) { return s.pref == pref; });
        if (!setting) return;
        if (setting.switched) {
            NEWSBLUR.assets.preference(pref, value == 'on');
            NEWSBLUR.reader.apply_story_styling(true);
            return;
        }
        if ((/^\d+$/).test(value)) value = parseInt(value, 10);
        if (setting.update) {
            // An older setting whose change does more than restyle (views/story_options_popover.js).
            NEWSBLUR.StoryOptionsPopover.prototype[setting.update](value);
            return;
        }
        this.pin_inherited(pref);
        this.pin_carried_over(pref);
        NEWSBLUR.assets.preference(pref, value);
        NEWSBLUR.reader.apply_story_styling(!!setting.reset);
    },

    // appearance_popover.js: the preset whose every setting matches, or null when it is custom.
    current_preset: function (area_name) {
        var self = this;
        var area = this.areas()[area_name];
        var settings = this.settings(area_name);
        return _.find(area.presets, function (preset) {
            return _.all(settings, function (setting) {
                if (setting.own) return self.value(setting) == (preset.set[setting.pref] || setting.def);
                return !(setting.pref in preset.set) || self.value(setting) == preset.set[setting.pref];
            });
        }) || null;
    },

    choose_preset: function (area_name, preset_name) {
        var area = this.areas()[area_name];
        var preset = _.find(area.presets, function (p) { return p.name == preset_name; });
        if (!preset) return;
        var reset = false;
        // Every setting the preset changes is saved in one request, so a page closed right after
        // choosing never comes back with half a preset.
        var changed = {};
        _.each(this.settings(area_name), function (setting) {
            var value;
            if (setting.own) {
                value = preset.set[setting.pref] || setting.def;
            } else if (setting.pref in preset.set) {
                value = preset.set[setting.pref];
                reset = reset || !!setting.reset;
            } else {
                return;
            }
            if (NEWSBLUR.Preferences[setting.pref] != value) changed[setting.pref] = value;
        });
        if (NEWSBLUR.Globals.is_authenticated) {
            if (!_.isEmpty(changed)) NEWSBLUR.assets.save_preferences(changed);
        } else {
            _.extend(NEWSBLUR.Preferences, changed);
        }
        NEWSBLUR.reader.apply_story_styling(reset);
    },

    // appearance_popover.js: the controls of one area, drawn into $el. Clicks are handled here, so a
    // host view (this file's popover, or views/story_options_popover.js) only has to call attach.
    attach: function ($el, area_name) {
        var self = this;
        var area = this.areas()[area_name];
        var option = function (pref, value, label, icon, extra_class) {
            var $option = $.make('div', { className: 'NB-appearance-option ' + (extra_class || ''), role: 'button', title: label || '' });
            $option.attr({ 'data-pref': pref, 'data-value': value, 'tabindex': 0, 'aria-label': label });
            if (icon) $option.append($(self.icon(icon)));
            if (label) $option.append($.make('span', label));
            // A size is written at its own size, XS smallest to XL largest (appearance_popover.css
            // .NB-appearance-size-*).
            if (/^(XS|S|M|L|XL|XXL)$/.test(label || '')) $option.addClass('NB-appearance-size NB-appearance-size-' + label.toLowerCase());
            return $option;
        };
        var row = function (label, icon, $options) {
            return $.make('div', { className: 'NB-appearance-control' }, [
                $.make('div', { className: 'NB-appearance-label' }, [$(self.icon(icon)), $.make('span', label)]),
                $options
            ]);
        };
        var $root = $.make('div', { className: 'NB-appearance NB-appearance-' + area_name });
        var preset_options = function (presets) {
            return $.make('div', { className: 'NB-appearance-options NB-appearance-presets' }, _.map(presets, function (preset) {
                return $.make('div', { className: 'NB-appearance-option NB-appearance-preset', role: 'button' }, preset.label).attr({ 'data-preset': preset.name, 'tabindex': 0 });
            }));
        };
        var $custom = $.make('span', { className: 'NB-appearance-custom' }, gettext('Custom'));
        if (area.preset_groups) {
            // Presets in families: a heading, then one row for each family under its own name. The
            // NewsBlur family leads with Standard and ends with the layouts drawn from it.
            var $families = $.make('div', { className: 'NB-appearance-preset-groups' }, [
                $.make('div', { className: 'NB-appearance-group-title' }, [$.make('span', gettext('Presets')), $custom])
            ]);
            _.each(area.preset_groups, function (group) {
                // Within a family the presets that only restyle text come first, then the ones that
                // change the layout (`layout: true`).
                var presets = _.sortBy(_.where(area.presets, { group: group[0] }), function (preset) {
                    return preset.layout ? 1 : 0;
                });
                var $family = row(group[1], 'preset', preset_options(presets));
                $families.append($family.addClass('NB-appearance-control-wraps NB-appearance-preset-group'));
            });
            $root.append($families);
        } else {
            var $presets = row(gettext('Preset'), 'preset', preset_options(area.presets));
            // "Custom" sits beside the word Preset, so it never pushes the presets onto a second line.
            $presets.find('.NB-appearance-label').append($custom);
            // The presets are the longest row by far and nothing else shares their rule, so they wrap onto a
            // second line instead of setting the menu's width (appearance_popover.css .NB-appearance-measure).
            $presets.addClass('NB-appearance-control-wraps');
            $root.append($presets);
        }
        _.each(area.groups, function (group) {
            var $group = $.make('div', { className: 'NB-appearance-group' + (group.layout ? ' NB-appearance-group-layout-' + group.layout : '') }, [
                $.make('div', { className: 'NB-appearance-group-title' }, group.title)
            ]);
            _.each(group.controls, function (control) {
                var $options = $.make('div', { className: 'NB-appearance-options' });
                if (control.switches) {
                    _.each(control.switches, function (item) {
                        var $switch = option(item.pref, 'toggle', item.label, null, 'NB-appearance-toggle NB-appearance-switch');
                        // The picture its story button has (appearance_popover.css .NB-appearance-switch-icon).
                        $switch.prepend($.make('span', { className: 'NB-appearance-switch-icon NB-appearance-switch-icon-' + item.pref }));
                        $options.append($switch);
                    });
                } else if (control.toggles) {
                    _.each(control.toggles, function (toggle) {
                        $options.append(option(area.prefix + '_' + toggle.key, 'toggle', toggle.label, toggle.icon, 'NB-appearance-toggle'));
                    });
                } else {
                    var pref = control.pref || (area.prefix + '_' + control.key);
                    _.each(control.options, function (choice) {
                        // A fourth entry marks a choice that needs a premium account.
                        var locked = choice[3] && !NEWSBLUR.Globals.is_premium;
                        var $choice = option(pref, choice[0], choice[1], choice[2], locked ? 'NB-disabled' : '');
                        // A choice drawn as a picture alone is named by its fifth entry, and shows no text.
                        if (choice[4]) $choice.attr({ 'title': choice[4], 'aria-label': choice[4] });
                        $options.append($choice);
                    });
                }
                var $row = row(control.label, control.icon, $options);
                if (control.pref) $row.addClass('NB-appearance-control-' + control.pref);
                // A row of many chips (the on and off chips, the story's six fonts) wraps inside the menu
                // instead of setting its width.
                if (control.switches || control.wraps) $row.addClass('NB-appearance-control-wraps');
                $group.append($row);
            });
            $root.append($group);
        });
        if (area.note) $root.append($.make('div', { className: 'NB-appearance-note' }).append(area.note));

        // Every choice is reached with Tab and chosen with Enter or Space.
        $root.on('keydown', '.NB-appearance-option', this.press_on_key);
        $root.on('click', '.NB-appearance-preset', function () {
            self.choose_preset(area_name, $(this).attr('data-preset'));
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-option[data-pref]', function () {
            var $option = $(this);
            if ($option.hasClass('NB-disabled')) return;
            var pref = $option.attr('data-pref');
            var value = $option.attr('data-value');
            if (value == 'toggle') value = $option.hasClass('NB-active') ? 'off' : 'on';
            self.change(area_name, pref, value);
            self.mark($root, area_name);
        });
        $el.append($root);
        this.mark($root, area_name);
        return $root;
    },

    mark: function ($root, area_name) {
        var self = this;
        var values = {};
        _.each(this.settings(area_name), function (setting) { values[setting.pref] = self.value(setting); });
        $root.find('.NB-appearance-option[data-pref]').each(function () {
            var $option = $(this);
            var value = values[$option.attr('data-pref')];
            var active = $option.hasClass('NB-appearance-toggle') ? value == 'on' : String(value) == $option.attr('data-value');
            $option.toggleClass('NB-active', active).attr('aria-pressed', active ? 'true' : 'false');
        });
        var preset = this.current_preset(area_name);
        $root.find('.NB-appearance-preset').each(function () {
            var chosen = !!preset && preset.name == $(this).attr('data-preset');
            $(this).toggleClass('NB-active', chosen).attr('aria-pressed', chosen ? 'true' : 'false');
        });
        $root.find('.NB-appearance-custom').toggleClass('NB-active', !preset);
        // The List view style only matters while the List layout is showing.
        $root.find('.NB-appearance-control-list_style').toggle(NEWSBLUR.reader.story_layout == 'list');
        // Split and Grid have their own groups, shown only in that layout.
        _.each(['split', 'grid'], function (layout) {
            $root.find('.NB-appearance-group-layout-' + layout).toggle(NEWSBLUR.reader.story_layout == layout);
        });
    },

    // appearance_popover.js: Enter or Space on a focused choice, tab or menu button acts as a click.
    press_on_key: function (e) {
        if (e.which != 13 && e.which != 32) return;
        e.preventDefault();
        // appearance_popover.js: reader.js binds Enter and Space on the document for the story pane.
        e.stopImmediatePropagation();
        $(this).trigger('click');
    },

    // appearance_popover.js: the button that opens an area's menu. It names the preset in use, so
    // what is chosen can be read without opening anything.
    make_trigger: function (area_name, options) {
        options = options || {};
        var $trigger = $.make('div', { className: 'NB-appearance-trigger NB-appearance-trigger-' + area_name + ' ' + (options.className || ''), role: 'button' });
        $trigger.attr({ 'data-area': area_name, 'tabindex': 0 });
        $trigger.on('keydown', this.press_on_key);
        this.fill_trigger($trigger);
        // Bound on the button itself: the story titles header stops clicks before they reach the document.
        $trigger.on('click', _.bind(function (e) {
            e.preventDefault();
            e.stopPropagation();
            this.open_menu($trigger);
        }, this));
        return $trigger;
    },

    fill_trigger: function ($trigger) {
        var area_name = $trigger.attr('data-area');
        var area = this.areas()[area_name];
        var preset = this.current_preset(area_name);
        var name = area.label + ': ' + (preset ? preset.label : gettext('Custom'));
        $trigger.empty().attr({ 'title': name, 'aria-label': name });
        $trigger.append($(this.icon('sliders')));
        if (!$trigger.hasClass('NB-appearance-trigger-icon')) {
            // The word Style, then the preset in use, as the taskbar's Style button reads
            // (templates/reader/feeds_skeleton.xhtml), so the buttons are plainly the same control.
            $trigger.append($.make('span', { className: 'NB-appearance-trigger-label' }, gettext('Style')));
            $trigger.append($.make('span', { className: 'NB-appearance-trigger-value' }, preset ? preset.label : gettext('Custom')));
        }
    },

    label_triggers: function () {
        var self = this;
        $('.NB-appearance-trigger').each(function () { self.fill_trigger($(this)); });
        // The taskbar's Style button (templates/reader/feeds_skeleton.xhtml) names the Story preset.
        var preset = this.current_preset('detail');
        var $style = $('.NB-taskbar-options');
        $style.find('.NB-appearance-trigger-value').remove();
        $style.append($.make('span', { className: 'NB-appearance-trigger-value' }, preset ? preset.label : gettext('Custom')));
    },

    // appearance_popover.js: how wide a menu has to be for none of its rows to wrap, measured from
    // its finished contents before it is shown, so it holds in every language. Capped to the window.
    fit_width: function ($el) {
        var $measure = $.make('div', { className: 'NB-appearance-measure' }).append($el).appendTo('body');
        // One column of names for the whole menu, as wide as its longest name, so every row's choices
        // start at the same place (appearance_popover.css .NB-appearance-label).
        $measure.addClass('NB-appearance-measure-names');
        var label_width = _.max($el.find('.NB-appearance-label').map(function () {
            return Math.ceil(this.getBoundingClientRect().width);
        }).get());
        if (label_width > 0) $el.css('--ap-label-width', (label_width + 10) + 'px');
        $measure.removeClass('NB-appearance-measure-names');
        // Room for a scrollbar when the menu is taller than the window allows.
        var width = Math.ceil($el.outerWidth()) + 18;
        $el.detach();
        $measure.remove();
        return Math.min(width, $(window).width() - 24);
    },

    // appearance_popover.js: the popover's frame takes some of the width it was given, so once it
    // is on the page it is widened by exactly what the frame took and lined up with its button again.
    settle_width: function (popover) {
        var taken = popover.options.width - popover.$el.outerWidth();
        if (taken <= 0) return;
        popover.$popover.width(popover.$popover.width() + taken);
        popover.$popover.align(popover.anchor(), popover.options.placement, popover.options.offset);
        NEWSBLUR.utils.mirror_aligned_element(popover.$popover, popover.anchor());
    },

    // appearance_popover.js: the top of every menu: its name, and across from it the three menus as
    // tabs. Choosing another closes this menu and opens that one from its own button.
    heading: function (area_name, popover) {
        var self = this;
        var tab_icons = { feeds: 'list', titles: 'list-stacked', detail: 'lede' };
        var $tabs = $.make('div', { className: 'NB-appearance-tabs' }, _.map(this.areas(), function (area, name) {
            var $tab = $.make('div', {
                className: 'NB-appearance-tab' + (name == area_name ? ' NB-active' : ''),
                role: 'button'
            }, [$(self.icon(tab_icons[name])), $.make('span', area.label)]);
            return $tab.attr({ 'data-area': name, 'tabindex': 0, 'aria-pressed': name == area_name ? 'true' : 'false' });
        }));
        $tabs.on('keydown', '.NB-appearance-tab', this.press_on_key);
        $tabs.on('click', '.NB-appearance-tab:not(.NB-active)', function () {
            var name = $(this).attr('data-area');
            // Where this menu hangs, for a menu whose own button isn't on screen.
            var here = _.pick(popover.options, 'anchor', 'placement', 'offset', 'overlay_top', 'overlay_bottom');
            popover.close(function () {
                self.open_area(name, here);
            });
        });
        return $.make('div', { className: 'NB-appearance-heading' }, [
            $.make('div', { className: 'NB-appearance-heading-title' }, this.areas()[area_name].label),
            $tabs
        ]);
    },

    // appearance_popover.js: opens an area's menu from its own button: the Feeds button in the feed
    // list's footer, the Story titles button in the story titles header, or the taskbar's Style
    // button. When that button isn't showing (the dashboard has no story titles header or taskbar,
    // and the feed list can be collapsed), the menu opens where `fallback` says, which is where the
    // menu it was reached from was hanging.
    open_area: function (area_name, fallback) {
        var buttons = { feeds: '.NB-appearance-trigger-feeds', titles: '.NB-appearance-trigger-titles', detail: '.NB-taskbar-options' };
        var $button = $(buttons[area_name]).filter(':visible').first();
        var where;
        if ($button.length) {
            where = {
                feeds: { placement: 'top -left', offset: { top: 10, left: 0 }, overlay_top: false, overlay_bottom: false },
                // "-bottom" hangs the menu from the button's top edge plus this offset. Plain "bottom"
                // (vendor/jquery.newsblur.js align) adds the menu's own height, and this menu is
                // already full when it is placed.
                titles: { placement: '-bottom right', offset: { top: $button.outerHeight() + 14, left: -140 }, overlay_top: true, overlay_bottom: false },
                detail: { placement: 'top right', offset: { top: 12, left: -64 }, overlay_top: false, overlay_bottom: true }
            }[area_name];
            where.anchor = $button;
        } else if (fallback && $(_.result(fallback, 'anchor')).filter(':visible').length) {
            where = fallback;
        } else {
            return;
        }
        if (area_name == 'detail') {
            NEWSBLUR.StoryOptionsPopover.create(where);
        } else {
            NEWSBLUR.AppearancePopover.create(_.extend({ area: area_name }, where));
        }
    },

    open_menu: function ($trigger) {
        this.open_area($trigger.attr('data-area'));
    },

    // appearance_popover.js: story titles follow the feed list's size and spacing until they have
    // their own. Before the feed list's value changes, the story titles' is written down as what
    // it was, so changing one never moves the other. Called here and by reader.js switch_density
    // and switch_feed_font_size.
    pin_inherited: function (pref) {
        _.each(this.settings('titles'), function (setting) {
            if (setting.inherit == pref && !NEWSBLUR.Preferences[setting.pref]) {
                NEWSBLUR.assets.preference(setting.pref, NEWSBLUR.Preferences[pref]);
            }
        });
    },

    // appearance_popover.js: a choice saved before its setting was split in two is read from the old
    // value (see value above). Before that old value is written over, what it stood for in the
    // other setting is written down, so changing a title's weight never changes its size.
    pin_carried_over: function (pref) {
        var prefs = NEWSBLUR.Preferences;
        if (pref == 'st_title' && prefs.st_title == 'larger' && !prefs.st_size) {
            NEWSBLUR.assets.preference('st_size', 'xl');
        }
        if (pref == 'fl_folders' && prefs.fl_folders == 'quiet' && !prefs.fl_fweight) {
            NEWSBLUR.assets.preference('fl_fweight', 'medium');
        }
    },

    initialize: function () {
        var self = this;
        // The Feeds button is in the page's own markup (templates/reader/feeds_skeleton.xhtml).
        $(document).on('keydown', '.NB-appearance-trigger-feeds', this.press_on_key);
        $(document).on('click', '.NB-appearance-trigger-feeds', function (e) {
            e.preventDefault();
            e.stopPropagation();
            self.open_menu($(this));
        });
        this.label_triggers();
    }

};

NEWSBLUR.AppearancePopover = NEWSBLUR.ReaderPopover.extend({

    className: "NB-appearance-popover",

    options: {
        'width': 470,
        'placement': '-bottom right',
        'offset': {
            top: 30,
            left: -140
        },
        'popover_class': 'NB-appearance-popover-container'
    },

    initialize: function (options) {
        this.options = _.extend({}, this.options, options);
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        this.render();
        // The button holding this menu open looks pressed, like the options pill beside it.
        this.$trigger = $(_.result(this.options, 'anchor')).filter('.NB-appearance-trigger').addClass('NB-active');
    },

    close: function () {
        if (this.$trigger) this.$trigger.removeClass('NB-active');
        NEWSBLUR.ReaderPopover.prototype.close.apply(this, arguments);
    },

    render: function () {
        this.$el.empty().append(NEWSBLUR.Appearance.heading(this.options.area, this));
        NEWSBLUR.Appearance.attach(this.$el, this.options.area);
        this.options.width = NEWSBLUR.Appearance.fit_width(this.$el);
        NEWSBLUR.ReaderPopover.prototype.render.call(this);
        NEWSBLUR.Appearance.settle_width(this);
        return this;
    }

});

$(document).ready(function () {
    NEWSBLUR.Appearance.initialize();
});
