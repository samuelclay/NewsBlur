// appearance_popover.js: the Feeds, Story titles and Style menus' appearance settings.
//
// NEWSBLUR.Appearance describes every setting once: which area it belongs to (feeds, titles,
// magazine, grid or detail), its preference, its options, and its icons. From that description it
// puts one body class per setting on the page (NB-<prefix>-<setting>-<value>, styled by
// css/reader/feed_list_options.css, css/reader/story_titles_options.css,
// css/reader/story_titles_grid.css, css/reader/story_titles_magazine.css and
// css/reader/story_detail/*.css), draws the controls, and names the preset a reader is on.
//
// titles (st_*), magazine (sm_*) and grid (sg_*) share the single "Story titles" tab and swap via
// a View switcher right at the top of the menu, so Split/List, Magazine and Grid never bleed styles
// into one another while keeping 3 top-level tabs.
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
            'bar-rail': this.shapes([[2, 2, 12, 2.2, 1], [2, 6, 12, 1.6, .8, .45], [2, 9.2, 12, 1.6, .8, .45], [2, 12.4, 7, 1.6, .8, .45]]),
            'bar-spine': this.shapes([[2, 2.5, 3, 11, 1.4], [6.6, 4, 7.4, 1.6, .8, .45], [6.6, 7.2, 7.4, 1.6, .8, .45], [6.6, 10.4, 5, 1.6, .8, .45]]),
            'bar-rule': this.shapes([[2, 2.5, 5.5, 2, 1], [2, 6.2, 12, 1.6, .8, .45], [2, 9.4, 12, 1.6, .8, .45], [2, 12.6, 8, 1.6, .8, .45]]),
            'bar-none': this.shapes([[1.6, 6.2, 3.4, 3.4, 1]].concat(rows)),
            'image-top': this.shapes([[2, 2, 12, 5.6, 1.2], [2, 9.6, 12, 1.6, .8, .45], [2, 12.4, 8, 1.6, .8, .45]]),
            'image-alt': this.shapes([[2, 2.2, 5.5, 4.6, 1], [9, 3, 5, 1.4, .7, .45], [9, 5.2, 4, 1.4, .7, .45], [8.5, 9.2, 5.5, 4.6, 1], [2, 10, 5, 1.4, .7, .45], [2, 12.2, 4, 1.4, .7, .45]]),
            magazine: this.shapes([[2, 2, 12, 4.4, 1.1], [2, 8, 5.2, 6, 1], [8.6, 8.6, 5.4, 1.6, .8, .5], [8.6, 11.4, 4, 1.6, .8, .45]]),
            width: this.shapes([[1.5, 2.5, 1.2, 11, .6, .45], [13.3, 2.5, 1.2, 11, .6, .45], [4, 4.5, 8, 7, 1.2]]),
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
            'pane-east': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="9.4" y="3.6" width="4" height="8.8" rx="1"/>'),
            'pane-north': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="3.6" width="10.8" height="3.4" rx="1"/>'),
            'pane-south': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="9" width="10.8" height="3.4" rx="1"/>'),
            stories: this.shapes([[3, 2, 10, 5, 1], [3, 9, 10, 5, 1, .5]]),
            'stories-all': this.shapes([[3, 2, 10, 5, 1], [3, 9, 10, 5, 1, .5]]),
            'stories-single': this.shapes([[3, 4, 10, 8, 1]]),
            grid: this.shapes([[2, 2, 5.2, 5.2, 1], [8.8, 2, 5.2, 5.2, 1], [2, 8.8, 5.2, 5.2, 1], [8.8, 8.8, 5.2, 5.2, 1]]),
            height: this.svg('<path d="M8 2v12M5 5l3-3 3 3M5 11l3 3 3-3" ' + line + '/>'),
            sticky: this.svg('<path d="M5.5 2.5h5l-.8 4 2.3 2v1.2H4V8.5l2.3-2zM8 9.7v4.3" ' + line + '/>'),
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
        // reader_utils.js and rtl_css.py mirror the saved sides. Name and draw the side the reader sees.
        var rtl = NEWSBLUR.utils.is_rtl();
        var start = rtl ? 'right' : 'left';
        var end = rtl ? 'left' : 'right';
        var start_label = rtl ? gettext('Right') : gettext('Left');
        var end_label = rtl ? gettext('Left') : gettext('Right');
        var alignments = [
            ['left', start_label, 'position-' + start],
            ['center', gettext('Center'), 'position-center'],
            ['right', end_label, 'position-' + end]
        ];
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
            front: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps', sd_gweight: 'bold' },
            cover: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author' },
            tinted: { sd_tsize: 'l', sd_tags: 'outline' },
            poster: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author' },
            gazette: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps', sd_gweight: 'bold' },
            ledger: { sd_tsize: 's', sd_msize: 's', sd_tags: 'hash', sd_tagsat: 'inline' },
            margin: { sd_tsize: 'l', sd_tweight: 'bold', sd_msize: 's', sd_tags: 'caps', sd_gweight: 'bold' },
            section: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'link' },
            card: {},
            terminal: { sd_tweight: 'medium', sd_msize: 's', sd_tags: 'hash' },
            spine: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline' },
            byline: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline' },
            dateline: { sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'hash' },
            quiet: { sd_tsize: 'xl', sd_tweight: 'regular', sd_tcolor: 'dark', sd_msize: 's', sd_mcolor: 'lighter', sd_showtags: 'off' },
            band: { sd_tsize: 'l', sd_meta: 'author' },
            longform: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'caps', sd_gweight: 'bold' },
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
                    { title: gettext('Story row'), key: 'row', controls: [
                        { key: 'row', def: 'standard', label: gettext('Layout'), icon: 'list-stacked', wraps: true, options: title_rows }
                    ] },
                    // The title's own size beside the rest of the row; the Text group's Size scales the whole row.
                    { title: gettext('Title'), controls: text_controls(['size', 'color', 'title'], ['m', 'black', 'semibold']) },
                    { title: gettext('Byline'), controls: [
                        { key: 'place', def: 'below', label: gettext('Position'), icon: 'place', options: [['below', gettext('Below preview'), 'place-below'], ['between', gettext('Under title'), 'place-between'], ['above', gettext('Above title'), 'place-above']] },
                        { key: 'meta', def: 'site', label: gettext('Style'), icon: 'byline', options: [['site', gettext('Site in bold')], ['quiet', gettext('Plain')], ['time', rtl ? gettext('Time on left') : gettext('Time on right')], ['caps', gettext('Capitals')]] },
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'site', def: 'on', label: gettext('Site'), icon: 'favicon' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Time'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread mark'), icon: 'dot' }
                        ] }
                    ].concat(text_controls(['msize', 'mcolor', 'mweight'], ['m', 'light', 'regular'])) },
                    { title: gettext('Preview'), key: 'preview', controls: [
                        { pref: 'show_content_preview', reset: true, label: gettext('Length'), icon: 'preview', options: [['title', gettext('None'), 'lines-0'], ['small', gettext('Short'), 'lines-1'], ['medium', gettext('Medium'), 'lines-2'], ['large', gettext('Long'), 'lines-3']] }
                    ].concat(text_controls(['psize', 'pcolor', 'pweight'], ['s', 'gray', 'regular'])) },
                    { title: gettext('Image'), controls: [
                        { pref: 'image_preview', reset: true, label: gettext('Placement'), icon: 'image', options: [
                            ['none', gettext('None'), 'image-none'],
                            ['small-left', '', 'image-small-' + start, false, rtl ? gettext('Small, right') : gettext('Small left')],
                            ['large-left', '', 'image-large-' + start, false, rtl ? gettext('Large, right') : gettext('Large left')],
                            ['large-right', '', 'image-large-' + end, false, rtl ? gettext('Large, left') : gettext('Large right')],
                            ['small-right', '', 'image-small-' + end, false, rtl ? gettext('Small, left') : gettext('Small right')]
                        ] },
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
            // appearance_popover.js: independent Magazine style settings (sm_*), drawn by
            // css/reader/story_titles_magazine.css. sm_column stays intact when switching presets.
            magazine: {
                label: gettext('Story titles'),
                prefix: 'sm',
                tab: 'titles',
                presets: [
                    { name: 'standard', label: gettext('Standard'), group: 'newsblur', set: { sm_layout: 'standard' } },
                    { name: 'lead', label: gettext('Lead + Stream'), group: 'newsblur', set: { sm_layout: 'lead', sm_image: 'left' } },
                    { name: 'alternating', label: gettext('Alternating'), group: 'newsblur', set: { sm_layout: 'alternating', sm_image: 'alt', sm_bar: 'rule' } },
                    { name: 'showcase', label: gettext('Showcase'), group: 'plain', set: { sm_layout: 'showcase', sm_image: 'top', sm_bar: 'none', sm_size: 'l' } },
                    { name: 'quiet', label: gettext('Quiet Essay'), group: 'plain', set: { sm_layout: 'quiet', sm_bar: 'none', sm_title: 'medium', sm_pcolor: 'light', sm_mcolor: 'lighter', sm_dot: 'off', sm_tag: 'off', sm_read: 'weight' } },
                    { name: 'digest', label: gettext('Digest Stack'), group: 'plain', set: { sm_layout: 'digest', sm_bar: 'none' } },
                    { name: 'broadsheet', label: gettext('Broadsheet'), group: 'print', set: { sm_layout: 'broadsheet', sm_image: 'top', sm_bar: 'none', sm_size: 'l' } },
                    { name: 'review', label: gettext('Literary Review'), group: 'print', set: { sm_layout: 'review', sm_image: 'top', sm_bar: 'none', sm_title: 'regular', sm_size: 'l', sm_dot: 'off' } },
                    { name: 'sunday', label: gettext('Sunday Supplement'), group: 'print', set: { sm_layout: 'sunday', sm_image: 'alt', sm_bar: 'rule', sm_size: 'l', sm_tag: 'off' } },
                    { name: 'index', label: gettext('Editorial Index'), group: 'print', set: { sm_layout: 'index', sm_bar: 'none' } },
                    { name: 'masthead', label: gettext('Masthead'), group: 'color', set: { sm_layout: 'masthead', sm_bar: 'rule', sm_size: 'l' } },
                    { name: 'tinted', label: gettext('Tinted Spread'), group: 'color', set: { sm_layout: 'tinted', sm_bar: 'none', sm_tag: 'off' } },
                    { name: 'pullcard', label: gettext('Color Pull-Card'), group: 'color', set: { sm_layout: 'pullcard', sm_bar: 'spine', sm_tag: 'off' } },
                    { name: 'cover', label: gettext('Cover Story'), group: 'picture', set: { sm_layout: 'cover', sm_image: 'top', sm_bar: 'none', sm_size: 'l', sm_preview: 'medium' } },
                    { name: 'mosaic', label: gettext('Flipboard Mosaic'), group: 'picture', set: { sm_layout: 'mosaic', sm_image: 'top', sm_bar: 'none', sm_preview: 'medium' } },
                    { name: 'overlap', label: gettext('Overlapping Card'), group: 'picture', set: { sm_layout: 'overlap', sm_image: 'top', sm_bar: 'none', sm_size: 'l' } }
                ],
                preset_groups: story_preset_groups,
                groups: [
                    { title: gettext('Magazine layout'), controls: [
                        { key: 'layout', def: 'standard', label: gettext('Layout'), icon: 'magazine', wraps: true, options: [
                            ['standard', gettext('Standard')], ['lead', gettext('Lead + Stream')], ['alternating', gettext('Alternating')],
                            ['showcase', gettext('Showcase')], ['quiet', gettext('Quiet Essay')], ['digest', gettext('Digest Stack')],
                            ['broadsheet', gettext('Broadsheet')], ['review', gettext('Literary Review')], ['sunday', gettext('Sunday Supplement')],
                            ['index', gettext('Editorial Index')], ['masthead', gettext('Masthead')], ['tinted', gettext('Tinted Spread')],
                            ['pullcard', gettext('Color Pull-Card')], ['cover', gettext('Cover Story')], ['mosaic', gettext('Flipboard Mosaic')],
                            ['overlap', gettext('Overlapping Card')]
                        ] },
                        { key: 'column', def: 'center', keep_on_preset: true, label: gettext('Column'), icon: 'position', options: alignments.concat([['wide', gettext('Wide'), 'position-stretch']]) },
                        { key: 'image', def: 'right', label: gettext('Image'), icon: 'image', options: [
                            ['none', gettext('None'), 'image-none'], ['top', gettext('Top'), 'image-top'],
                            ['left', start_label, 'image-large-' + start], ['right', end_label, 'image-large-' + end],
                            ['alt', gettext('Alternating'), 'image-alt']
                        ] },
                        { key: 'bar', def: 'inset', label: gettext('Site color'), icon: 'bar', options: [
                            ['inset', gettext('Inset'), 'bar-inset'], ['rule', gettext('Rule'), 'bar-rule'],
                            ['spine', gettext('Spine'), 'bar-spine'], ['none', gettext('None'), 'bar-none']
                        ] },
                        { key: 'spacing', def: 'comfortable', label: gettext('Spacing'), icon: 'density', options: [
                            ['compact', gettext('Compact'), 'density-compact'], ['comfortable', gettext('Comfortable'), 'density-comfortable']
                        ] }
                    ] },
                    { title: gettext('Title'), controls: text_controls(['size', 'color', 'title'], ['m', 'black', 'bold']) },
                    { title: gettext('Byline'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'site', def: 'on', label: gettext('Site'), icon: 'favicon' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Time'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread mark'), icon: 'dot' },
                            { key: 'tag', def: 'on', label: gettext('Tag'), icon: 'tags' }
                        ] },
                        { key: 'msize', def: 'm', label: gettext('Size'), icon: 'size', options: sizes },
                        { key: 'mcolor', def: 'light', label: gettext('Color'), icon: 'color', options: tones }
                    ] },
                    { title: gettext('Preview'), controls: [
                        { key: 'preview', def: 'large', label: gettext('Length'), icon: 'preview', options: [
                            ['title', gettext('None'), 'lines-0'], ['small', gettext('Short'), 'lines-1'],
                            ['medium', gettext('Medium'), 'lines-2'], ['large', gettext('Long'), 'lines-3']
                        ] },
                        { key: 'psize', def: 'm', label: gettext('Size'), icon: 'size', options: sizes },
                        { key: 'pcolor', def: 'dark', label: gettext('Color'), icon: 'color', options: tones }
                    ] },
                    { title: gettext('Row'), controls: [
                        { key: 'read', def: 'fade', label: gettext('Read stories'), icon: 'read', options: [
                            ['weight', gettext('Regular weight'), 'read-weight'], ['soft', gettext('Lightly'), 'read-soft'],
                            ['fade', gettext('Faded'), 'read-fade'], ['dim', gettext('Dimmer'), 'read-dim'],
                            ['ghost', gettext('Faintest'), 'read-ghost']
                        ] }
                    ] },
                    { title: gettext('Text'), controls: [feed_font] }
                ]
            },
            // appearance_popover.js: independent Grid style settings (sg_*), drawn by
            // css/reader/story_titles_grid.css. sg_cols and sg_height stay intact when switching presets.
            grid: {
                label: gettext('Story titles'),
                prefix: 'sg',
                tab: 'titles',
                presets: [
                    { name: 'standard', label: gettext('Standard'), group: 'newsblur', set: { sg_card: 'standard' } },
                    { name: 'top_rail', label: gettext('Top Rail'), group: 'newsblur', set: { sg_card: 'top_rail', sg_bar: 'rail', sg_aspect: '16x9', sg_title: 'bold', sg_tag: 'on' } },
                    { name: 'compact', label: gettext('Compact'), group: 'newsblur', set: { sg_card: 'compact', sg_bar: 'none', sg_aspect: '16x9', sg_size: 's', sg_preview: 'small', sg_author: 'off', sg_spacing: 'compact' } },
                    { name: 'framed', label: gettext('Framed'), group: 'plain', set: { sg_card: 'framed', sg_bar: 'none', sg_pcolor: 'light' } },
                    { name: 'borderless', label: gettext('Borderless'), group: 'plain', set: { sg_card: 'borderless', sg_bar: 'none', sg_author: 'off', sg_pcolor: 'light' } },
                    { name: 'bento', label: gettext('Bento Tile'), group: 'plain', set: { sg_card: 'bento', sg_bar: 'none', sg_aspect: 'square', sg_preview: 'large' } },
                    { name: 'gazette', label: gettext('Gazette'), group: 'print', set: { sg_card: 'gazette', sg_bar: 'none', sg_title: 'bold', sg_size: 'l', sg_tag: 'on' } },
                    { name: 'folio', label: gettext('Folio'), group: 'print', set: { sg_card: 'folio', sg_bar: 'none', sg_title: 'bold', sg_aspect: '4x3', sg_author: 'off', sg_tag: 'on' } },
                    { name: 'ledger', label: gettext('Ledger'), group: 'print', set: { sg_card: 'ledger', sg_bar: 'none', sg_aspect: '16x9', sg_author: 'off' } },
                    { name: 'terminal', label: gettext('Terminal'), group: 'print', set: { sg_card: 'terminal', sg_bar: 'none', sg_aspect: '16x9', sg_size: 's', sg_pcolor: 'light', sg_tag: 'on' } },
                    { name: 'tinted', label: gettext('Tinted'), group: 'color', set: { sg_card: 'tinted', sg_bar: 'none', sg_tag: 'on' } },
                    { name: 'spine', label: gettext('Spine'), group: 'color', set: { sg_card: 'spine', sg_bar: 'spine', sg_aspect: '16x9' } },
                    { name: 'poster', label: gettext('Poster Block'), group: 'color', set: { sg_card: 'poster', sg_bar: 'none', sg_title: 'bold', sg_aspect: '16x9', sg_author: 'off' } },
                    { name: 'cover', label: gettext('Cover'), group: 'picture', set: { sg_card: 'cover', sg_bar: 'none', sg_title: 'bold', sg_size: 'l', sg_preview: 'title' } },
                    { name: 'glass', label: gettext('Split Glass'), group: 'picture', set: { sg_card: 'glass', sg_bar: 'none', sg_title: 'bold', sg_preview: 'small', sg_author: 'off' } },
                    { name: 'gallery', label: gettext('Gallery Mat'), group: 'picture', set: { sg_card: 'gallery', sg_bar: 'none', sg_aspect: '4x3', sg_preview: 'title', sg_author: 'off' } }
                ],
                preset_groups: story_preset_groups,
                groups: [
                    { title: gettext('Grid layout'), controls: [
                        { key: 'cols', def: 'auto', keep_on_preset: true, label: gettext('Columns'), icon: 'grid', options: [
                            ['auto', gettext('Auto')], ['1', '1'], ['2', '2'], ['3', '3'], ['4', '4']
                        ] },
                        { key: 'height', def: 'auto', keep_on_preset: true, label: gettext('Card height'), icon: 'height', options: [
                            ['auto', gettext('Auto')], ['short', gettext('Short')], ['medium', gettext('Medium')], ['tall', gettext('Tall')]
                        ] }
                    ] },
                    { title: gettext('Grid card'), controls: [
                        { key: 'card', def: 'standard', label: gettext('Style'), icon: 'grid', wraps: true, options: [
                            ['standard', gettext('Standard')], ['top_rail', gettext('Top Rail')], ['compact', gettext('Compact')],
                            ['framed', gettext('Framed')], ['borderless', gettext('Borderless')], ['bento', gettext('Bento Tile')],
                            ['gazette', gettext('Gazette')], ['folio', gettext('Folio')], ['ledger', gettext('Ledger')],
                            ['terminal', gettext('Terminal')], ['tinted', gettext('Tinted')], ['spine', gettext('Spine')],
                            ['poster', gettext('Poster Block')], ['cover', gettext('Cover')], ['glass', gettext('Split Glass')],
                            ['gallery', gettext('Gallery Mat')]
                        ] },
                        { key: 'aspect', def: '16x10', label: gettext('Image aspect'), icon: 'image', options: [
                            ['none', gettext('None'), 'image-none'], ['16x9', '16:9'], ['16x10', '16:10'],
                            ['4x3', '4:3'], ['square', gettext('Square')]
                        ] },
                        { key: 'bar', def: 'inset', label: gettext('Site color'), icon: 'bar', options: [
                            ['inset', gettext('Inset'), 'bar-inset'], ['rail', gettext('Rail'), 'bar-rail'],
                            ['spine', gettext('Spine'), 'bar-spine'], ['none', gettext('None'), 'bar-none']
                        ] },
                        { key: 'spacing', def: 'comfortable', label: gettext('Spacing'), icon: 'density', options: [
                            ['compact', gettext('Compact'), 'density-compact'], ['comfortable', gettext('Comfortable'), 'density-comfortable']
                        ] }
                    ] },
                    { title: gettext('Title'), controls: text_controls(['size', 'color', 'title'], ['m', 'black', 'semibold']) },
                    { title: gettext('Byline'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'site', def: 'on', label: gettext('Site'), icon: 'favicon' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Time'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread mark'), icon: 'dot' },
                            { key: 'tag', def: 'off', label: gettext('Tag'), icon: 'tags' }
                        ] },
                        { key: 'msize', def: 'm', label: gettext('Size'), icon: 'size', options: sizes },
                        { key: 'mcolor', def: 'light', label: gettext('Color'), icon: 'color', options: tones }
                    ] },
                    { title: gettext('Preview'), controls: [
                        { key: 'preview', def: 'medium', label: gettext('Length'), icon: 'preview', options: [
                            ['title', gettext('None'), 'lines-0'], ['small', gettext('Short'), 'lines-1'],
                            ['medium', gettext('Medium'), 'lines-2'], ['large', gettext('Long'), 'lines-3']
                        ] },
                        { key: 'psize', def: 's', label: gettext('Size'), icon: 'size', options: sizes },
                        { key: 'pcolor', def: 'gray', label: gettext('Color'), icon: 'color', options: tones }
                    ] },
                    { title: gettext('Card'), controls: [
                        { key: 'read', def: 'fade', label: gettext('Read stories'), icon: 'read', options: [
                            ['weight', gettext('Regular weight'), 'read-weight'], ['soft', gettext('Lightly'), 'read-soft'],
                            ['fade', gettext('Faded'), 'read-fade'], ['dim', gettext('Dimmer'), 'read-dim'],
                            ['ghost', gettext('Faintest'), 'read-ghost']
                        ] }
                    ] },
                    { title: gettext('Text'), controls: [feed_font] }
                ]
            },
            detail: {
                label: gettext('Story'),
                prefix: 'sd',
                presets: [
                    { name: 'standard', label: gettext('Standard'), group: 'newsblur', set: {} }
                ].concat(header_presets, [
                    { name: 'bold', label: gettext('Bold'), group: 'newsblur', set: { sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'hash', sd_actionsize: 'regular', sd_actionrest: 'full' } },
                    { name: 'magazine', label: gettext('Magazine'), group: 'newsblur', set: { sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps', sd_gweight: 'bold', sd_lede: 'on', sd_actions: 'pill', sd_actionsize: 'regular', sd_actionrest: 'faded' } },
                    { name: 'minimal', label: gettext('Minimal'), group: 'newsblur', set: { sd_tsize: 'l', sd_tweight: 'medium', sd_showtags: 'off', sd_actions: 'pill', sd_labels: 'off' } }
                ]),
                preset_groups: story_preset_groups,
                note: this.premium_note(),
                groups: [
                    { title: gettext('Header'), controls: [
                        { key: 'header', def: 'standard', label: gettext('Layout'), icon: 'title', wraps: true, options: headers },
                        // appearance_popover.js: Standard and Band draw the feed title bar; keep_on_preset preserves the reader's choice across presets.
                        { label: gettext('Feed bar'), icon: 'sticky', toggles: [{ key: 'sticky', def: 'on', label: gettext('Sticky'), icon: 'sticky', keep_on_preset: true }] }
                    ] },
                    { title: gettext('Story text'), controls: [
                        { pref: 'story_styling', update: 'update_font_family', label: gettext('Font'), icon: 'font', wraps: true, options: [['sans-serif', 'Helvetica'], ['serif', 'Palatino'], ['gotham', 'Gotham Narrow', null, true], ['sentinel', 'Sentinel', null, true], ['whitney', 'Whitney', null, true], ['chronicle', 'Chronicle', null, true]] },
                        { pref: 'story_size', update: 'update_story_font_size', label: gettext('Size'), icon: 'size', options: sizes },
                        { pref: 'story_line_spacing', update: 'update_line_spacing', label: gettext('Line spacing'), icon: 'leading', options: [['xs', '', 'leading-xs', false, gettext('Extra small')], ['s', '', 'leading-s', false, gettext('Small')], ['m', '', 'leading-m', false, gettext('Medium')], ['l', '', 'leading-l', false, gettext('Large')], ['xl', '', 'leading-xl', false, gettext('Extra large')]] },
                        { pref: 'story_position', update: 'update_story_position', label: gettext('Position'), icon: 'position', options: [['stretch', gettext('Full width'), 'position-stretch']].concat(alignments) },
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
                    ].concat(text_controls(['msize', 'mcolor', 'mweight'], ['m', 'light', 'regular']), [
                        { key: 'related', def: 'hover', label: gettext('Matching stories'), icon: 'search', options: [['hover', gettext('On hover'), 'search'], ['always', gettext('Always'), 'search'], ['arrow', gettext('Arrow'), 'arrow']] }
                    ]) },
                    { title: gettext('Tags'), key: 'tags', controls: [
                        { key: 'tags', def: 'pill', label: gettext('Style'), icon: 'tags', options: [['pill', gettext('Filled')], ['outline', gettext('Outlined')], ['hash', gettext('#tags')], ['caps', gettext('Capitals')], ['link', gettext('Links')]] },
                        { key: 'tagsat', def: 'line', label: gettext('Position'), icon: 'tagsat', options: [['line', gettext('Own line'), 'tagsat-line'], ['inline', gettext('After byline'), 'tagsat-inline']] }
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
                        { pref: 'story_pane_anchor', update: 'update_story_titles_pane', label: gettext('Story titles'), icon: 'pane', options: [['west', start_label, rtl ? 'pane-east' : 'pane-west'], ['north', gettext('Top'), 'pane-north'], ['south', gettext('Bottom'), 'pane-south']] },
                        { pref: 'feed_view_single_story', update: 'update_single_story', label: gettext('Stories'), icon: 'stories', options: [['0', gettext('All stories'), 'stories-all'], ['1', gettext('Single story'), 'stories-single']] }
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
                        settings.push({ pref: area.prefix + '_' + toggle.key, key: toggle.key, def: toggle.def, values: ['on', 'off'], own: true, prefix: area.prefix, keep_on_preset: !!(toggle.keep_on_preset || control.keep_on_preset) });
                    });
                } else if (control.key) {
                    settings.push({ pref: area.prefix + '_' + control.key, key: control.key, def: control.def, values: _.pluck(control.options, 0), own: true, prefix: area.prefix, keep_on_preset: !!control.keep_on_preset });
                } else {
                    settings.push({ pref: control.pref, values: _.pluck(control.options, 0), reset: control.reset, update: control.update, inherit: control.inherit });
                }
            });
        });
        return settings;
    },

    // appearance_popover.js: map a feed layout name to the Story titles sub-area that styles it.
    area_for_layout: function (layout) {
        if (layout == 'grid') return 'grid';
        if (layout == 'magazine') return 'magazine';
        return 'titles';
    },

    active_titles_area: function () {
        var layout = NEWSBLUR.reader && NEWSBLUR.reader.story_layout;
        return this.area_for_layout(layout);
    },

    is_titles_area: function (area_name) {
        return area_name == 'titles' || area_name == 'magazine' || area_name == 'grid';
    },

    // appearance_popover.js: which area the bottom taskbar Style button displays and opens.
    // Split/Full and inline-expanded stories target Story (detail); collapsed List/Magazine/Grid
    // views target their own independent titles area.
    taskbar_area: function () {
        var reader = NEWSBLUR.reader;
        var layout = reader && reader.story_layout;
        if (!_.contains(['list', 'magazine', 'grid'], layout)) return 'detail';
        var active_story = reader && reader.active_story;
        var title_view = active_story && active_story.get && active_story.get('selected') && active_story.story_title_view;
        if (title_view && (title_view.story_detail || title_view.text_view)) {
            return 'detail';
        }
        return this.area_for_layout(layout);
    },

    value: function (setting) {
        var value = NEWSBLUR.Preferences[setting.pref];
        // Listen shows unless it was turned off, as views/story_detail_view.js draws it.
        if (setting.switched) return (setting.pref == 'show_sideoption_listen' ? value !== false : !!value) ? 'on' : 'off';
        if (setting.inherit && !value) value = NEWSBLUR.Preferences[setting.inherit];
        // Legacy fallback for Grid columns when sg_cols has not been saved yet.
        if (setting.pref == 'sg_cols') {
            if (value === undefined || value === null || value === '') {
                var legacy_cols = NEWSBLUR.Preferences.grid_columns;
                if (legacy_cols !== undefined && legacy_cols !== null && legacy_cols !== '') {
                    var cols_str = String(legacy_cols);
                    value = cols_str == '0' ? 'auto' : cols_str;
                }
            } else {
                value = String(value);
            }
        }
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
        // story_title_view.js treats old boolean preview preferences as Medium or None.
        if (setting.pref == 'show_content_preview') {
            if (value === true || value === 1) return 'medium';
            if (!value) return 'title';
        }
        if (setting.pref == 'image_preview' && !value) return 'none';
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
            // story_detail_view.js keeps the open article and editors in place in every layout.
            $('.NB-feed-story').each(function () {
                if (this.nb_story_detail_view) this.nb_story_detail_view.refresh_sideoptions();
            });
            return;
        }
        if (!setting.own && (/^\d+$/).test(value)) value = parseInt(value, 10);
        if (setting.update) {
            // An older setting whose change does more than restyle (views/story_options_popover.js).
            NEWSBLUR.StoryOptionsPopover.prototype[setting.update](value);
            return;
        }
        this.pin_inherited(pref);
        this.pin_carried_over(pref);
        if (pref == 'fl_list') {
            this.choose_feed_layout(value);
        } else {
            NEWSBLUR.assets.preference(pref, value);
        }
        NEWSBLUR.reader.apply_story_styling(!!setting.reset);
    },

    // The named indicator is part of the layout (feed_list_layouts.css). Readers
    // can still override it afterwards without resetting their other choices.
    choose_feed_layout: function (layout) {
        var prefs = NEWSBLUR.Preferences;
        if (prefs.fl_list == layout) return;
        var changed = { fl_list: layout };
        var caption = prefs.fl_list == 'large' && prefs.fl_counts == 'hidden';
        var needs_count = (layout == 'ledger' || layout == 'tintcounts') && prefs.fl_counts == 'hidden';
        if (layout == 'dots' || layout == 'large' || caption || needs_count) {
            var preset = _.find(this.areas().feeds.presets, function (p) { return p.name == layout; });
            changed.fl_counts = preset.set.fl_counts || 'square';
        }
        if (layout == 'colordots') changed.fl_favicons = 'on';
        this.save_changes(changed);
    },

    // appearance_popover.js: the preset whose every setting matches, or null when it is custom.
    current_preset: function (area_name) {
        var self = this;
        var area = this.areas()[area_name];
        var settings = this.settings(area_name);
        return _.find(area.presets, function (preset) {
            return _.all(settings, function (setting) {
                if (setting.keep_on_preset) return true;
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
            if (setting.keep_on_preset) return;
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
        this.save_changes(changed);
        NEWSBLUR.reader.apply_story_styling(reset);
    },

    save_changes: function (changed) {
        if (NEWSBLUR.Globals.is_authenticated) {
            if (!_.isEmpty(changed)) NEWSBLUR.assets.save_preferences(changed);
        } else {
            _.extend(NEWSBLUR.Preferences, changed);
        }
    },

    // appearance_popover.js: display name and CSS mask icon class for each desktop story layout
    // (backed by media/img/icons/nouns/layout-*.svg in appearance_popover.css).
    layout_meta: function (layout) {
        var map = {
            full: { key: 'full', label: gettext('Full'), icon_class: 'NB-appearance-layout-icon-full' },
            split: { key: 'split', label: gettext('Split'), icon_class: 'NB-appearance-layout-icon-split' },
            list: { key: 'list', label: gettext('List'), icon_class: 'NB-appearance-layout-icon-list' },
            magazine: { key: 'magazine', label: gettext('Magazine'), icon_class: 'NB-appearance-layout-icon-magazine' },
            grid: { key: 'grid', label: gettext('Grid'), icon_class: 'NB-appearance-layout-icon-grid' }
        };
        return map[layout] || map.split;
    },

    // appearance_popover.js: whether active_feed is a single feed, a named folder, or another view.
    layout_scope_caption: function (feed_id) {
        var id = String(feed_id || '');
        if (/^river:(?!$|all$|infrequent$|global$|blurblogs$)/.test(id)) {
            return gettext('Saved for this folder');
        }
        if (/^\d+$/.test(id) || /^social:\d+$/.test(id)) {
            return gettext('Saved for this feed');
        }
        return gettext('Saved for this view');
    },

    // appearance_popover.js: segmented View switcher placed at the top of Story titles (and Story
    // on desktop web) so readers can flip the active feed/folder live between Full, Split, List,
    // Magazine and Grid, revert per-feed/folder overrides, or jump to Preferences > Default layout.
    make_view_switcher: function (area_name, popover) {
        var self = this;
        var is_mobile = $('body').hasClass('NB-mobile');
        var views = is_mobile ? [
            ['list', gettext('List'), 'list-stacked'],
            ['magazine', gettext('Magazine'), 'magazine'],
            ['grid', gettext('Grid'), 'grid']
        ] : [
            ['full', gettext('Full')],
            ['split', gettext('Split')],
            ['list', gettext('List')],
            ['magazine', gettext('Magazine')],
            ['grid', gettext('Grid')]
        ];
        var current_layout = (popover && popover.view_layout) || (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) || 'split';
        var active_view = is_mobile ?
            (area_name == 'grid' ? 'grid' : area_name == 'magazine' ? 'magazine' : 'list') :
            (_.contains(['full', 'split', 'list', 'magazine', 'grid'], current_layout) ? current_layout : 'split');
        var $options = $.make('div', { className: 'NB-appearance-view-segments' }, _.map(views, function (view) {
            var chosen = view[0] == active_view;
            var icon_el = is_mobile ?
                $(self.icon(view[2])) :
                $.make('span', { className: 'NB-appearance-layout-icon NB-appearance-layout-icon-' + view[0], 'aria-hidden': 'true' });
            var $btn = $.make('div', {
                className: 'NB-appearance-view-option' + (chosen ? ' NB-active' : ''),
                role: 'button'
            }, [icon_el, $.make('span', view[1])]);
            return $btn.attr({
                'data-view': view[0],
                'tabindex': 0,
                'aria-pressed': chosen ? 'true' : 'false'
            });
        }));
        var $row = $.make('div', { className: 'NB-appearance-view-row' }, [
            $.make('div', { className: 'NB-appearance-view-label' }, gettext('View')),
            $options
        ]);
        var children = [$row];
        var active_feed = NEWSBLUR.reader && NEWSBLUR.reader.active_feed;
        if (!is_mobile && active_feed) {
            var default_layout = NEWSBLUR.Preferences['story_layout'] || 'split';
            var default_label = this.layout_meta(default_layout).label;
            var has_override = !!(NEWSBLUR.assets && NEWSBLUR.assets.has_layout_override && NEWSBLUR.assets.has_layout_override(active_feed));
            var $scope;
            if (has_override) {
                var revert_title = interpolate(gettext('Revert to default (%(layout)s)'), { layout: default_label }, true);
                var $reset = $.make('button', {
                    type: 'button',
                    className: 'NB-appearance-view-reset',
                    title: revert_title
                }, '\u00d7').attr('aria-label', revert_title);
                $scope = $.make('span', { className: 'NB-appearance-view-scope NB-appearance-view-override' }, [
                    $.make('span', this.layout_scope_caption(active_feed)),
                    $reset
                ]);
            } else {
                $scope = $.make('span', { className: 'NB-appearance-view-scope' },
                    interpolate(gettext('Using default (%(layout)s)'), { layout: default_label }, true));
            }
            var $prefs_link = $.make('span', {
                className: 'NB-appearance-view-default-link',
                role: 'button',
                tabindex: 0
            }, gettext('Default layout'));
            children.push($.make('div', { className: 'NB-appearance-view-meta' }, [$scope, $prefs_link]));
        }
        var $switcher = $.make('div', { className: 'NB-appearance-view-switcher' }, children);
        var apply_layout_choice = function (target_layout, skip_save) {
            // Both this view and story_options_popover.js rebuild the switcher on a layout change.
            var focused = document.activeElement;
            var focus_view = focused && $switcher[0].contains(focused) && focused.matches(':focus-visible');
            var target_area = target_layout == 'full' ? 'detail' :
                (target_layout == 'split' && area_name == 'detail') ? 'detail' :
                self.area_for_layout(target_layout);
            self._switching_from_popover = true;
            try {
                if (NEWSBLUR.reader && NEWSBLUR.reader.active_feed) {
                    if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active()) {
                        if (target_layout == 'list') {
                            var current_phone = NEWSBLUR.app.mobile.layout();
                            if (current_phone == 'grid' || current_phone == 'magazine') {
                                NEWSBLUR.app.mobile.set_layout('list');
                            }
                        } else {
                            NEWSBLUR.app.mobile.set_layout(target_layout);
                        }
                    } else {
                        NEWSBLUR.reader.switch_story_layout(target_layout, false, { skip_save: !!skip_save });
                    }
                }
            } finally {
                self._switching_from_popover = false;
            }
            self.label_triggers();
            if (popover && popover.switch_area) {
                popover.switch_area(target_area, target_layout, focus_view);
            }
        };
        $switcher.on('keydown', '.NB-appearance-view-option, .NB-appearance-view-reset, .NB-appearance-view-default-link', this.press_on_key);
        $switcher.on('click', '.NB-appearance-view-option', function (e) {
            e.preventDefault();
            // Prevent jquery.autohide from reading a detached option as an outside click.
            e.stopPropagation();
            apply_layout_choice($(this).attr('data-view'), false);
        });
        $switcher.on('click', '.NB-appearance-view-reset', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var feed_id = NEWSBLUR.reader && NEWSBLUR.reader.active_feed;
            if (!feed_id) return;
            var fallback_layout = NEWSBLUR.Preferences['story_layout'] || 'split';
            if (NEWSBLUR.assets && NEWSBLUR.assets.clear_view_settings) {
                NEWSBLUR.assets.clear_view_settings('layout', null, feed_id);
            }
            apply_layout_choice(fallback_layout, true);
        });
        $switcher.on('click', '.NB-appearance-view-default-link', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var open_prefs = function () {
                if (NEWSBLUR.reader && NEWSBLUR.reader.open_preferences_modal) {
                    NEWSBLUR.reader.open_preferences_modal({ tab: 'feeds', scroll_to: 'layout' });
                }
            };
            if (popover && popover.close) {
                popover.close(open_prefs);
            } else {
                open_prefs();
            }
        });
        return $switcher;
    },

    // appearance_popover.js: the controls of one area, drawn into $el. Clicks are handled here, so a
    // host view (this file's popover, or views/story_options_popover.js) only has to call attach.
    attach: function ($el, area_name, popover) {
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
        var is_mobile = $('body').hasClass('NB-mobile');
        if (this.is_titles_area(area_name) || (area_name == 'detail' && !is_mobile)) {
            $root.append(this.make_view_switcher(area_name, popover));
        }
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
            if (group.key) $group.addClass('NB-appearance-group-' + group.key);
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
                    // A fixed-size slot can still be turned off. Keep a real value behind On
                    // to restore the reader's last choice (appearance_popover.js mark).
                    if (_.contains(['image_preview', 'sg_aspect', 'sm_image', 'show_content_preview'], pref)) {
                        var enabled = control.def || (pref == 'show_content_preview' ? 'medium' : 'large-right');
                        $options.append(option(pref, 'show', gettext('On')).attr('data-enabled-value', enabled));
                    }
                }
                var $row = row(control.label, control.icon, $options);
                if (control.pref || control.key) {
                    $row.addClass('NB-appearance-control-' + (control.pref || area.prefix + '_' + control.key));
                } else if (control.toggles && control.toggles.length == 1) {
                    $row.addClass('NB-appearance-control-' + area.prefix + '_' + control.toggles[0].key);
                }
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
            if (value == 'show') value = $option.attr('data-enabled-value');
            self.change(area_name, pref, value);
            self.mark($root, area_name);
        });
        $el.append($root);
        this.mark($root, area_name);
        return $root;
    },

    // reader.js also refreshes these rows when a divider moves with the menu open.
    mark_story_positions: function ($root, header) {
        // reader.css caps the aligned text at 700px. Measure its available space even in Full width.
        var $content = $('.NB-feed-story .NB-story-content-wrapper:visible').first();
        $root.find('.NB-appearance-control-story_position').toggle(!$content.length || $content.width() > 700);
        // headers.css folds Margin's fixed tag column into the byline as the story pane narrows.
        var margin_column = header == 'margin' && $('.NB-feed-story-header-info:visible').first().css('display') == 'grid';
        $root.find('.NB-appearance-control-sd_tagsat').toggle(header != 'byline' && !margin_column);
    },

    // reader.js and story_title_view.js can switch to Text while the Style menu stays open.
    refresh_story_controls: function () {
        var popover = this.active_popover;
        if (popover && popover._open && popover.options.area == 'detail') {
            this.mark(popover.$el, 'detail');
        }
    },

    mark: function ($root, area_name, pane_width) {
        var self = this;
        var values = {};
        var settings = this.settings(area_name);
        _.each(settings, function (setting) { values[setting.pref] = self.value(setting); });
        // story_titles_grid.css fits at most two columns on phones. Only mark the
        // effective count here so the saved desktop choice survives a resize.
        if (area_name == 'grid' && $('body').hasClass('NB-mobile') && _.contains(['3', '4'], values.sg_cols)) {
            values.sg_cols = '2';
        }
        var reader = NEWSBLUR.reader;
        var flags = reader.flags || {};
        var layout = reader.story_layout;
        var list_rows = layout == 'list' || (layout == 'split' && _.contains(['north', 'south'], NEWSBLUR.Preferences.story_pane_anchor));
        var single_line = list_rows && values.list_style == 'single' && !$('body').hasClass('NB-mobile');
        var fixed_position = _.contains(['timeline', 'front', 'dateline', 'block', 'cover', 'banner'], values.st_row);
        // story_titles_magazine.css stacks photos in narrow panes. The phone's
        // Lead + Stream layout still has movable thumbnails below the lead.
        var stacked_photos = area_name == 'magazine' &&
            ($('body').hasClass('NB-mobile') ? values.sm_layout != 'lead' : $('body').hasClass('NB-extra-narrow-content'));
        var fixed_slot = {
            show_content_preview: single_line,
            image_preview: single_line || _.contains(['timeline', 'front', 'cover', 'banner'], values.st_row),
            sg_aspect: values.sg_height != 'auto' || _.contains(['bento', 'cover', 'glass'], values.sg_card),
            sm_image: stacked_photos || _.contains(['broadsheet', 'review', 'sunday', 'tinted', 'cover', 'mosaic', 'overlap'], values.sm_layout)
        };
        // story_title_view.js includes the site name in rivers and social lists.
        // Timeline and Block can still show the emblem on a single feed.
        var site_name = !reader.active_feed || flags.river_view || flags.social_view;
        var site_icon = !single_line && _.contains(['timeline', 'block'], values.st_row);
        var style_site = site_name && values.st_site == 'on' && values.st_row != 'terminal';
        var styles = {
            site: style_site,
            quiet: !style_site || !_.contains(['chip', 'front'], values.st_row),
            time: values.st_time == 'on' && !fixed_position,
            caps: style_site || _.contains(['reader', 'gazette'], values.st_row)
        };
        var effective_style = styles[values.st_meta] ? values.st_meta : (style_site ? 'site' : 'quiet');
        $root.find('.NB-appearance-option[data-pref]').each(function () {
            var $option = $(this);
            var pref = $option.attr('data-pref');
            var value = values[pref];
            var choice = $option.attr('data-value');
            var active = $option.hasClass('NB-appearance-toggle') ? value == 'on' : String(value) == choice;
            var label;
            if (pref == 'st_place' && choice == 'below') {
                label = values.show_content_preview == 'title' ? gettext('Bottom') : gettext('Below preview');
            } else if (pref == 'fl_counts' && (choice == 'square' || choice == 'hidden')) {
                label = choice == 'square' ?
                    (values.fl_list == 'dots' ? gettext('Dots') : gettext('Square')) :
                    (values.fl_list == 'large' ? gettext('Under title') : gettext('Hidden'));
                $option.find('svg').toggle(values.fl_list != 'dots');
            }
            if (label) {
                $option.attr({ 'aria-label': label, title: label });
                $option.find('span').each(function () { this.textContent = label; });
            }
            if (pref == 'st_meta') {
                $option.toggle(!!styles[choice]);
                active = choice == effective_style;
            }
            if (pref == 'st_site' || pref == 'sg_site' || pref == 'sm_site') {
                $option.toggle(!!site_name || (pref == 'st_site' && site_icon));
            }
            if (pref in fixed_slot && choice != 'none' && choice != 'title') {
                var show = choice == 'show';
                var visible = fixed_slot[pref] == show;
                var enabled = value && value != 'none' && value != 'title';
                $option.toggle(visible);
                if (show && enabled) $option.attr('data-enabled-value', value);
                active = visible && (show ? enabled : active);
            }
            $option.toggleClass('NB-active', active).attr('aria-pressed', active ? 'true' : 'false');
        });
        var preset = this.current_preset(area_name);
        $root.find('.NB-appearance-preset').each(function () {
            var chosen = !!preset && preset.name == $(this).attr('data-preset');
            $(this).toggleClass('NB-active', chosen).attr('aria-pressed', chosen ? 'true' : 'false');
        });
        $root.find('.NB-appearance-custom').toggleClass('NB-active', !preset);
        // appearance_popover.js: keep choices saved while the layout has no use for them.
        if (area_name == 'detail') {
            var text_view = flags.temporary_story_view ||
                (reader.story_view == 'text' && !flags.feed_view_showing_story_view);
            // story_detail_view.js also draws the site banner for inline Text and the phone pager.
            var inline_story = reader.active_story && reader.active_story.inline_story_detail_view;
            var named_band = values.sd_header == 'band' && (flags.river_view || flags.social_view ||
                text_view || (inline_story && inline_story.options.show_feed_title));
            var can_order = values.sd_date == 'on' && values.sd_author == 'on' &&
                !named_band && !_.contains(['front', 'byline'], values.sd_header);
            // headers.css keeps a site name or reading time in the other bylines. Tags have their own style.
            var byline_text = values.sd_date == 'on' || values.sd_author == 'on' ||
                !_.contains(['standard', 'tinted', 'card', 'spine'], values.sd_header);
            _.each(['msize', 'mcolor', 'mweight'], function (key) {
                $root.find('.NB-appearance-control-sd_' + key).toggle(byline_text);
            });
            // reader.css also shows Mark Read in manual mode, even with every optional button off.
            var has_actions = $('body').hasClass('NB-pref-manual-read') || _.some(settings, function (setting) {
                return setting.switched && values[setting.pref] == 'on';
            });
            _.each(['actions', 'actionsize', 'actionrest', 'labels'], function (key) {
                $root.find('.NB-appearance-control-sd_' + key).toggle(has_actions);
            });
            $root.find('.NB-appearance-control-sd_meta').toggle(can_order);
            $root.find('.NB-appearance-control-sd_sticky').toggle(values.sd_header == 'standard' || values.sd_header == 'band');
            $root.find('.NB-appearance-group-tags').toggle(values.sd_showtags == 'on');
            this.mark_story_positions($root, values.sd_header);
            $root.find('.NB-appearance-group-layout-split').toggle(layout == 'split');
        } else if (area_name == 'feeds') {
            var dots = values.fl_list == 'dots' && values.fl_counts == 'square';
            _.each(['csize', 'ccolor', 'cweight'], function (key) {
                var applies = values.fl_counts != 'hidden' && !(dots && key == 'cweight');
                $root.find('.NB-appearance-control-fl_' + key).toggle(applies);
            });
            $root.find('.NB-appearance-control-feed_font').toggle(values.fl_list != 'terminal');
        } else if (this.is_titles_area(area_name)) {
            var prefix = this.areas()[area_name].prefix + '_';
            if (area_name == 'magazine') {
                // story_titles_magazine.css gives each layout a natural column width.
                // The saved alignment applies again when there is space on either side.
                var pane = $('#story_titles.NB-layout-magazine')[0];
                if (pane) {
                    var style = window.getComputedStyle(pane);
                    var column = parseFloat(style.getPropertyValue('--sm-max-width')) +
                        2 * parseFloat(style.getPropertyValue('--sm-pad-x'));
                    // reader.js measures the parent before jquery.layout resizes this inner pane.
                    var available = pane_width || pane.clientWidth;
                    $root.find('.NB-appearance-control-sm_column').toggle(!$('body').hasClass('NB-mobile') && available > column);
                }
            }
            var has_site = site_name && values[prefix + 'site'] == 'on';
            var has_author = values[prefix + 'author'] == 'on';
            var has_time = values[prefix + 'time'] == 'on';
            var has_byline = has_site || has_author || has_time;
            var preview = area_name == 'titles' ? values.show_content_preview : values[prefix + 'preview'];
            _.each(['psize', 'pcolor', 'pweight'], function (key) {
                $root.find('.NB-appearance-control-' + prefix + key).toggle(preview != 'title');
            });
            if (area_name == 'titles') {
                // story_titles_rows.css gives the Dateline clock its own size and weight.
                // Plain sites follow the byline except for the preset's fixed accents.
                var inline_text = has_author || (has_time && (single_line || values.st_row != 'dateline'));
                var plain_site = has_site && values.st_meta == 'quiet' && !_.contains(['chip', 'terminal'], values.st_row) &&
                    (single_line || values.st_row != 'front');
                var site_color = (plain_site && (single_line || values.st_row != 'tinted')) ||
                    (has_site && !single_line && values.st_row == 'cover');
                $root.find('.NB-appearance-control-st_msize').toggle(has_site || inline_text);
                $root.find('.NB-appearance-control-st_mcolor').toggle(has_author || has_time || site_color);
                $root.find('.NB-appearance-control-st_mweight').toggle(inline_text || (plain_site && !single_line));
                $root.find('.NB-appearance-control-list_style').toggle(list_rows && !$('body').hasClass('NB-mobile'));
                $root.find('.NB-appearance-group-row').toggle(!single_line);
                $root.find('.NB-appearance-control-st_place').toggle(has_byline && !single_line && !fixed_position);
                $root.find('.NB-appearance-control-st_meta').toggle(has_byline && !single_line && (style_site || styles.time || styles.caps));
                $root.find('.NB-appearance-control-st_bar').toggle(single_line || !_.contains(['dateline', 'block'], values.st_row));
                $root.find('.NB-appearance-control-st_image').toggle(!fixed_slot.image_preview && values.image_preview != 'none');
                $root.find('.NB-appearance-group-preview').toggle(single_line || values.st_row != 'cover');
            } else {
                // In story_titles_grid.css and story_titles_magazine.css all tags scale with
                // the byline, but only Tinted and Alternating use its text color for the tag.
                var has_tag = values[prefix + 'tag'] == 'on';
                var tag_uses_color = has_tag && (values.sg_card == 'tinted' || values.sm_layout == 'alternating');
                $root.find('.NB-appearance-control-' + prefix + 'msize').toggle(has_byline || has_tag);
                $root.find('.NB-appearance-control-' + prefix + 'mcolor').toggle(has_byline || tag_uses_color);
            }
        }
    },

    // appearance_popover.js: Enter or Space on a focused choice, tab or menu button acts as a click.
    press_on_key: function (e) {
        if (e.which != 13 && e.which != 32) return;
        e.preventDefault();
        // appearance_popover.js: reader.js binds Enter and Space on the document for the story pane.
        e.stopImmediatePropagation();
        $(this).trigger('click');
        if ($(this).is('.NB-appearance-trigger, .NB-taskbar-options')) {
            NEWSBLUR.Appearance.focus_menu();
        }
    },

    // reader_popover.js appends the menu at the end of the page. Start keyboard navigation inside it.
    focus_menu: function (focus_view) {
        var menu = this.active_popover;
        if (!menu) return;
        menu.$(focus_view ? '.NB-appearance-view-option.NB-active' : '.NB-appearance-tab.NB-active').trigger('focus');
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
        var resolved = this.is_titles_area(area_name) ? this.active_titles_area() : area_name;
        var area = this.areas()[resolved];
        var preset = this.current_preset(resolved);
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

    // appearance_popover.js: called by reader.js switch_story_layout so the trigger pill and any
    // open Story/Story titles popover immediately follow layout or feed changes.
    on_layout_change: function (story_layout) {
        this.label_triggers();
        if (this._switching_from_popover) return;
        var popover = this.active_popover;
        if (popover && popover._open && popover.switch_area) {
            if (this.is_titles_area(popover.options.area)) {
                popover.switch_area(story_layout == 'full' ? 'detail' : this.area_for_layout(story_layout), story_layout);
            } else if (popover.options.area == 'detail') {
                popover.switch_area('detail', story_layout);
            }
        }
    },

    // appearance_popover.js: align the bottom taskbar Style popover flush with the right edge of
    // .NB-taskbar-options now that the segmented layout bar is no longer to its right.
    taskbar_popover_options: function ($anchor) {
        $anchor = $anchor || (NEWSBLUR.reader && NEWSBLUR.reader.$s && NEWSBLUR.reader.$s.$taskbar_options) || $('.NB-taskbar-options');
        var width = ($anchor && $anchor.outerWidth && $anchor.outerWidth()) || 140;
        return {
            anchor: $anchor,
            placement: 'top right',
            offset: { top: 12, left: -Math.max(0, width - 2) },
            overlay_top: false,
            overlay_bottom: true
        };
    },

    label_triggers: function () {
        var self = this;
        $('.NB-appearance-trigger').each(function () { self.fill_trigger($(this)); });
        // The bottom taskbar's Style button (templates/reader/feeds_skeleton.xhtml) shows the
        // current layout's icon + name alongside the active preset (e.g. Magazine · Broadsheet).
        var layout = (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) || 'split';
        var meta = this.layout_meta(layout);
        var area_name = this.taskbar_area();
        var preset = this.current_preset(area_name);
        var preset_label = preset ? preset.label : gettext('Custom');
        var accessible_label = gettext('Style') + ': ' + meta.label + ' \u00b7 ' + preset_label;
        var $style = $('.NB-taskbar-options');
        $style.empty().attr({ 'title': accessible_label, 'aria-label': accessible_label });
        $style.append($.make('span', { className: 'NB-appearance-layout-icon ' + meta.icon_class, 'aria-hidden': 'true' }));
        $style.append($.make('span', { className: 'NB-taskbar-style-layout' }, meta.label));
        $style.append($.make('span', { className: 'NB-appearance-trigger-value' }, preset_label));
        $style.append($.make('div', { className: 'NB-icon' }));
    },

    // appearance_popover.js: called by reader.js open_story_options_popover. Opens Story or the
    // active titles preset menu anchored right above the bottom taskbar Style button.
    open_taskbar_menu: function ($anchor) {
        var opts = this.taskbar_popover_options($anchor);
        var area_name = this.taskbar_area();
        if (area_name == 'detail') {
            return NEWSBLUR.StoryOptionsPopover.create(opts);
        }
        return NEWSBLUR.AppearancePopover.create(_.extend({ area: area_name }, opts));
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
        if (taken > 0) popover.$popover.width(popover.$popover.width() + taken);
        this.align_menu(popover);
    },

    // jquery.newsblur.js constrains the left edge before reader_popover.js mirrors the frame.
    // Use the button and the finished width in the current reading direction instead.
    align_menu: function (popover) {
        var $anchor = popover.anchor();
        if ($('body').hasClass('NB-mobile') || !$anchor.is(':visible')) return;
        var rtl = NEWSBLUR.utils.is_rtl();
        var button = $anchor[0].getBoundingClientRect();
        if ($anchor.is('.NB-taskbar-options')) {
            // mobile_layout_view.js can still be restoring the desktop panes. The taskbar's
            // width is stale during that switch, but the end margin in reader.css is fixed.
            var bar = $anchor.closest('#story_taskbar')[0].getBoundingClientRect();
            var end = parseFloat(getComputedStyle($anchor[0].parentElement).marginInlineEnd) + 2;
            popover.$popover.css({
                left: rtl ? end : 'auto',
                right: rtl ? 'auto' : end,
                bottom: bar.bottom - button.top + popover.options.offset.top
            });
            return;
        }

        var viewport = document.documentElement.clientWidth;
        var start = rtl ? viewport - button.right : button.left;
        var width = popover.$popover.outerWidth();
        var position = start;
        if ($anchor.is('.NB-appearance-trigger-titles')) {
            position -= popover.options.offset.left + width;
            popover.$popover.css('top', button.top + popover.options.offset.top);
        }
        var inset = Math.max(8, Math.min(viewport - width - 8, position));
        popover.$popover.css(rtl ? { right: inset, left: 'auto' } : { left: inset, right: 'auto' });
        popover.$popover.children('.arrow').css(rtl ? 'right' : 'left', start + button.width / 2 - inset);
    },

    // appearance_popover.js: the top of every menu: its name, and across from it the three menus as
    // tabs (Feeds, Story titles, Story). titles, magazine and grid all light up Story titles.
    heading: function (area_name, popover) {
        var self = this;
        var areas = this.areas();
        var active_tab = this.is_titles_area(area_name) ? 'titles' : area_name;
        var tab_names = ['feeds', 'titles', 'detail'];
        var tab_icons = { feeds: 'list', titles: 'list-stacked', detail: 'lede' };
        var $tabs = $.make('div', { className: 'NB-appearance-tabs' }, _.map(tab_names, function (name) {
            var area = areas[name];
            var $tab = $.make('div', {
                className: 'NB-appearance-tab' + (name == active_tab ? ' NB-active' : ''),
                role: 'button'
            }, [$(self.icon(tab_icons[name])), $.make('span', area.label)]);
            return $tab.attr({ 'data-area': name, 'tabindex': 0, 'aria-pressed': name == active_tab ? 'true' : 'false' });
        }));
        // Return keyboard focus before reader_popover.js closes, even if the menu opened by mouse.
        popover.$el.off('keydown.appearance_escape').on('keydown.appearance_escape', function (e) {
            if (e.which == 27) popover.anchor().trigger('focus');
        });
        $tabs.on('keydown', '.NB-appearance-tab', this.press_on_key);
        $tabs.on('click', '.NB-appearance-tab:not(.NB-active)', function () {
            var name = $(this).attr('data-area');
            var keyboard = this.matches(':focus-visible');
            // Where this menu hangs, for a menu whose own button isn't on screen.
            var here = _.pick(popover.options, 'anchor', 'placement', 'offset', 'overlay_top', 'overlay_bottom');
            popover.close(function () {
                self.open_area(name, here);
                if (keyboard) self.focus_menu();
            });
        });
        return $.make('div', { className: 'NB-appearance-heading' }, [
            $.make('div', { className: 'NB-appearance-heading-title' }, areas[active_tab].label),
            $tabs
        ]);
    },

    // appearance_popover.js: opens an area's menu from its own button: the Feeds button in the feed
    // list's footer, the Story titles button in the story titles header, or the taskbar's Style
    // button. When that button isn't showing (the dashboard has no story titles header or taskbar,
    // and the feed list can be collapsed), the menu opens where `fallback` says, which is where the
    // menu it was reached from was hanging.
    open_area: function (area_name, fallback) {
        var trigger_key = this.is_titles_area(area_name) ? 'titles' : area_name;
        var target_area = area_name == 'titles' ? this.active_titles_area() : area_name;
        var buttons = { feeds: '.NB-appearance-trigger-feeds', titles: '.NB-appearance-trigger-titles', detail: '.NB-taskbar-options' };
        var selector = buttons[trigger_key];
        var $button = $(selector).filter(':visible').first();
        var where;
        if ($button.length) {
            where = {
                feeds: { placement: 'top -left', offset: { top: 10, left: 0 }, overlay_top: false, overlay_bottom: false },
                // "-bottom" hangs the menu from the button's top edge plus this offset. Plain "bottom"
                // (vendor/jquery.newsblur.js align) adds the menu's own height, and this menu is
                // already full when it is placed.
                titles: { placement: '-bottom right', offset: { top: $button.outerHeight() + 14, left: -140 }, overlay_top: true, overlay_bottom: false },
                detail: this.taskbar_popover_options($button)
            }[trigger_key];
            // Resolve lazily so live header redraws during switch_story_layout keep alignment valid.
            where.anchor = function () {
                return $(selector).filter(':visible').first();
            };
        } else if (fallback && $(_.result(fallback, 'anchor')).filter(':visible').length) {
            where = fallback;
        } else {
            return;
        }
        if (target_area == 'detail') {
            NEWSBLUR.StoryOptionsPopover.create(where);
        } else {
            NEWSBLUR.AppearancePopover.create(_.extend({ area: target_area }, where));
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
        // The Feeds and Style buttons are in templates/reader/feeds_skeleton.xhtml.
        $(document).on('keydown', '.NB-appearance-trigger-feeds, .NB-taskbar-options', this.press_on_key);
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
        this.view_layout = this.options.view_layout || null;
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        NEWSBLUR.Appearance.active_popover = this;
        this.render();
        // The button holding this menu open looks pressed (header pill or bottom taskbar Style button).
        this.$trigger = $(_.result(this.options, 'anchor')).filter('.NB-appearance-trigger, .NB-taskbar-options').addClass('NB-active');
    },

    close: function () {
        if (NEWSBLUR.Appearance.active_popover === this) {
            NEWSBLUR.Appearance.active_popover = null;
        }
        if (this.$trigger) this.$trigger.removeClass('NB-active');
        $('.NB-appearance-trigger.NB-active').removeClass('NB-active');
        NEWSBLUR.ReaderPopover.prototype.close.apply(this, arguments);
    },

    render: function () {
        this.mobile = $('body').hasClass('NB-mobile');
        this.$el.empty().append(NEWSBLUR.Appearance.heading(this.options.area, this));
        NEWSBLUR.Appearance.attach(this.$el, this.options.area, this);
        this.options.width = NEWSBLUR.Appearance.fit_width(this.$el);
        NEWSBLUR.ReaderPopover.prototype.render.call(this);
        NEWSBLUR.Appearance.settle_width(this);
        return this;
    },

    // reader.js can switch between the desktop menu and phone sheet while open.
    // Keep the existing controls, including the image placement saved behind On.
    resize_titles: function (pane_width) {
        var mobile = $('body').hasClass('NB-mobile');
        var area = this.options.area;
        var switched = mobile != this.mobile;
        if (switched) {
            this.mobile = mobile;
            this.$('.NB-appearance-view-switcher').replaceWith(NEWSBLUR.Appearance.make_view_switcher(area, this));
        }
        if (switched || area == 'magazine') NEWSBLUR.Appearance.mark(this.$el, area, pane_width);
        if (switched) this.fit_area();
        else NEWSBLUR.Appearance.align_menu(this);
    },

    // appearance_popover.js: swap between titles, magazine and grid inside the open popover without
    // tearing down the overlay or triggering autohide; hand off Full layout to StoryOptionsPopover.
    switch_area: function (area_name, view_layout, focus_view) {
        if (!this.$popover) return;
        if (area_name == 'detail') {
            var $cur_anchor = this.anchor();
            var where = NEWSBLUR.Appearance.taskbar_popover_options(
                $cur_anchor && $cur_anchor.is('.NB-taskbar-options') ? $cur_anchor : null
            );
            this.close(function () {
                NEWSBLUR.StoryOptionsPopover.create(_.extend({ view_layout: view_layout }, where));
                if (focus_view) NEWSBLUR.Appearance.focus_menu(true);
            });
            return;
        }
        this.options.area = area_name;
        this.view_layout = view_layout || null;
        this.$el.empty().append(NEWSBLUR.Appearance.heading(area_name, this));
        NEWSBLUR.Appearance.attach(this.$el, area_name, this);
        this.fit_area();
        if (focus_view) NEWSBLUR.Appearance.focus_menu(true);
    },

    fit_area: function () {
        var $content = this.$popover.find('.popover-content');
        if (this.mobile) {
            if (this.$el.parent()[0] !== $content[0]) $content.empty().append(this.$el);
            this.$popover.find('.popover-inner').scrollTop(0);
        } else {
            this.$popover.removeClass('NB-popover-scroll');
            $content.css('max-height', '');
            this.options.width = NEWSBLUR.Appearance.fit_width(this.$el);
            $content.empty().append(this.$el);
            this.$popover.width(this.options.width);
            var $anchor = this.anchor();
            if ($anchor && $anchor.length) {
                if ($anchor.is('.NB-taskbar-options')) {
                    this.options.offset = NEWSBLUR.Appearance.taskbar_popover_options($anchor).offset;
                }
                this.$popover.align($anchor, this.options.placement, this.options.offset);
                NEWSBLUR.utils.mirror_aligned_element(this.$popover, $anchor);
                NEWSBLUR.Appearance.settle_width(this);
            }
            this.check_height();
        }
        this.$el.scrollTop(0);
        this.$trigger = $(_.result(this.options, 'anchor')).filter('.NB-appearance-trigger, .NB-taskbar-options').addClass('NB-active');
    }

});

$(document).ready(function () {
    NEWSBLUR.Appearance.initialize();
});
