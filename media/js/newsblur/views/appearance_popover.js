// appearance_popover.js: the Feeds, Story titles and Style menus' appearance settings.
//
// NEWSBLUR.Appearance describes every style, per-style variant, and streamlined customize control
// across all six areas (feeds, split, titles, magazine, grid, detail). From that description it puts
// one body class per setting on the page (NB-<prefix>-<setting>-<value>, styled by
// css/reader/feed_list_options.css, css/reader/feed_list_layouts.css,
// css/reader/story_titles_options.css, css/reader/story_titles_rows.css,
// css/reader/story_titles_grid.css, css/reader/story_titles_magazine.css and
// css/reader/story_detail/*.css), draws the menus with sticky Style selection + inline Reset +
// per-style Variants + evenly weighted spectrum controls, and syncs trigger pills.
//
// split (ss_*), titles/List (st_*), magazine (sm_*) and grid (sg_*) share the single "Story titles"
// tab and swap via a View switcher right at the top of the menu, so Split, List, Magazine and Grid
// never bleed styles or customize settings into one another while keeping 3 top-level tabs. Both
// split and titles project onto body.NB-st-* classes depending on the active linear layout.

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
        var icons = {
            preset: this.svg('<path d="M8 1.8l1.7 3.8 4.1.4-3.1 2.8.9 4.1L8 10.8l-3.6 2.1.9-4.1L2.2 6l4.1-.4z"/>'),
            title: this.shapes([[2, 3, 12, 3.2, 1], [2, 8.5, 9, 1.6, .8, .45], [2, 11.5, 6, 1.6, .8, .45]]),
            place: this.shapes([[2, 3, 12, 2, 1, .4], [2, 7, 12, 2, 1, .4], [2, 11, 7, 2, 1]]),
            order: this.svg('<path d="M2.5 5.5h11M10.5 3l3 2.5-3 2.5M13.5 10.5h-11M5.5 8l-3 2.5 3 2.5" ' + line + '/>'),
            show: this.svg('<path d="M1.5 8s2.4-4.5 6.5-4.5S14.5 8 14.5 8s-2.4 4.5-6.5 4.5S1.5 8 1.5 8z" ' + line + '/><circle cx="8" cy="8" r="2"/>'),
            preview: this.shapes([[2, 3, 12, 1.6, .8], [2, 6, 12, 1.6, .8, .5], [2, 9, 12, 1.6, .8, .5], [2, 12, 8, 1.6, .8, .5]]),
            image: this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><path d="M4.2 11l2.8-3.4 2 2.1 1.4-1.4 1.6 2.7z"/>'),
            weight: this.svg('<text x="1" y="12.5" font-size="12" font-weight="300" font-family="Helvetica, Arial, sans-serif">A</text><text x="8" y="12.5" font-size="12" font-weight="900" font-family="Helvetica, Arial, sans-serif">A</text>'),
            read: this.svg('<path d="M3 8.5l3.2 3.2L13 4.8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'),
            'read-fade': this.shapes([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, .22]]),
            density: this.shapes([[2, 3, 12, 2, 1], [2, 7, 12, 2, 1], [2, 11, 12, 2, 1]]),
            list: this.shapes([[2, 4, 12, 1.6, .8], [2, 7.2, 12, 1.6, .8], [2, 10.4, 12, 1.6, .8]]),
            'list-stacked': this.shapes([[2, 3, 9, 2, 1], [2, 6.2, 12, 1.4, .7, .45], [2, 10, 9, 2, 1], [2, 13.2, 12, 1.4, .7, .45]]),
            font: this.svg('<text x="0.5" y="12.5" font-size="11.5" font-weight="700" font-family="Georgia, serif">A</text><text x="9" y="12.5" font-size="11.5" font-weight="700" font-family="Georgia, serif">a</text>'),
            size: this.svg('<text x="1" y="12.5" font-size="8" font-weight="700" font-family="Helvetica, Arial, sans-serif">A</text><text x="7" y="12.5" font-size="12.5" font-weight="700" font-family="Helvetica, Arial, sans-serif">A</text>'),
            tags: this.svg('<path d="M2 2.5h5.2l6.3 6.3-5 5L2.2 7.5z" ' + line + '/><circle cx="5" cy="5.3" r="1.1"/>'),
            arrow: this.svg('<path d="M3 8h9M8.5 4.5L12 8l-3.5 3.5" ' + line + '/>'),
            lede: this.shapes([[2, 2.5, 12, 3, 1], [2, 7.5, 12, 1.4, .7, .45], [2, 10, 12, 1.4, .7, .45], [2, 12.5, 7, 1.4, .7, .45]]),
            actions: this.shapes([[1.5, 6, 3.6, 4, 1.2], [6.2, 6, 3.6, 4, 1.2], [10.9, 6, 3.6, 4, 1.2]]),
            counts: this.shapes([[3, 4, 10, 8, 2.4]]),
            favicon: this.svg('<rect x="3" y="3" width="10" height="10" rx="2.5" ' + line + '/><circle cx="8" cy="8" r="2"/>'),
            site: this.svg('<path d="M2.2 3.2h8.8v9a1.3 1.3 0 0 0 1.3 1.3H3.5a1.3 1.3 0 0 1-1.3-1.3zm8.8 2.8h2.6v6.2a1.3 1.3 0 0 1-1.3 1.3M4.6 6.2h4M4.6 8.6h4M4.6 11h2.6" ' + line + '/>'),
            folder: this.svg('<path d="M2 4.5a1.5 1.5 0 0 1 1.5-1.5h3.1l1.4 1.6h4.5A1.5 1.5 0 0 1 14 6.1v5.9a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 12z" ' + line + '/>'),
            dot: this.svg('<circle cx="8" cy="8" r="3.2"/>'),
            clock: this.svg('<circle cx="8" cy="8" r="5.5" ' + line + '/><path d="M8 5v3.2l2 1.3" ' + line + '/>'),
            author: this.svg('<circle cx="8" cy="5.5" r="2.6"/><path d="M3 13.5c.6-2.6 2.5-4 5-4s4.4 1.4 5 4z"/>'),
            leading: this.shapes([[2, 3, 12, 1.6, .8], [2, 7.2, 12, 1.6, .8], [2, 11.4, 12, 1.6, .8]]),
            position: this.shapes([[1, 2, 1.2, 12, .6, .4], [13.8, 2, 1.2, 12, .6, .4], [4.5, 4, 7, 8, 1]]),
            pane: this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><path d="M6.5 3v10" ' + line + '/>'),
            'pane-west': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="3.6" width="4" height="8.8" rx="1"/>'),
            'pane-east': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="9.4" y="3.6" width="4" height="8.8" rx="1"/>'),
            'pane-north': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="3.6" width="10.8" height="3.4" rx="1"/>'),
            'pane-south': this.svg('<rect x="2" y="3" width="12" height="10" rx="2" ' + line + '/><rect x="2.6" y="9" width="10.8" height="3.4" rx="1"/>'),
            stories: this.shapes([[3, 2, 10, 5, 1], [3, 9, 10, 5, 1, .5]]),
            'stories-all': this.shapes([[3, 2, 10, 5, 1], [3, 9, 10, 5, 1, .5]]),
            'stories-single': this.shapes([[3, 4, 10, 8, 1]]),
            magazine: this.shapes([[2, 2, 12, 4.4, 1.1], [2, 8, 5.2, 6, 1], [8.6, 8.6, 5.4, 1.6, .8, .5], [8.6, 11.4, 4, 1.6, .8, .45]]),
            grid: this.shapes([[2, 2, 5.2, 5.2, 1], [8.8, 2, 5.2, 5.2, 1], [2, 8.8, 5.2, 5.2, 1], [8.8, 8.8, 5.2, 5.2, 1]]),
            sticky: this.svg('<path d="M5.5 2.5h5l-.8 4 2.3 2v1.2H4V8.5l2.3-2zM8 9.7v4.3" ' + line + '/>'),
            reset: this.svg('<path d="M3.5 7.5A4.8 4.8 0 1 1 5 11.4M3.5 3.6v3.9h3.9" ' + line + '/>'),
            tint: this.svg('<path d="M8 2.2C8 2.2 3.5 7.2 3.5 10.1a4.5 4.5 0 0 0 9 0C12.5 7.2 8 2.2 8 2.2z" ' + line + '/><path d="M8 3.6v10.8a3.8 3.8 0 0 0 3.8-4.1C11.8 8 8 3.6 8 3.6z" opacity="0.45"/>'),
            sliders: this.svg('<path d="M2 4.5h12M2 8h12M2 11.5h12" ' + line + '/><circle cx="5.5" cy="4.5" r="1.7"/><circle cx="10.5" cy="8" r="1.7"/><circle cx="6.5" cy="11.5" r="1.7"/>'),
            globe: this.svg('<circle cx="8" cy="8" r="5.6" ' + line + '/><ellipse cx="8" cy="8" rx="2.6" ry="5.6" ' + line + '/><path d="M2.6 8h10.8" ' + line + '/>'),
            'folder-filled': this.svg('<path d="M1.5 3.8A1.6 1.6 0 0 1 3.1 2.2h3.2l1.4 1.6h5.2a1.6 1.6 0 0 1 1.6 1.6v7a1.6 1.6 0 0 1-1.6 1.6H3.1a1.6 1.6 0 0 1-1.6-1.6z"/>'),
            'view-scope': this.svg('<rect x="2" y="2.6" width="12" height="10.8" rx="2.2" ' + line + '/><path d="M2 6.2h12M6.2 6.2v7.2" ' + line + '/>')
        };
        return icons[name] || '';
    },

    // appearance_popover.js: shown under the Story menu to readers who can't pick the premium fonts.
    premium_note: function () {
        if (NEWSBLUR.Globals.is_premium) return null;
        return $.make('span').html(interpolate(
            _.escape(gettext('Premium fonts require a %(link_start)spremium account%(link_end)s')),
            { link_start: '<span class="NB-splash-link NB-premium-link">', link_end: '</span>' }, true));
    },

    // appearance_popover.js: the whole description of all six areas (Split and List share the 16 linear styles independently).
    // Built on demand so labels are in the reader's language.
    areas: function () {
        if (this._areas) return this._areas;
        var sharing_services = NEWSBLUR.assets && NEWSBLUR.assets.third_party_sharing_services;
        var rtl = NEWSBLUR.utils.is_rtl();
        var start_label = rtl ? gettext('Right') : gettext('Left');
        var end_label = rtl ? gettext('Left') : gettext('Right');

        var sizes = [['xs', 'XS'], ['s', 'S'], ['m', 'M'], ['l', 'L'], ['xl', 'XL']];
        var weights = [['regular', gettext('Regular')], ['medium', gettext('Medium')], ['bold', gettext('Bold')]];
        var tones = ['lighter', 'light', 'gray', 'dark', 'black'];
        var densities = [
            ['tight', gettext('Tight')],
            ['compact', gettext('Compact')],
            ['comfortable', gettext('Comfortable')],
            ['roomy', gettext('Roomy')],
            ['airy', gettext('Airy')]
        ];
        var read_styles = [
            ['weight', gettext('Full')],
            ['soft', gettext('Muted')],
            ['fade', gettext('Faded')],
            ['dim', gettext('Dim')],
            ['ghost', gettext('Ghost')]
        ];
        var preview_lengths = [
            ['title', gettext('Hide'), null, false, null, true],
            ['small', gettext('Short')],
            ['medium', gettext('Medium')],
            ['large', gettext('Long')]
        ];
        var preview_color = {
            key: 'pcolor',
            def: 'gray',
            keep_on_preset: true,
            spectrum: true,
            label: gettext('Preview color'),
            icon: 'tint',
            options: [
                ['lighter', gettext('Light')],
                ['light', gettext('Soft')],
                ['gray', gettext('Default')],
                ['dark', gettext('Strong')],
                ['black', gettext('Full')]
            ]
        };
        var byline_places = [
            ['above', gettext('Above')],
            ['between', gettext('Middle')],
            ['below', gettext('Below')],
            ['split', gettext('Split')]
        ];
        var byline_orders = [
            ['author-date', gettext('Author · Date')],
            ['date-author', gettext('Date · Author')]
        ];
        var feed_font = {
            pref: 'feed_font',
            keep_on_preset: true,
            label: gettext('Font'),
            icon: 'font',
            options: [['whitney', 'Whitney'], ['lucida', 'Lucida'], ['gotham', 'Gotham']]
        };
        var feed_size = {
            pref: 'feed_size',
            def: 'm',
            spectrum: true,
            label: gettext('Size'),
            icon: 'size',
            options: sizes
        };
        var feed_density = {
            pref: 'density',
            def: 'comfortable',
            spectrum: true,
            label: gettext('Density'),
            icon: 'density',
            options: densities
        };
        var title_size = _.extend({}, feed_size, { pref: 'story_title_size', inherit: 'feed_size' });
        var title_density = _.extend({}, feed_density, { pref: 'story_title_density', inherit: 'density' });
        var split_size = _.extend({}, feed_size, { pref: 'ss_font_size', inherit: 'feed_size' });
        var split_density = _.extend({}, feed_density, { pref: 'ss_density', inherit: 'density' });
        var split_font = _.extend({}, feed_font, { pref: 'ss_font', def: 'whitney', inherit: 'feed_font' });
        var column_options = [
            ['full', gettext('Full')],
            ['left', start_label],
            ['center', gettext('Center')],
            ['right', end_label]
        ];

        var feed_families = [
            ['newsblur', 'NewsBlur'],
            ['plain', gettext('Plain')],
            ['structure', gettext('Structure')],
            ['color', gettext('Site color')]
        ];
        var story_families = [
            ['newsblur', 'NewsBlur'],
            ['plain', gettext('Plain')],
            ['print', gettext('Print')],
            ['color', gettext('Site color')],
            ['picture', gettext('Picture')]
        ];

        // ---- 1. Feed List (15 Styles) ----
        var feed_styles = [
            {
                name: 'standard', label: gettext('Standard'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Square counts'), set: { fl_counts: 'square' } },
                    { id: 'round', label: gettext('Round pills'), set: { fl_counts: 'round' } },
                    { id: 'plain', label: gettext('Plain digits'), set: { fl_counts: 'plain', fl_fweight: 'medium' } }
                ],
                set: { fl_list: 'standard', fl_counts: 'square', fl_sweight: 'bold' }
            },
            {
                name: 'mail', label: gettext('Mail'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('All sites') },
                    { id: 'unread-only', label: gettext('Fade caught-up') }
                ],
                set: { fl_list: 'mail', fl_counts: 'plain', fl_folders: 'caps', fl_fsize: 's', fl_fcolor: 'light', fl_sweight: 'bold' }
            },
            {
                name: 'dots', label: gettext('Dots'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Solid dots') },
                    { id: 'ring', label: gettext('Ring for neutral') }
                ],
                set: { fl_list: 'dots', fl_counts: 'square', fl_sweight: 'medium' }
            },
            {
                name: 'ledger', label: gettext('Ledger'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Text only'), set: { fl_favicons: 'off' } },
                    { id: 'with-icons', label: gettext('With icons'), set: { fl_favicons: 'on' } }
                ],
                set: { fl_list: 'ledger', fl_sweight: 'medium', fl_favicons: 'off', fl_folders: 'caps', fl_fsize: 's', fl_counts: 'plain' }
            },
            {
                name: 'terminal', label: gettext('Terminal'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Bracket [14]') },
                    { id: 'plain', label: gettext('Bare digits') }
                ],
                set: { fl_list: 'terminal', fl_sweight: 'regular', fl_favicons: 'off', fl_foldericons: 'off', fl_fcolor: 'black', fl_fweight: 'bold', fl_counts: 'plain', fl_cweight: 'regular' }
            },
            {
                name: 'index', label: gettext('Index'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Typographic'), set: { fl_favicons: 'off' } },
                    { id: 'with-icons', label: gettext('With favicons'), set: { fl_favicons: 'on' } }
                ],
                set: { fl_list: 'index', fl_sweight: 'medium', fl_favicons: 'off', fl_counts: 'plain', fl_cweight: 'medium' }
            },
            {
                name: 'sidebar', label: gettext('Sidebar'), group: 'structure',
                variants: [
                    { id: 'default', label: gettext('Solid accent') },
                    { id: 'tinted-pill', label: gettext('Soft tinted') }
                ],
                set: { fl_list: 'sidebar', fl_scolor: 'black', fl_sweight: 'medium', fl_fsize: 's', fl_fcolor: 'light', fl_fweight: 'bold', fl_counts: 'plain', fl_cweight: 'medium' }
            },
            {
                name: 'cards', label: gettext('Cards'), group: 'structure',
                variants: [
                    { id: 'default', label: gettext('Raised paper') },
                    { id: 'outlined', label: gettext('Flat outlined') }
                ],
                set: { fl_list: 'cards', fl_sweight: 'medium', fl_fcolor: 'black', fl_counts: 'round' }
            },
            {
                name: 'tree', label: gettext('Tree'), group: 'structure',
                variants: [
                    { id: 'default', label: gettext('Hairline guides') },
                    { id: 'dotted', label: gettext('Dotted guides') }
                ],
                set: { fl_list: 'tree', fl_sweight: 'medium', fl_counts: 'plain' }
            },
            {
                name: 'large', label: gettext('Large'), group: 'structure',
                variants: [
                    { id: 'default', label: gettext('Tinted icon tile') },
                    { id: 'solid-icons', label: gettext('Solid icons') }
                ],
                set: { fl_list: 'large', fl_ssize: 'l', fl_scolor: 'black', fl_sweight: 'bold', fl_folders: 'caps', fl_fsize: 's', fl_fcolor: 'light', fl_counts: 'hidden' }
            },
            {
                name: 'shelf', label: gettext('Shelf'), group: 'structure',
                variants: [
                    { id: 'default', label: gettext('2-column tiles') },
                    { id: 'compact-3', label: gettext('3-column mini') }
                ],
                set: { fl_list: 'shelf', fl_sweight: 'medium', fl_folders: 'caps', fl_fsize: 's', fl_fcolor: 'light', fl_counts: 'round' }
            },
            {
                name: 'colordots', label: gettext('Color dots'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Filled dots') },
                    { id: 'rings', label: gettext('Hollow rings') }
                ],
                set: { fl_list: 'colordots', fl_sweight: 'medium', fl_counts: 'plain', fl_favicons: 'on' }
            },
            {
                name: 'tintcounts', label: gettext('Tinted counts'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Filled pills + ★'), set: { fl_counts: 'round' } },
                    { id: 'tinted-text', label: gettext('Tinted text'), set: { fl_counts: 'plain' } }
                ],
                set: { fl_list: 'tintcounts', fl_sweight: 'medium', fl_counts: 'round' }
            },
            {
                name: 'spine', label: gettext('Spine'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Edge spine') },
                    { id: 'inset', label: gettext('Inset pill') }
                ],
                set: { fl_list: 'spine', fl_counts: 'plain', fl_sweight: 'medium' }
            },
            {
                name: 'meter', label: gettext('Meter'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Row wash') },
                    { id: 'underline', label: gettext('Bottom bar') }
                ],
                set: { fl_list: 'meter', fl_counts: 'plain', fl_folders: 'caps', fl_fsize: 's', fl_sweight: 'medium' }
            }
        ];

        // ---- 2. Story Titles Split / List (16 Styles) ----
        var title_styles = [
            {
                name: 'standard', label: gettext('Standard'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Inset bar'), set: { st_bar: 'inset' } },
                    { id: 'full-bar', label: gettext('Full bar'), set: { st_bar: 'bar' } },
                    { id: 'two-tone', label: gettext('Two-tone'), set: { st_bar: 'two-tone' } }
                ],
                set: { st_row: 'standard', st_bar: 'inset', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'wire', label: gettext('Wire'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Inline snippet'), set: { show_content_preview: 'small' } },
                    { id: 'titles-only', label: gettext('Titles only'), set: { show_content_preview: 'title' } }
                ],
                set: { st_row: 'wire', st_title: 'bold', st_bar: 'none', st_site: 'off', st_author: 'off', st_read: 'dim', show_content_preview: 'small', image_preview: 'none', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'inbox', label: gettext('Inbox'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Mail row'), set: { image_preview: 'small-right' } },
                    { id: 'no-thumb', label: gettext('Text only'), set: { image_preview: 'none' } }
                ],
                set: { st_row: 'inbox', st_title: 'medium', st_place: 'above', st_meta: 'time', st_bar: 'none', st_author: 'off', st_image: 'square', show_content_preview: 'small', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'timeline', label: gettext('Timeline'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Wide photo') },
                    { id: 'compact-media', label: gettext('Compact media') }
                ],
                set: { st_row: 'timeline', st_title: 'regular', st_bar: 'none', st_site: 'off', st_dot: 'off', show_content_preview: 'medium', image_preview: 'large-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'terminal', label: gettext('Terminal'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Dashed log') },
                    { id: 'clean-mono', label: gettext('Clean mono') }
                ],
                set: { st_row: 'terminal', st_title: 'medium', st_place: 'above', st_meta: 'quiet', st_msize: 's', st_bar: 'none', st_dot: 'off', st_image: 'square', show_content_preview: 'title', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'gazette', label: gettext('Gazette'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Broadsheet'), set: { st_size: 'l', st_place: 'above', st_meta: 'caps' } },
                    { id: 'front-page', label: gettext('Front Page photo'), set: { st_size: 'xl', st_place: 'below', st_meta: 'caps' } }
                ],
                set: { st_row: 'gazette', st_title: 'bold', st_size: 'l', st_psize: 'm', st_place: 'above', st_meta: 'caps', st_msize: 's', st_mcolor: 'black', st_bar: 'none', st_dot: 'off', show_content_preview: 'medium', image_preview: 'large-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'section', label: gettext('Section'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Square kicker') },
                    { id: 'pill-kicker', label: gettext('Pill kicker') }
                ],
                set: { st_row: 'section', st_title: 'bold', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'dateline', label: gettext('Dateline'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Solid rail') },
                    { id: 'minimal-rail', label: gettext('Dashed rail') }
                ],
                set: { st_row: 'dateline', st_bar: 'none', st_dot: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'index', label: gettext('Index'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Light editorial') },
                    { id: 'mono-bold', label: gettext('Mono bold') }
                ],
                set: { st_row: 'index', st_title: 'bold', st_place: 'between', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'title', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'pullquote', label: gettext('Pullquote'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Shaded quote') },
                    { id: 'clean-quote', label: gettext('Hairline quote') }
                ],
                set: { st_row: 'pullquote', st_title: 'bold', st_bar: 'none', st_dot: 'off', show_content_preview: 'medium', image_preview: 'none', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'tinted', label: gettext('Tinted'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Soft wash') },
                    { id: 'framed-tint', label: gettext('Accent border') }
                ],
                set: { st_row: 'tinted', st_place: 'above', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'chip', label: gettext('Chip'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Solid pill') },
                    { id: 'outline-chip', label: gettext('Tinted outline') }
                ],
                set: { st_row: 'chip', st_place: 'above', st_meta: 'time', st_bar: 'none', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'block', label: gettext('Block'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Edge emblem') },
                    { id: 'slim-stripe', label: gettext('Slim stripe') }
                ],
                set: { st_row: 'block', st_site: 'off', st_dot: 'off', st_image: 'square', show_content_preview: 'small', image_preview: 'small-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'cover', label: gettext('Cover'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Dark scrim') },
                    { id: 'duotone', label: gettext('Site duotone') }
                ],
                set: { st_row: 'cover', st_title: 'bold', st_bar: 'none', st_dot: 'off', st_author: 'off', show_content_preview: 'title', image_preview: 'large-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'card', label: gettext('Card'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Side thumb') },
                    { id: 'banner', label: gettext('Top banner') }
                ],
                set: { st_row: 'card', st_bar: 'none', st_dot: 'off', st_author: 'off', st_image: 'square', show_content_preview: 'medium', image_preview: 'large-right', list_style: 'stacked', story_title_density: 'comfortable' }
            },
            {
                name: 'duplex', label: gettext('Duplex'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Photo left') },
                    { id: 'img-right', label: gettext('Photo right') }
                ],
                set: { st_row: 'duplex', st_title: 'bold', st_place: 'above', st_bar: 'none', st_dot: 'off', st_author: 'off', show_content_preview: 'medium', image_preview: 'large-left', list_style: 'stacked', story_title_density: 'comfortable' }
            }
        ];

        // ---- 3. Magazine (16 Styles) ----
        var magazine_styles = [
            {
                name: 'standard', label: gettext('Standard'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Photo right'), set: { sm_image: 'right', sm_bar: 'inset' } },
                    { id: 'photo-left', label: gettext('Photo left'), set: { sm_image: 'left', sm_bar: 'inset' } },
                    { id: 'top-hero', label: gettext('Top hero'), set: { sm_image: 'top', sm_bar: 'none', sm_size: 'l' } }
                ],
                set: { sm_layout: 'standard', sm_image: 'right', sm_bar: 'inset' }
            },
            {
                name: 'lead', label: gettext('Lead + Stream'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Card hero') },
                    { id: 'full-hero', label: gettext('Full-bleed hero') }
                ],
                set: { sm_layout: 'lead', sm_image: 'left' }
            },
            {
                name: 'alternating', label: gettext('Alternating'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('50/50 zigzag') },
                    { id: 'asym', label: gettext('Asymmetric 60/40') }
                ],
                set: { sm_layout: 'alternating', sm_image: 'alt', sm_bar: 'rule' }
            },
            {
                name: 'quiet', label: gettext('Quiet Essay'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Calm serif'), set: { sm_image: 'right' } },
                    { id: 'text-only', label: gettext('Text only'), set: { sm_image: 'none' } }
                ],
                set: { sm_layout: 'quiet', sm_bar: 'none', sm_title: 'medium', sm_pcolor: 'light', sm_mcolor: 'lighter', sm_dot: 'off', sm_tag: 'off', sm_read: 'dim' }
            },
            {
                name: 'digest', label: gettext('Digest Stack'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Dossier cards') },
                    { id: 'flat', label: gettext('Flat cards') }
                ],
                set: { sm_layout: 'digest', sm_bar: 'none' }
            },
            {
                name: 'broadsheet', label: gettext('Broadsheet'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Front page 2/3+1/3'), set: { sm_image: 'top', sm_bar: 'none' } },
                    { id: 'sunday', label: gettext('Sunday 1-2-1-2'), set: { sm_image: 'alt', sm_bar: 'rule', sm_tag: 'off' } }
                ],
                set: { sm_layout: 'broadsheet', sm_image: 'top', sm_bar: 'none', sm_size: 'l' }
            },
            {
                name: 'review', label: gettext('Literary Review'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Centered italic') },
                    { id: 'upright', label: gettext('Classic upright') }
                ],
                set: { sm_layout: 'review', sm_image: 'top', sm_bar: 'none', sm_title: 'regular', sm_size: 'l', sm_dot: 'off' }
            },
            {
                name: 'index', label: gettext('Editorial Index'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Monocle 01–06') },
                    { id: 'tinted-idx', label: gettext('Site-tinted digits') }
                ],
                set: { sm_layout: 'index', sm_bar: 'none' }
            },
            {
                name: 'swiss', label: gettext('Swiss Issue'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Black ink badge') },
                    { id: 'accent-tag', label: gettext('Site-color badge') }
                ],
                set: { sm_layout: 'swiss', sm_image: 'top', sm_bar: 'none', sm_title: 'bold', sm_size: 'l', sm_dot: 'off' }
            },
            {
                name: 'masthead', label: gettext('Masthead'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Soft tinted band') },
                    { id: 'solid-band', label: gettext('Solid color band') }
                ],
                set: { sm_layout: 'masthead', sm_bar: 'none', sm_size: 'l' }
            },
            {
                name: 'tinted', label: gettext('Tinted Spread'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('1-2-2 wash') },
                    { id: 'even-2', label: gettext('Even 2-up') }
                ],
                set: { sm_layout: 'tinted', sm_bar: 'none', sm_tag: 'off' }
            },
            {
                name: 'pullcard', label: gettext('Color Pull-Card'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Photo right') },
                    { id: 'left-photo', label: gettext('Photo left') }
                ],
                set: { sm_layout: 'pullcard', sm_bar: 'spine', sm_tag: 'off' }
            },
            {
                name: 'cover', label: gettext('Cover Story'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('1-2-2 cinema') },
                    { id: 'even-cinema', label: gettext('Even 2-up') }
                ],
                set: { sm_layout: 'cover', sm_image: 'top', sm_bar: 'none', sm_size: 'l', sm_preview: 'medium' }
            },
            {
                name: 'mosaic', label: gettext('Flipboard Mosaic'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Split hero 1-2-3') },
                    { id: 'stack-hero', label: gettext('Full-width hero') }
                ],
                set: { sm_layout: 'mosaic', sm_image: 'top', sm_bar: 'none', sm_preview: 'medium' }
            },
            {
                name: 'overlap', label: gettext('Overlapping Card'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('With seam pill'), set: { sm_tag: 'on' } },
                    { id: 'no-pill', label: gettext('Clean card'), set: { sm_tag: 'off' } }
                ],
                set: { sm_layout: 'overlap', sm_image: 'top', sm_bar: 'none', sm_size: 'l' }
            },
            {
                name: 'lookbook', label: gettext('Lookbook'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Gallery paper') },
                    { id: 'dark-mat', label: gettext('Dark gallery') }
                ],
                set: { sm_layout: 'lookbook', sm_image: 'alt', sm_bar: 'none', sm_title: 'regular', sm_size: 'l', sm_dot: 'off' }
            }
        ];

        // ---- 4. Grid (15 Styles) ----
        var grid_styles = [
            {
                name: 'standard', label: gettext('Standard'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Inset bar'), set: { sg_bar: 'inset', sg_aspect: '16x10' } },
                    { id: 'top-rail', label: gettext('Top rail'), set: { sg_bar: 'rail', sg_aspect: '16x9', sg_title: 'bold', sg_tag: 'on' } }
                ],
                set: { sg_card: 'standard', sg_bar: 'inset' }
            },
            {
                name: 'sidecar', label: gettext('Sidecar'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Wide split') },
                    { id: '2-col', label: gettext('Compact 2-up') }
                ],
                set: { sg_card: 'sidecar', sg_bar: 'none', sg_aspect: '4x3', sg_preview: 'small' }
            },
            {
                name: 'framed', label: gettext('Framed'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Concentric card'), set: { sg_aspect: '16x10', sg_preview: 'medium' } },
                    { id: 'gallery-mat', label: gettext('Gallery Mat'), set: { sg_aspect: '4x3', sg_preview: 'title', sg_author: 'off' } }
                ],
                set: { sg_card: 'framed', sg_bar: 'none', sg_pcolor: 'light' }
            },
            {
                name: 'borderless', label: gettext('Borderless'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('16:10 floating'), set: { sg_aspect: '16x10' } },
                    { id: 'square', label: gettext('Square crop'), set: { sg_aspect: 'square' } }
                ],
                set: { sg_card: 'borderless', sg_bar: 'none', sg_site: 'off', sg_author: 'off', sg_pcolor: 'light' }
            },
            {
                name: 'bento', label: gettext('Bento Tile'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Corner right') },
                    { id: 'left-thumb', label: gettext('Corner left') }
                ],
                set: { sg_card: 'bento', sg_bar: 'none', sg_aspect: 'square', sg_preview: 'large' }
            },
            {
                name: 'gazette', label: gettext('Gazette'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Open broadsheet') },
                    { id: 'boxed', label: gettext('Ruled card') }
                ],
                set: { sg_card: 'gazette', sg_bar: 'none', sg_title: 'bold', sg_size: 'l', sg_tag: 'on' }
            },
            {
                name: 'folio', label: gettext('Folio'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Muted digits') },
                    { id: 'tinted-num', label: gettext('Site-tinted digits') }
                ],
                set: { sg_card: 'folio', sg_bar: 'none', sg_title: 'bold', sg_aspect: '4x3', sg_author: 'off', sg_tag: 'on' }
            },
            {
                name: 'ledger', label: gettext('Ledger'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Neutral header') },
                    { id: 'tinted-band', label: gettext('Site-tinted header') }
                ],
                set: { sg_card: 'ledger', sg_bar: 'none', sg_aspect: '16x9', sg_author: 'off' }
            },
            {
                name: 'terminal', label: gettext('Terminal'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Dashed wire') },
                    { id: 'solid', label: gettext('Solid hairline') }
                ],
                set: { sg_card: 'terminal', sg_bar: 'none', sg_aspect: '16x9', sg_size: 's', sg_pcolor: 'light', sg_tag: 'on' }
            },
            {
                name: 'tinted', label: gettext('Tinted'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Hue wash') },
                    { id: 'accent-border', label: gettext('Accent border') }
                ],
                set: { sg_card: 'tinted', sg_bar: 'none', sg_tag: 'on' }
            },
            {
                name: 'poster', label: gettext('Poster Block'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Bottom masthead') },
                    { id: 'full-poster', label: gettext('All full-color') }
                ],
                set: { sg_card: 'poster', sg_bar: 'none', sg_title: 'bold', sg_aspect: '16x9', sg_author: 'off' }
            },
            {
                name: 'colorhead', label: gettext('Color Header'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Soft tinted top') },
                    { id: 'solid-top', label: gettext('Saturated top') }
                ],
                set: { sg_card: 'colorhead', sg_bar: 'none', sg_title: 'bold', sg_aspect: '16x10', sg_preview: 'small' }
            },
            {
                name: 'cover', label: gettext('Cover'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Dark scrim') },
                    { id: 'duotone', label: gettext('Site duotone') }
                ],
                set: { sg_card: 'cover', sg_bar: 'none', sg_site: 'off', sg_title: 'bold', sg_size: 'l', sg_preview: 'title' }
            },
            {
                name: 'glass', label: gettext('Split Glass'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Theme glass') },
                    { id: 'dark-glass', label: gettext('Smoked glass') }
                ],
                set: { sg_card: 'glass', sg_bar: 'none', sg_title: 'bold', sg_preview: 'small', sg_author: 'off' }
            },
            {
                name: 'polaroid', label: gettext('Polaroid'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Straight mat') },
                    { id: 'tilted', label: gettext('Subtle tilt') }
                ],
                set: { sg_card: 'polaroid', sg_bar: 'none', sg_aspect: '4x3', sg_preview: 'title', sg_author: 'off' }
            }
        ];

        // ---- 5. Story Detail Header (17 Styles) ----
        var detail_styles = [
            {
                name: 'standard', label: gettext('Standard'), group: 'newsblur',
                variants: [
                    { id: 'default', label: gettext('Classic gradient'), set: { sd_tsize: 'm', sd_meta: 'inline', sd_bar_size: 'slim', sd_bar_date: 'off' } },
                    { id: 'band', label: gettext('Flat band'), set: { sd_tsize: 'l', sd_meta: 'author', sd_bar_size: 'tall', sd_bar_date: 'on' } }
                ],
                set: { sd_header: 'standard', sd_tweight: 'bold', sd_tags: 'pill', sd_tint: 'none', sd_bar: 'top', sd_bar_color: 'rich', sd_bar_size: 'slim', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'off', sd_bar_date: 'off' }
            },
            {
                name: 'reader', label: gettext('Reader'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Clean hairline'), set: { sd_tsize: 'xl', sd_tweight: 'bold', sd_msize: 'm', sd_tagsat: 'line', sd_bar: 'scroll', sd_bar_size: 'regular', sd_bar_title: 'on', sd_bar_date: 'off' } },
                    { id: 'ledger', label: gettext('Compact ledger'), set: { sd_tsize: 's', sd_tweight: 'bold', sd_msize: 's', sd_tagsat: 'inline', sd_bar: 'top', sd_bar_size: 'slim', sd_bar_title: 'off', sd_bar_date: 'on' } }
                ],
                set: { sd_header: 'reader', sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'hash', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'byline', label: gettext('Byline'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Round avatar') },
                    { id: 'emblem', label: gettext('Squircle emblem') }
                ],
                set: { sd_header: 'byline', sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'medium', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'quiet', label: gettext('Quiet'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Centered essay') },
                    { id: 'left-aligned', label: gettext('Left-aligned') }
                ],
                set: { sd_header: 'quiet', sd_tsize: 'xl', sd_tweight: 'regular', sd_tcolor: 'dark', sd_msize: 's', sd_mcolor: 'lighter', sd_showtags: 'off', sd_tags: 'hash', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'terminal', label: gettext('Terminal'), group: 'plain',
                variants: [
                    { id: 'default', label: gettext('Dashed rule') },
                    { id: 'boxed', label: gettext('Inset spec box') }
                ],
                set: { sd_header: 'terminal', sd_tweight: 'medium', sd_msize: 's', sd_tags: 'hash', sd_tint: 'dark', sd_bar: 'top', sd_bar_color: 'dark', sd_bar_size: 'slim', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'on' }
            },
            {
                name: 'gazette', label: gettext('Gazette'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Double rule') },
                    { id: 'single-rule', label: gettext('Hairline rule') }
                ],
                set: { sd_header: 'gazette', sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'caps', sd_tags: 'caps', sd_gweight: 'bold', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'on' }
            },
            {
                name: 'section', label: gettext('Section'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Tag square') },
                    { id: 'pill', label: gettext('Pill kicker') }
                ],
                set: { sd_header: 'section', sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'caps', sd_tint: 'none', sd_bar: 'top', sd_bar_color: 'medium', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'margin', label: gettext('Margin'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Vertical divider') },
                    { id: 'no-rule', label: gettext('Open margin') }
                ],
                set: { sd_header: 'margin', sd_tsize: 'l', sd_tweight: 'bold', sd_msize: 's', sd_tags: 'caps', sd_gweight: 'bold', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'on' }
            },
            {
                name: 'dateline', label: gettext('Dateline'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('Outlined leaf') },
                    { id: 'filled-leaf', label: gettext('Filled leaf') }
                ],
                set: { sd_header: 'dateline', sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'hash', sd_tint: 'none', sd_bar: 'top', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'off', sd_bar_date: 'on' }
            },
            {
                name: 'dossier', label: gettext('Dossier'), group: 'print',
                variants: [
                    { id: 'default', label: gettext('4-cell spec bar') },
                    { id: 'grid-2x2', label: gettext('2×2 grid') }
                ],
                set: { sd_header: 'dossier', sd_tsize: 'xl', sd_tweight: 'bold', sd_tags: 'caps', sd_gweight: 'bold', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'soft', sd_bar_size: 'slim', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'on' }
            },
            {
                name: 'tinted', label: gettext('Tinted'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Thin top bar') },
                    { id: 'strong-bar', label: gettext('Bold top bar') }
                ],
                set: { sd_header: 'tinted', sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline', sd_tint: 'light', sd_bar: 'top', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'poster', label: gettext('Poster'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Site gradient'), set: { sd_tags: 'pill' } },
                    { id: 'night', label: gettext('Night'), set: { sd_tags: 'outline' } }
                ],
                set: { sd_header: 'poster', sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'pill', sd_tint: 'dark', sd_bar: 'scroll', sd_bar_color: 'dark', sd_bar_size: 'tall', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'spine', label: gettext('Spine'), group: 'color',
                variants: [
                    { id: 'default', label: gettext('Full edge bar') },
                    { id: 'inset', label: gettext('Inset bar') }
                ],
                set: { sd_header: 'spine', sd_tsize: 'l', sd_tweight: 'bold', sd_tags: 'outline', sd_tint: 'light', sd_bar: 'top', sd_bar_color: 'soft', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'cover', label: gettext('Cover'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Full-bleed photo') },
                    { id: 'tall', label: gettext('Tall cinema') }
                ],
                set: { sd_header: 'cover', sd_tsize: 'l', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'pill', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'dark', sd_bar_size: 'tall', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'card', label: gettext('Card'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Square thumb') },
                    { id: 'wide-thumb', label: gettext('Landscape thumb') }
                ],
                set: { sd_header: 'card', sd_tweight: 'bold', sd_tags: 'pill', sd_tint: 'none', sd_bar: 'top', sd_bar_color: 'medium', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            },
            {
                name: 'splithero', label: gettext('Split Hero'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('Photo right') },
                    { id: 'photo-left', label: gettext('Photo left') }
                ],
                set: { sd_header: 'splithero', sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'caps', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'medium', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'on' }
            },
            {
                name: 'overlap', label: gettext('Overlap'), group: 'picture',
                variants: [
                    { id: 'default', label: gettext('With seam pill'), set: { sd_showtags: 'on' } },
                    { id: 'no-pill', label: gettext('Clean sheet') }
                ],
                set: { sd_header: 'overlap', sd_tsize: 'xl', sd_tweight: 'bold', sd_meta: 'author', sd_tags: 'outline', sd_tint: 'none', sd_bar: 'scroll', sd_bar_color: 'rich', sd_bar_size: 'regular', sd_bar_icon: 'on', sd_bar_site: 'on', sd_bar_title: 'on', sd_bar_date: 'off' }
            }
        ];

        var all_variants = function (styles) {
            return _.uniq(['default'].concat(_.flatten(_.map(styles, function (s) {
                return _.pluck(s.variants || [], 'id');
            }))));
        };

        var split_pref_map = {
            show_content_preview: 'ss_content_preview',
            image_preview: 'ss_image_preview',
            list_style: 'ss_list_style',
            story_title_density: 'ss_density',
            story_title_size: 'ss_font_size',
            feed_font: 'ss_font'
        };
        var map_split_set = function (set_obj) {
            if (!set_obj) return undefined;
            var out = {};
            _.each(set_obj, function (val, key) {
                if (key in split_pref_map) {
                    out[split_pref_map[key]] = val;
                } else if (key.indexOf('st_') === 0) {
                    out['ss_' + key.slice(3)] = val;
                } else {
                    out[key] = val;
                }
            });
            return out;
        };
        var split_styles = _.map(title_styles, function (style) {
            return _.extend({}, style, {
                set: map_split_set(style.set),
                variants: _.map(style.variants || [], function (variant) {
                    return variant.set ? _.extend({}, variant, { set: map_split_set(variant.set) }) : _.clone(variant);
                })
            });
        });
        var linear_legacy_styles = {
            front: { style: 'gazette', variant: 'front-page' },
            banner: { style: 'card', variant: 'banner' },
            minimal: { style: 'wire', variant: 'default' },
            reader: { style: 'standard', variant: 'default' },
            quiet: { style: 'standard', variant: 'default' },
            headline: { style: 'standard', variant: 'default' },
            magazine: { style: 'standard', variant: 'default' },
            large: { style: 'standard', variant: 'default' },
            soft: { style: 'standard', variant: 'default' },
            compact: { style: 'standard', variant: 'default' }
        };

        this._areas = {
            feeds: {
                label: gettext('Feeds'),
                prefix: 'fl',
                style_key: 'list',
                style_pref: 'fl_list',
                variant_key: 'variant',
                variant_pref: 'fl_variant',
                note: gettext('The font is shared with story titles.'),
                styles: feed_styles,
                presets: feed_styles,
                style_groups: feed_families,
                preset_groups: feed_families,
                legacy_styles: {
                    airy: { style: 'standard', variant: 'default' },
                    rounded: { style: 'standard', variant: 'round' },
                    quiet: { style: 'standard', variant: 'plain' }
                },
                internal_settings: [
                    { key: 'list', def: 'standard', values: _.pluck(feed_styles, 'name') },
                    { key: 'variant', def: 'default', values: all_variants(feed_styles) },
                    { key: 'ssize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'scolor', def: 'dark', values: tones },
                    { key: 'folders', def: 'regular', values: ['regular', 'caps'] },
                    { key: 'fsize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'fcolor', def: 'gray', values: tones },
                    { key: 'fweight', def: 'bold', values: _.pluck(weights, 0) },
                    { key: 'csize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'ccolor', def: 'black', values: tones },
                    { key: 'cweight', def: 'bold', values: _.pluck(weights, 0) }
                ],
                groups: [
                    { title: gettext('Customize'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'favicons', def: 'on', label: gettext('Site icons'), icon: 'favicon' },
                            { key: 'foldericons', def: 'on', label: gettext('Folder icons'), icon: 'folder' },
                            { key: 'lines', def: 'one', on_value: 'two', off_value: 'one', label: gettext('Two-line names'), icon: 'title' }
                        ] },
                        { key: 'counts', def: 'square', spectrum: true, label: gettext('Counts'), icon: 'counts', options: [
                            ['hidden', gettext('Hide'), null, false, null, true],
                            ['plain', gettext('Plain')],
                            ['square', gettext('Square')],
                            ['round', gettext('Round')]
                        ] },
                        { key: 'sweight', def: 'bold', spectrum: true, label: gettext('Weight'), icon: 'weight', options: weights },
                        feed_density,
                        feed_size,
                        feed_font
                    ] }
                ]
            },
            split: {
                label: gettext('Story titles'),
                prefix: 'ss',
                tab: 'titles',
                style_key: 'row',
                style_pref: 'ss_row',
                variant_key: 'variant',
                variant_pref: 'ss_variant',
                styles: split_styles,
                presets: split_styles,
                style_groups: story_families,
                preset_groups: story_families,
                legacy_styles: linear_legacy_styles,
                internal_settings: [
                    { key: 'row', def: 'standard', values: _.pluck(split_styles, 'name') },
                    { key: 'variant', def: 'default', values: all_variants(split_styles) },
                    { key: 'size', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'color', def: 'black', values: tones },
                    { key: 'meta', def: 'site', values: ['site', 'quiet', 'time', 'caps'] },
                    { key: 'msize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'mcolor', def: 'light', values: tones },
                    { key: 'mweight', def: 'regular', values: _.pluck(weights, 0) },
                    { key: 'psize', def: 's', values: _.pluck(sizes, 0) },
                    { key: 'pweight', def: 'regular', values: _.pluck(weights, 0) },
                    { key: 'image', def: 'tall', values: ['tall', 'square', 'wide'] },
                    { key: 'bar', def: 'inset', values: ['inset', 'bar', 'two-tone', 'hair', 'none'] },
                    { pref: 'ss_image_preview', def: 'small-right', inherit: 'image_preview', reset: true, values: ['none', 'small-left', 'large-left', 'large-right', 'small-right'] },
                    { pref: 'ss_list_style', def: 'stacked', inherit: 'list_style', values: ['stacked', 'single'] }
                ],
                groups: [
                    { title: gettext('Customize'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'siteicon', def: 'on', label: gettext('Site icon'), icon: 'favicon' },
                            { key: 'site', def: 'on', label: gettext('Site name'), icon: 'site' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Date'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread dot'), icon: 'dot' }
                        ] },
                        { key: 'place', def: 'below', spectrum: true, label: gettext('Byline'), icon: 'place', options: byline_places },
                        { key: 'order', def: 'author-date', spectrum: true, label: gettext('Order'), icon: 'order', options: byline_orders },
                        { pref: 'ss_content_preview', def: 'medium', inherit: 'show_content_preview', reset: true, spectrum: true, label: gettext('Preview'), icon: 'preview', options: preview_lengths },
                        preview_color,
                        { virtual: 'ss_image_tier', spectrum: true, label: gettext('Image'), icon: 'image', options: [
                            ['none', gettext('Hide'), null, false, null, true],
                            ['small', gettext('Small')],
                            ['medium', gettext('Medium')],
                            ['large', gettext('Large')]
                        ] },
                        { virtual: 'ss_image_side', spectrum: true, label: gettext('Image side'), icon: 'position', options: [
                            ['left', start_label],
                            ['right', end_label]
                        ] },
                        { key: 'title', def: 'bold', spectrum: true, label: gettext('Title'), icon: 'weight', options: weights },
                        { key: 'read', def: 'dim', spectrum: true, label: gettext('Read stories'), icon: 'read', options: read_styles },
                        split_density,
                        split_size,
                        split_font,
                        { pref: 'story_pane_anchor', keep_on_preset: true, update: 'update_story_titles_pane', spectrum: true, label: gettext('Position'), icon: 'pane', options: [
                            ['west', start_label, rtl ? 'pane-east' : 'pane-west'],
                            ['north', gettext('Top'), 'pane-north'],
                            ['south', gettext('Bottom'), 'pane-south']
                        ] },
                        { key: 'column', def: 'full', keep_on_preset: true, spectrum: true, label: gettext('Column'), icon: 'position', options: column_options }
                    ] }
                ]
            },
            titles: {
                label: gettext('Story titles'),
                prefix: 'st',
                style_key: 'row',
                style_pref: 'st_row',
                variant_key: 'variant',
                variant_pref: 'st_variant',
                styles: title_styles,
                presets: title_styles,
                style_groups: story_families,
                preset_groups: story_families,
                legacy_styles: linear_legacy_styles,
                internal_settings: [
                    { key: 'row', def: 'standard', values: _.pluck(title_styles, 'name') },
                    { key: 'variant', def: 'default', values: all_variants(title_styles) },
                    { key: 'size', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'color', def: 'black', values: tones },
                    { key: 'meta', def: 'site', values: ['site', 'quiet', 'time', 'caps'] },
                    { key: 'msize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'mcolor', def: 'light', values: tones },
                    { key: 'mweight', def: 'regular', values: _.pluck(weights, 0) },
                    { key: 'psize', def: 's', values: _.pluck(sizes, 0) },
                    { key: 'pweight', def: 'regular', values: _.pluck(weights, 0) },
                    { key: 'image', def: 'tall', values: ['tall', 'square', 'wide'] },
                    { key: 'bar', def: 'inset', values: ['inset', 'bar', 'two-tone', 'hair', 'none'] },
                    { pref: 'image_preview', def: 'small-right', reset: true, values: ['none', 'small-left', 'large-left', 'large-right', 'small-right'] },
                    { pref: 'list_style', def: 'stacked', values: ['stacked', 'single'] }
                ],
                groups: [
                    { title: gettext('Customize'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'siteicon', def: 'on', label: gettext('Site icon'), icon: 'favicon' },
                            { key: 'site', def: 'on', label: gettext('Site name'), icon: 'site' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Date'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread dot'), icon: 'dot' }
                        ] },
                        { key: 'place', def: 'below', spectrum: true, label: gettext('Byline'), icon: 'place', options: byline_places },
                        { key: 'order', def: 'author-date', spectrum: true, label: gettext('Order'), icon: 'order', options: byline_orders },
                        { pref: 'show_content_preview', def: 'medium', reset: true, spectrum: true, label: gettext('Preview'), icon: 'preview', options: preview_lengths },
                        preview_color,
                        { virtual: 'st_image_tier', spectrum: true, label: gettext('Image'), icon: 'image', options: [
                            ['none', gettext('Hide'), null, false, null, true],
                            ['small', gettext('Small')],
                            ['medium', gettext('Medium')],
                            ['large', gettext('Large')]
                        ] },
                        { virtual: 'st_image_side', spectrum: true, label: gettext('Image side'), icon: 'position', options: [
                            ['left', start_label],
                            ['right', end_label]
                        ] },
                        { key: 'title', def: 'bold', spectrum: true, label: gettext('Title'), icon: 'weight', options: weights },
                        { key: 'read', def: 'dim', spectrum: true, label: gettext('Read stories'), icon: 'read', options: read_styles },
                        title_density,
                        title_size,
                        feed_font,
                        { key: 'column', def: 'full', keep_on_preset: true, spectrum: true, label: gettext('Column'), icon: 'position', options: column_options }
                    ] }
                ]
            },
            magazine: {
                label: gettext('Story titles'),
                prefix: 'sm',
                tab: 'titles',
                style_key: 'layout',
                style_pref: 'sm_layout',
                variant_key: 'variant',
                variant_pref: 'sm_variant',
                styles: magazine_styles,
                presets: magazine_styles,
                style_groups: story_families,
                preset_groups: story_families,
                legacy_styles: {
                    showcase: { style: 'standard', variant: 'top-hero' },
                    sunday: { style: 'broadsheet', variant: 'sunday' }
                },
                internal_settings: [
                    { key: 'layout', def: 'standard', values: _.pluck(magazine_styles, 'name') },
                    { key: 'variant', def: 'default', values: all_variants(magazine_styles) },
                    { key: 'image', def: 'right', values: ['none', 'top', 'left', 'right', 'alt'] },
                    { key: 'bar', def: 'inset', values: ['inset', 'rule', 'spine', 'none'] },
                    { key: 'color', def: 'black', values: tones },
                    { key: 'msize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'mcolor', def: 'light', values: tones },
                    { key: 'psize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'pcolor', def: 'dark', values: tones }
                ],
                groups: [
                    { title: gettext('Customize'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'siteicon', def: 'on', label: gettext('Site icon'), icon: 'favicon' },
                            { key: 'site', def: 'on', label: gettext('Site name'), icon: 'site' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Date'), icon: 'clock' },
                            { key: 'dot', def: 'on', label: gettext('Unread dot'), icon: 'dot' },
                            { key: 'tag', def: 'on', label: gettext('Tag'), icon: 'tags' }
                        ] },
                        { key: 'preview', def: 'large', spectrum: true, label: gettext('Preview'), icon: 'preview', options: preview_lengths },
                        { virtual: 'sm_image_toggle', spectrum: true, label: gettext('Image'), icon: 'image', options: [
                            ['none', gettext('Hide'), null, false, null, true],
                            ['show', gettext('Show')]
                        ] },
                        { key: 'title', def: 'bold', spectrum: true, label: gettext('Title'), icon: 'weight', options: weights },
                        { key: 'read', def: 'dim', spectrum: true, label: gettext('Read stories'), icon: 'read', options: read_styles },
                        { key: 'spacing', def: 'comfortable', inherit: 'density', spectrum: true, label: gettext('Density'), icon: 'density', options: densities },
                        { key: 'column', def: 'center', keep_on_preset: true, spectrum: true, label: gettext('Column'), icon: 'position', options: [
                            ['left', start_label], ['center', gettext('Center')], ['right', end_label], ['wide', gettext('Wide')]
                        ] },
                        { key: 'size', def: 'm', spectrum: true, label: gettext('Size'), icon: 'size', options: sizes },
                        feed_font
                    ] }
                ]
            },
            grid: {
                label: gettext('Story titles'),
                prefix: 'sg',
                tab: 'titles',
                style_key: 'card',
                style_pref: 'sg_card',
                variant_key: 'variant',
                variant_pref: 'sg_variant',
                styles: grid_styles,
                presets: grid_styles,
                style_groups: story_families,
                preset_groups: story_families,
                legacy_styles: {
                    top_rail: { style: 'standard', variant: 'top-rail' },
                    compact: { style: 'standard', variant: 'default' },
                    spine: { style: 'standard', variant: 'default' },
                    gallery: { style: 'framed', variant: 'gallery-mat' }
                },
                internal_settings: [
                    { key: 'card', def: 'standard', values: _.pluck(grid_styles, 'name') },
                    { key: 'variant', def: 'default', values: all_variants(grid_styles) },
                    { key: 'bar', def: 'inset', values: ['inset', 'rail', 'spine', 'none'] },
                    { key: 'dot', def: 'on', values: ['on', 'off'] },
                    { key: 'height', def: 'auto', keep_on_preset: true, values: ['auto', 'short', 'medium', 'tall'] },
                    { key: 'color', def: 'black', values: tones },
                    { key: 'msize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'mcolor', def: 'light', values: tones },
                    { key: 'psize', def: 's', values: _.pluck(sizes, 0) },
                    { key: 'pcolor', def: 'gray', values: tones }
                ],
                groups: [
                    { title: gettext('Customize'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'siteicon', def: 'on', label: gettext('Site icon'), icon: 'favicon' },
                            { key: 'site', def: 'on', label: gettext('Site name'), icon: 'site' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' },
                            { key: 'time', def: 'on', label: gettext('Date'), icon: 'clock' },
                            { key: 'tag', def: 'off', label: gettext('Tag'), icon: 'tags' }
                        ] },
                        { key: 'preview', def: 'medium', spectrum: true, label: gettext('Preview'), icon: 'preview', options: preview_lengths },
                        { key: 'aspect', def: '16x10', spectrum: true, label: gettext('Image'), icon: 'image', options: [
                            ['none', gettext('Hide'), null, false, null, true],
                            ['16x9', '16:9'], ['16x10', '16:10'], ['4x3', '4:3'], ['square', '1:1']
                        ] },
                        { key: 'title', def: 'bold', spectrum: true, label: gettext('Title'), icon: 'weight', options: weights },
                        { key: 'read', def: 'dim', spectrum: true, label: gettext('Read stories'), icon: 'read', options: read_styles },
                        { key: 'spacing', def: 'comfortable', inherit: 'density', spectrum: true, label: gettext('Density'), icon: 'density', options: densities },
                        { key: 'cols', def: 'auto', keep_on_preset: true, spectrum: true, label: gettext('Columns'), icon: 'grid', options: [
                            ['auto', gettext('Auto')], ['1', '1'], ['2', '2'], ['3', '3'], ['4', '4']
                        ] },
                        { key: 'size', def: 'm', spectrum: true, label: gettext('Size'), icon: 'size', options: sizes },
                        feed_font
                    ] }
                ]
            },
            detail: {
                label: gettext('Story'),
                prefix: 'sd',
                style_key: 'header',
                style_pref: 'sd_header',
                variant_key: 'variant',
                variant_pref: 'sd_variant',
                note: this.premium_note(),
                styles: detail_styles,
                presets: detail_styles,
                style_groups: story_families,
                preset_groups: story_families,
                legacy_styles: {
                    band: { style: 'standard', variant: 'band' },
                    ledger: { style: 'reader', variant: 'ledger' },
                    emblem: { style: 'byline', variant: 'emblem' },
                    night: { style: 'poster', variant: 'night' },
                    front: { style: 'splithero', variant: 'default' },
                    longform: { style: 'quiet', variant: 'default' },
                    bold: { style: 'standard', variant: 'default' },
                    magazine: { style: 'standard', variant: 'default' },
                    minimal: { style: 'standard', variant: 'default' }
                },
                internal_settings: [
                    { key: 'header', def: 'standard', values: _.pluck(detail_styles, 'name') },
                    { key: 'variant', def: 'default', values: all_variants(detail_styles) },
                    { key: 'tsize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'tcolor', def: 'black', values: tones },
                    { key: 'meta', def: 'inline', values: ['inline', 'author', 'stacked', 'caps'] },
                    { key: 'msize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'mcolor', def: 'light', values: tones },
                    { key: 'mweight', def: 'regular', values: _.pluck(weights, 0) },
                    { key: 'showtags', def: 'on', values: ['on', 'off'] },
                    { key: 'tags', def: 'pill', values: ['pill', 'outline', 'hash', 'caps', 'link'] },
                    { key: 'tagsat', def: 'line', values: ['line', 'inline'] },
                    { key: 'gsize', def: 'm', values: _.pluck(sizes, 0) },
                    { key: 'gcolor', def: 'gray', values: tones },
                    { key: 'gweight', def: 'regular', values: _.pluck(weights, 0) },
                    { key: 'related', def: 'hover', values: ['hover', 'always', 'arrow'] },
                    { key: 'actions', def: 'soft', values: ['soft', 'round', 'pill', 'ios'] },
                    { key: 'actionsize', def: 'small', values: ['small', 'regular'] },
                    { key: 'labels', def: 'on', values: ['on', 'off'] }
                ],
                groups: [
                    { title: gettext('Customize Header'), controls: [
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'date', def: 'on', label: gettext('Date'), icon: 'clock' },
                            { key: 'author', def: 'on', label: gettext('Author'), icon: 'author' }
                        ] },
                        { virtual: 'sd_tags_tier', spectrum: true, label: gettext('Tags'), icon: 'tags', options: [
                            ['off', gettext('Hide'), null, false, null, true],
                            ['hash', '#tags'],
                            ['outline', gettext('Outlined')],
                            ['caps', gettext('Caps')],
                            ['pill', gettext('Filled')]
                        ] },
                        { key: 'tweight', def: 'bold', spectrum: true, label: gettext('Title'), icon: 'weight', options: weights },
                        { key: 'spacing', def: 'comfortable', spectrum: true, label: gettext('Header pad'), icon: 'density', options: densities },
                        { key: 'tint', def: 'none', spectrum: true, label: gettext('Tint'), icon: 'tint', options: [
                            ['none', gettext('No tint'), null, false, null, true],
                            ['light', gettext('Light tint')],
                            ['dark', gettext('Dark tint')]
                        ] }
                    ] },
                    { title: gettext('Customize Story'), controls: [
                        { pref: 'story_size', def: 'm', update: 'update_story_font_size', spectrum: true, label: gettext('Text size'), icon: 'size', options: sizes },
                        { pref: 'story_line_spacing', def: 'm', update: 'update_line_spacing', spectrum: true, label: gettext('Line space'), icon: 'leading', options: [
                            ['xs', gettext('Tight')], ['s', gettext('Snug')], ['m', gettext('Normal')], ['l', gettext('Loose')], ['xl', gettext('Airy')]
                        ] },
                        { key: 'image_scale', def: '100', keep_on_preset: true, spectrum: true, label: gettext('Image size'), icon: 'image', options: [
                            ['25', '25%'], ['50', '50%'], ['75', '75%'], ['100', '100%']
                        ] },
                        { pref: 'story_styling', keep_on_preset: true, update: 'update_font_family', label: gettext('Font'), icon: 'font', wraps: true, options: [
                            ['sans-serif', 'Helvetica'], ['serif', 'Palatino'], ['gotham', 'Gotham Narrow', null, true],
                            ['sentinel', 'Sentinel', null, true], ['whitney', 'Whitney', null, true], ['chronicle', 'Chronicle', null, true]
                        ] },
                        { label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'lede', def: 'off', label: gettext('Larger lede'), icon: 'lede' }
                        ] },
                        { pref: 'story_position', keep_on_preset: true, update: 'update_story_position', spectrum: true, label: gettext('Position'), icon: 'position', options: [
                            ['stretch', gettext('Full')], ['left', start_label], ['center', gettext('Center')], ['right', end_label]
                        ] }
                    ] },
                    { title: gettext('Feed bar'), key: 'feedbar', controls: [
                        { key: 'bar', def: 'top', spectrum: true, label: gettext('Sticky'), icon: 'sticky', options: [
                            ['off', gettext('Off'), null, false, null, true],
                            ['scroll', gettext('On scroll')],
                            ['top', gettext('Top')]
                        ] },
                        { key: 'bar_color', def: 'rich', spectrum: true, label: gettext('Color'), icon: 'tint', options: [
                            ['soft', gettext('Soft')],
                            ['medium', gettext('Medium')],
                            ['rich', gettext('Rich')],
                            ['dark', gettext('Dark')]
                        ] },
                        { key: 'bar_size', def: 'slim', spectrum: true, label: gettext('Height'), icon: 'density', options: [
                            ['slim', gettext('Slim')],
                            ['regular', gettext('Regular')],
                            ['tall', gettext('Tall')]
                        ] },
                        { control_key: 'sd_bar_show', label: gettext('Show'), icon: 'show', toggles: [
                            { key: 'bar_icon', def: 'on', label: gettext('Site icon'), icon: 'favicon' },
                            { key: 'bar_site', def: 'on', label: gettext('Site name'), icon: 'site' },
                            { key: 'bar_title', def: 'off', label: gettext('Story title'), icon: 'title' },
                            { key: 'bar_date', def: 'off', label: gettext('Date'), icon: 'clock' }
                        ] }
                    ] },
                    { title: gettext('Actions'), controls: [
                        { key: 'actionrest', def: 'ghost', keep_on_preset: true, spectrum: true, label: gettext('At rest'), icon: 'read-fade', options: [
                            ['ghost', gettext('Ghost')], ['faded', gettext('Faded')], ['full', gettext('Full')]
                        ] },
                        { label: gettext('Buttons'), icon: 'actions', switches: _.map({
                            email: gettext('Email'), save: gettext('Save'), train: gettext('Train'),
                            share: gettext('Share'), related: gettext('Related'), ask_ai: gettext('Ask AI'), listen: gettext('Listen')
                        }, function (label, key) {
                            return { pref: 'show_sideoption_' + key, label: label };
                        }) },
                        { label: gettext('Sharing'), icon: 'arrow', switches: _.map(sharing_services || {}, function (label, key) {
                            return { pref: 'story_share_' + key, label: label };
                        }) }
                    ] },
                    { title: gettext('Split layout'), layout: 'split', controls: [
                        { pref: 'story_pane_anchor', keep_on_preset: true, update: 'update_story_titles_pane', label: gettext('Story titles'), icon: 'pane', options: [
                            ['west', start_label, rtl ? 'pane-east' : 'pane-west'],
                            ['north', gettext('Top'), 'pane-north'],
                            ['south', gettext('Bottom'), 'pane-south']
                        ] },
                        { pref: 'feed_view_single_story', keep_on_preset: true, update: 'update_single_story', label: gettext('Stories'), icon: 'stories', options: [
                            ['0', gettext('All stories'), 'stories-all'], ['1', gettext('Single story'), 'stories-single']
                        ] }
                    ] }
                ]
            }
        };

        var areas = this._areas;
        if (!sharing_services) this._areas = null;
        return areas;
    },

    // appearance_popover.js: every setting of an area (both visible controls and style-owned internal settings).
    settings: function (area_name) {
        var area = this.areas()[area_name];
        var settings = [];
        var seen = {};
        var push = function (entry) {
            if (seen[entry.pref]) return;
            seen[entry.pref] = true;
            entry.area = area_name;
            settings.push(entry);
        };
        _.each(area.internal_settings || [], function (item) {
            if (item.pref) {
                push({
                    pref: item.pref,
                    def: item.def,
                    values: item.values,
                    inherit: item.inherit,
                    reset: !!item.reset,
                    keep_on_preset: !!item.keep_on_preset
                });
            } else {
                push({
                    pref: area.prefix + '_' + item.key,
                    key: item.key,
                    def: item.def,
                    values: item.values,
                    own: true,
                    prefix: area.prefix,
                    keep_on_preset: !!item.keep_on_preset
                });
            }
        });
        _.each(area.groups, function (group) {
            _.each(group.controls, function (control) {
                if (control.virtual) return;
                if (control.switches) {
                    _.each(control.switches, function (item) {
                        push({ pref: item.pref, switched: true, keep_on_preset: true });
                    });
                } else if (control.toggles) {
                    _.each(control.toggles, function (toggle) {
                        var on_val = toggle.on_value || 'on';
                        var off_val = toggle.off_value || 'off';
                        push({
                            pref: area.prefix + '_' + toggle.key,
                            key: toggle.key,
                            def: toggle.def,
                            on_value: on_val,
                            off_value: off_val,
                            values: [on_val, off_val],
                            own: true,
                            prefix: area.prefix,
                            keep_on_preset: !!(toggle.keep_on_preset || control.keep_on_preset)
                        });
                    });
                } else if (control.key) {
                    push({
                        pref: area.prefix + '_' + control.key,
                        key: control.key,
                        def: control.def,
                        values: _.pluck(control.options, 0),
                        own: true,
                        prefix: area.prefix,
                        inherit: control.inherit,
                        keep_on_preset: !!control.keep_on_preset
                    });
                } else if (control.pref) {
                    push({
                        pref: control.pref,
                        def: control.def,
                        values: _.pluck(control.options, 0),
                        reset: !!control.reset,
                        update: control.update,
                        inherit: control.inherit,
                        keep_on_preset: !!control.keep_on_preset
                    });
                }
            });
        });
        return settings;
    },

    is_mobile: function () {
        return !!((NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.mobile) ||
            (typeof $ !== 'undefined' && $('body').hasClass('NB-mobile')));
    },

    area_for_layout: function (layout) {
        if (layout == 'grid') return 'grid';
        if (layout == 'magazine') return 'magazine';
        if (layout == 'full') return 'detail';
        if (layout == 'split' && !this.is_mobile()) return 'split';
        return 'titles';
    },

    active_titles_area: function () {
        var layout = (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) ||
            (NEWSBLUR.Preferences && NEWSBLUR.Preferences.story_layout) || 'split';
        var area = this.area_for_layout(layout);
        if (area == 'detail') return this.is_mobile() ? 'titles' : 'split';
        return area;
    },

    // appearance_popover.js: which linear row area (split vs titles/List) currently drives
    // body.NB-st-* and story title preview/image/density/size/font classes.
    active_linear_area: function (override_layout) {
        var layout = override_layout ||
            (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) ||
            (NEWSBLUR.Preferences && NEWSBLUR.Preferences.story_layout) || 'split';
        if (layout == 'split' && !this.is_mobile()) return 'split';
        return 'titles';
    },

    is_linear_area: function (area_name) {
        return area_name == 'split' || area_name == 'titles';
    },

    is_single_feed: function () {
        var reader = NEWSBLUR.reader;
        var flags = (reader && reader.flags) || {};
        return !!reader && /^\d+$/.test(reader.active_feed) && !flags.river_view && !flags.social_view;
    },

    is_titles_area: function (area_name) {
        return area_name == 'split' || area_name == 'titles' || area_name == 'magazine' || area_name == 'grid';
    },

    LINEAR_COLUMN_WIDTH: 800,

    // appearance_popover.js: reads the constrained column width from story_titles_options.css
    // so Column controls hide automatically when the titles pane is no wider than the column.
    linear_column_width: function (pane) {
        if (!pane || !window.getComputedStyle) return this.LINEAR_COLUMN_WIDTH;
        var raw = parseFloat(window.getComputedStyle(pane).getPropertyValue('--st-column-width'));
        return raw > 0 ? raw : this.LINEAR_COLUMN_WIDTH;
    },

    LINEAR_SPLIT_PREF_MAP: {
        show_content_preview: 'ss_content_preview',
        image_preview: 'ss_image_preview',
        list_style: 'ss_list_style',
        story_title_density: 'ss_density',
        story_title_size: 'ss_font_size',
        feed_font: 'ss_font'
    },

    // appearance_popover.js: reads a linear story-title pref (preview, image, density, size, font,
    // list_style) from whichever linear area (split vs titles/List) is active for override_layout,
    // or for a specific Dashboard module feed_id when it carries a per-folder/feed style override.
    linear_pref: function (canonical_key, override_layout, feed_id) {
        if (feed_id !== undefined && feed_id !== null && feed_id !== '') {
            var dash_ov = this.dashboard_linear_override(feed_id);
            if (dash_ov) {
                var ov_pref = dash_ov.area == 'split' ? (this.LINEAR_SPLIT_PREF_MAP[canonical_key] || canonical_key) : canonical_key;
                return this.effective_pref_for_override(ov_pref, dash_ov.area, dash_ov);
            }
        }
        var area_name = this.active_linear_area(override_layout);
        var pref = area_name == 'split' ? (this.LINEAR_SPLIT_PREF_MAP[canonical_key] || canonical_key) : canonical_key;
        return this.effective_pref(pref, area_name);
    },

    // appearance_popover.js: resolves a Dashboard module's per-folder/feed linear style override,
    // preferring the active linear area (split vs titles/List) and falling back to the sibling linear area.
    dashboard_linear_override: function (feed_id) {
        if (feed_id === undefined || feed_id === null || feed_id === '') return null;
        if (!NEWSBLUR.assets || !NEWSBLUR.assets.style_override) return null;
        var primary = this.active_linear_area();
        var secondary = primary == 'split' ? 'titles' : 'split';
        var area_name = primary;
        var raw = NEWSBLUR.assets.style_override(feed_id, primary);
        if (!raw || !raw.style) {
            raw = NEWSBLUR.assets.style_override(feed_id, secondary);
            if (raw && raw.style) area_name = secondary;
        }
        if (!raw || !raw.style) return null;
        var resolved = this.resolve_style_and_variant(area_name, raw.style, raw.variant);
        return { area: area_name, style: resolved.style, variant: resolved.variant };
    },

    // appearance_popover.js: the bottom-right taskbar Style button always targets Story detail styles
    // across every layout (Full, Split, List, Magazine, Grid); Story titles styles live in the header pill.
    taskbar_area: function () {
        return 'detail';
    },

    // appearance_popover.js: true when a story body is currently visible so Story detail style
    // changes can be previewed live.
    has_open_story: function () {
        var reader = NEWSBLUR.reader;
        if (!reader) return false;
        if (reader.flags && reader.flags.splash_page_frontmost) return false;
        var layout = reader.story_layout || 'split';
        if (_.contains(['list', 'magazine', 'grid'], layout)) {
            var active_story = reader.active_story;
            var title_view = active_story && active_story.get && active_story.get('selected') && active_story.story_title_view;
            return !!(title_view && (title_view.story_detail || title_view.text_view));
        }
        if (!reader.active_feed) return false;
        var stories = NEWSBLUR.assets && NEWSBLUR.assets.stories;
        return !!(stories && stories.length > 0);
    },

    make_no_story_banner: function (popover) {
        var self = this;
        var layout = (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) || 'split';
        var show_titles_link = _.contains(['list', 'magazine', 'grid'], layout) &&
            !(NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.splash_page_frontmost);
        var layout_label = this.layout_meta(layout).label;
        var $action = null;
        if (show_titles_link) {
            $action = $.make('button', {
                type: 'button',
                className: 'NB-appearance-no-story-link'
            }, interpolate(gettext('Style %(layout)s'), { layout: layout_label }, true) + ' \u2192');
            $action.on('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                if (popover && popover.switch_area) {
                    popover.switch_area(self.active_titles_area());
                }
            });
        }
        return $.make('div', { className: 'NB-appearance-no-story-banner', role: 'status' }, [
            $.make('span', { className: 'NB-appearance-no-story-text' }, [
                $(this.icon('site')),
                $.make('span', gettext('Open a story to preview Story styles'))
            ]),
            $action
        ]);
    },

    // appearance_popover.js: normalize legacy retired style names to their unified {style, variant}.
    resolve_style_and_variant: function (area_name, raw_style, raw_variant) {
        var area = this.areas()[area_name];
        var style_id = raw_style || 'standard';
        var variant_id = raw_variant || '';
        if (area.legacy_styles && area.legacy_styles[style_id]) {
            var mapped = area.legacy_styles[style_id];
            style_id = mapped.style;
            if (!variant_id || variant_id == 'default') variant_id = mapped.variant;
        }
        var style = _.find(area.styles, function (s) { return s.name == style_id; }) || area.styles[0];
        var variants = style.variants || [{ id: 'default', label: gettext('Default') }];
        var variant = _.find(variants, function (v) { return v.id == variant_id; }) || variants[0];
        return { style: style, variant: variant };
    },

    FEED_BAR_PREFS: ['sd_bar', 'sd_bar_color', 'sd_bar_size', 'sd_bar_icon', 'sd_bar_site', 'sd_bar_title', 'sd_bar_date'],

    // appearance_popover.js: style-internal settings that are not user Customize controls, plus
    // preset-owned Feed bar options so per-feed/folder style overrides always render with their
    // authentic layout, typography, and curated Feed bar defaults unless explicitly customized.
    STRUCTURAL_PREFS: {
        split: ['ss_bar', 'ss_meta', 'ss_size', 'ss_color', 'ss_mcolor', 'ss_msize', 'ss_mweight', 'ss_psize', 'ss_pweight'],
        titles: ['st_bar', 'st_meta', 'st_size', 'st_color', 'st_mcolor', 'st_msize', 'st_mweight', 'st_psize', 'st_pweight'],
        magazine: ['sm_bar', 'sm_size', 'sm_color', 'sm_mcolor', 'sm_msize', 'sm_pcolor', 'sm_psize'],
        grid: ['sg_bar', 'sg_size', 'sg_color', 'sg_mcolor', 'sg_msize', 'sg_pcolor', 'sg_psize'],
        detail: ['sd_meta', 'sd_tsize', 'sd_tcolor', 'sd_msize', 'sd_mcolor', 'sd_mweight', 'sd_gsize', 'sd_gcolor', 'sd_gweight', 'sd_tagsat',
            'sd_bar', 'sd_bar_color', 'sd_bar_size', 'sd_bar_icon', 'sd_bar_site', 'sd_bar_title', 'sd_bar_date']
    },

    PINNED_CUSTOMIZE_STORAGE_KEY: 'nb_pinned_customize_keys',

    // appearance_popover.js: tracks Customize prefs explicitly chosen by the reader per area so
    // tapping a global default value (e.g. No tint on an overridden Poster feed) takes effect.
    load_pinned_customize_keys: function () {
        if (this._pinned_customize_keys) return this._pinned_customize_keys;
        var parsed = {};
        try {
            var raw = window.localStorage && window.localStorage.getItem(this.PINNED_CUSTOMIZE_STORAGE_KEY);
            if (raw) {
                var obj = JSON.parse(raw);
                if (obj && typeof obj === 'object') parsed = obj;
            }
        } catch (e) {}
        this._pinned_customize_keys = parsed;
        return this._pinned_customize_keys;
    },

    save_pinned_customize_keys: function () {
        try {
            if (window.localStorage) {
                window.localStorage.setItem(this.PINNED_CUSTOMIZE_STORAGE_KEY, JSON.stringify(this._pinned_customize_keys || {}));
            }
        } catch (e) {}
    },

    is_customize_key_pinned: function (area_name, pref) {
        var map = this.load_pinned_customize_keys();
        return _.isArray(map[area_name]) && _.contains(map[area_name], pref);
    },

    pin_customize_key: function (area_name, pref) {
        if (!area_name || !pref || area_name == 'feeds') return;
        var map = this.load_pinned_customize_keys();
        var list = _.isArray(map[area_name]) ? map[area_name] : [];
        if (!_.contains(list, pref)) {
            list.push(pref);
            map[area_name] = list;
            this.save_pinned_customize_keys();
        }
    },

    unpin_customize_keys: function (area_name, prefs) {
        if (!area_name || !_.isArray(prefs) || !prefs.length) return;
        var map = this.load_pinned_customize_keys();
        if (!_.isArray(map[area_name])) return;
        var next = _.difference(map[area_name], prefs);
        if (next.length != map[area_name].length) {
            if (next.length) map[area_name] = next;
            else delete map[area_name];
            this.save_pinned_customize_keys();
        }
    },

    clear_pinned_customize_keys: function (area_name) {
        var map = this.load_pinned_customize_keys();
        if (area_name) {
            if (map[area_name]) {
                delete map[area_name];
                this.save_pinned_customize_keys();
            }
        } else {
            this._pinned_customize_keys = {};
            this.save_pinned_customize_keys();
        }
    },

    // appearance_popover.js: normalizes a hex accent color and avoids overly pale white or near-black
    // values so H4 scope bars and accent spines remain legible across Light, Sepia, Gray, and Dark themes.
    scope_accent_color: function (raw, fallback) {
        if (!raw || typeof raw !== 'string') return fallback;
        var hex = raw.trim().replace(/^#/, '');
        if (/^[0-9a-fA-F]{3}$/.test(hex)) {
            hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
        }
        if (!/^[0-9a-fA-F]{6}$/.test(hex)) return fallback;
        var r = parseInt(hex.substr(0, 2), 16);
        var g = parseInt(hex.substr(2, 2), 16);
        var b = parseInt(hex.substr(4, 2), 16);
        var lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
        if (lum > 0.85 || lum < 0.15) return fallback;
        return '#' + hex.toLowerCase();
    },

    // appearance_popover.js: resolves the active feed, folder, or special view for per-feed/folder
    // style and layout scope controls. Returns null when no feed/folder is active or for feeds area.
    active_scope: function (area_name) {
        if (area_name == 'feeds') return null;
        var pop_feed = this.active_popover && this.active_popover.options && this.active_popover.options.scope_feed_id;
        var raw_feed = (pop_feed !== undefined && pop_feed !== null && pop_feed !== '') ?
            pop_feed :
            (NEWSBLUR.reader && NEWSBLUR.reader.active_feed);
        if (raw_feed === null || raw_feed === undefined || raw_feed === '') return null;
        var feed_id = String(raw_feed);
        if (feed_id == 'add-site' || feed_id == 'archive') return null;

        if (/^\d+$/.test(feed_id)) {
            var feed = NEWSBLUR.assets && NEWSBLUR.assets.get_feed &&
                (NEWSBLUR.assets.get_feed(parseInt(feed_id, 10)) || NEWSBLUR.assets.get_feed(feed_id));
            var feed_name = (feed && feed.get && feed.get('feed_title')) || gettext('this feed');
            var favicon_url = null;
            if (feed) {
                if (typeof feed.favicon_url == 'function') {
                    favicon_url = feed.favicon_url();
                } else if (typeof $.favicon == 'function') {
                    var resolved_fav = $.favicon(feed);
                    if (resolved_fav && resolved_fav.indexOf('emoji:') !== 0) {
                        favicon_url = resolved_fav;
                    }
                }
                if (!favicon_url && feed.get) {
                    var raw_fav = feed.get('favicon');
                    if (raw_fav && raw_fav.length) {
                        favicon_url = raw_fav.indexOf('data:image') === 0 ? raw_fav : 'data:image/png;base64,' + raw_fav;
                    } else if (feed.get('favicon_url')) {
                        favicon_url = feed.get('favicon_url');
                    }
                }
            }
            if (!favicon_url && NEWSBLUR.URLs && NEWSBLUR.URLs.favicon) {
                favicon_url = NEWSBLUR.URLs.favicon.replace('{id}', feed_id);
            }
            var feed_color = this.scope_accent_color(feed && feed.get && feed.get('favicon_color'), '#4c73d6');
            return {
                feed_id: feed_id,
                name: feed_name,
                kind: 'feed',
                favicon_url: favicon_url || null,
                color: feed_color
            };
        }
        if (/^social:\d+$/.test(feed_id)) {
            var social = NEWSBLUR.assets && NEWSBLUR.assets.social_feeds && NEWSBLUR.assets.social_feeds.get(feed_id);
            var social_name = (social && social.get && (social.get('feed_title') || social.get('username'))) || gettext('this feed');
            var social_photo = (social && social.get && social.get('photo_url')) || null;
            return {
                feed_id: feed_id,
                name: social_name,
                kind: 'feed',
                favicon_url: social_photo,
                color: '#4c73d6'
            };
        }
        var specials = {
            'river:': gettext('All Stories'),
            'river:all': gettext('All Stories'),
            'river:infrequent': gettext('Infrequent'),
            'river:blurblogs': gettext('Shared'),
            'river:global': gettext('Global'),
            'river:daily-briefing': gettext('Briefing'),
            'starred': gettext('Saved'),
            'read': gettext('Read')
        };
        if (feed_id in specials) {
            return { feed_id: feed_id, name: specials[feed_id], kind: 'view', favicon_url: null, color: '#3b8a66' };
        }
        if (feed_id.indexOf('starred:') === 0) {
            var raw_tag = feed_id.slice('starred:'.length);
            var tag_model = NEWSBLUR.assets && NEWSBLUR.assets.starred_feeds && NEWSBLUR.assets.starred_feeds.get(feed_id);
            var tag_name = (tag_model && tag_model.get && tag_model.get('tag')) || raw_tag || gettext('Saved');
            return { feed_id: feed_id, name: tag_name, kind: 'view', favicon_url: null, color: '#3b8a66' };
        }
        if (feed_id.indexOf('trending:') === 0) {
            return { feed_id: feed_id, name: gettext('Trending'), kind: 'view', favicon_url: null, color: '#3b8a66' };
        }
        if (feed_id.indexOf('river:') === 0) {
            var folder_raw = feed_id.slice('river:'.length);
            var parts = folder_raw.split(' - ');
            var leaf = parts[parts.length - 1] || folder_raw;
            return { feed_id: feed_id, name: leaf, kind: 'folder', favicon_url: null, color: '#4c73d6' };
        }
        return null;
    },

    styles_heading_label: function (area_name) {
        var labels = {
            split: gettext('Split Styles'),
            titles: gettext('List Styles'),
            magazine: gettext('Magazine Styles'),
            grid: gettext('Grid Styles'),
            detail: gettext('Story Styles')
        };
        return labels[area_name] || gettext('Styles');
    },

    scope_promote_label: function (area_name) {
        var labels = {
            split: gettext('Use as default for Split'),
            titles: gettext('Use as default for List'),
            magazine: gettext('Use as default for Magazine'),
            grid: gettext('Use as default for Grid'),
            detail: gettext('Use as default for Stories')
        };
        return labels[area_name] || gettext('Use as default');
    },

    scope_all_views_label: function (area_name, style_label) {
        var templates = {
            split: gettext('All Split views (%(style)s)'),
            titles: gettext('All List views (%(style)s)'),
            magazine: gettext('All Magazine views (%(style)s)'),
            grid: gettext('All Grid views (%(style)s)'),
            detail: gettext('All Stories (%(style)s)')
        };
        var tmpl = templates[area_name] || gettext('All views (%(style)s)');
        return interpolate(tmpl, { style: style_label }, true);
    },

    scope_saves_per_label: function (kind) {
        if (kind == 'folder') return gettext('Saves per folder');
        if (kind == 'view') return gettext('Saves per view');
        return gettext('Saves per feed');
    },

    global_style: function (area_name) {
        var area = this.areas()[area_name];
        var raw_style = NEWSBLUR.Preferences[area.style_pref];
        var raw_variant = NEWSBLUR.Preferences[area.variant_pref];
        return this.resolve_style_and_variant(area_name, raw_style, raw_variant).style;
    },

    global_variant: function (area_name) {
        var area = this.areas()[area_name];
        var raw_style = NEWSBLUR.Preferences[area.style_pref];
        var raw_variant = NEWSBLUR.Preferences[area.variant_pref];
        return this.resolve_style_and_variant(area_name, raw_style, raw_variant).variant;
    },

    // appearance_popover.js: resolved { style, variant, scope } when the active feed/folder
    // overrides area_name's style; null when inheriting the global style.
    active_style_override: function (area_name) {
        if (area_name == 'feeds') return null;
        var scope = this.active_scope(area_name);
        if (!scope || !NEWSBLUR.assets || !NEWSBLUR.assets.style_override) return null;
        var raw = NEWSBLUR.assets.style_override(scope.feed_id, area_name);
        if (!raw || !raw.style) return null;
        var resolved = this.resolve_style_and_variant(area_name, raw.style, raw.variant);
        return { style: resolved.style, variant: resolved.variant, scope: scope };
    },

    current_style: function (area_name) {
        var override = this.active_style_override(area_name);
        if (override) return override.style;
        return this.global_style(area_name);
    },

    current_variant: function (area_name) {
        var override = this.active_style_override(area_name);
        if (override) return override.variant;
        return this.global_variant(area_name);
    },

    // appearance_popover.js: merged expected preference map for a given style + variant.
    style_baseline: function (area_name, style, variant) {
        var area = this.areas()[area_name];
        var expected = {};
        expected[area.style_pref] = style.name;
        expected[area.variant_pref] = variant ? variant.id : 'default';
        _.extend(expected, style.set || {});
        if (variant && variant.set) _.extend(expected, variant.set);
        return expected;
    },

    // appearance_popover.js: true when any customizable setting diverges from the active Style + Variant.
    is_modified: function (area_name) {
        var self = this;
        var area = this.areas()[area_name];
        var style = this.current_style(area_name);
        var variant = this.current_variant(area_name);
        var baseline = this.style_baseline(area_name, style, variant);
        var settings = this.settings(area_name);
        return _.any(settings, function (setting) {
            if (setting.keep_on_preset || setting.switched) return false;
            if (setting.pref == area.style_pref || setting.pref == area.variant_pref) return false;
            var expected = setting.pref in baseline ? baseline[setting.pref] : setting.def;
            if (expected === undefined) return false;
            return String(self.value(setting)) != String(expected);
        });
    },

    // Legacy compatibility alias: always returns the active Style object (never null/Custom).
    current_preset: function (area_name) {
        return this.current_style(area_name);
    },

    global_value: function (setting) {
        var value = NEWSBLUR.Preferences[setting.pref];
        if (setting.switched) return (setting.pref == 'show_sideoption_listen' ? value !== false : !!value) ? 'on' : 'off';
        if (setting.inherit && (value === undefined || value === null || value === '')) {
            value = NEWSBLUR.Preferences[setting.inherit];
        }
        // appearance_popover.js: preserve legacy and Split/List hide-preview / hide-image
        // choices in Magazine and Grid until the reader explicitly customizes those views.
        if ((setting.pref == 'sm_preview' || setting.pref == 'sg_preview') && (value === undefined || value === null || value === '')) {
            var is_hidden_preview = function (v) {
                return v === 'title' || v === 'none' || v === 0 || v === '0' || v === false || v === 'false';
            };
            if (is_hidden_preview(NEWSBLUR.Preferences.show_content_preview) ||
                is_hidden_preview(NEWSBLUR.Preferences.ss_content_preview)) {
                return 'title';
            }
        }
        if ((setting.pref == 'sm_image' || setting.pref == 'sg_aspect') && (value === undefined || value === null || value === '')) {
            var legacy_image = NEWSBLUR.Preferences.image_preview;
            if (legacy_image === 'none' || legacy_image === false || legacy_image === 'false') {
                return 'none';
            }
        }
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
        // Normalize retired style/variant prefs transparently when reading.
        var style_areas = { fl_list: 'feeds', ss_row: 'split', st_row: 'titles', sm_layout: 'magazine', sg_card: 'grid', sd_header: 'detail' };
        var variant_areas = { fl_variant: 'feeds', ss_variant: 'split', st_variant: 'titles', sm_variant: 'magazine', sg_variant: 'grid', sd_variant: 'detail' };
        if (setting.pref in style_areas) {
            var a = style_areas[setting.pref];
            var area_obj = this.areas()[a];
            return this.resolve_style_and_variant(a, value, NEWSBLUR.Preferences[area_obj.variant_pref]).style.name;
        }
        if (setting.pref in variant_areas) {
            var va = variant_areas[setting.pref];
            var varea_obj = this.areas()[va];
            return this.resolve_style_and_variant(va, NEWSBLUR.Preferences[varea_obj.style_pref], value).variant.id;
        }
        // Legacy split-setting fallbacks.
        if (setting.pref == 'st_title' && value == 'larger') return 'bold';
        if (!value && setting.pref == 'st_size' && NEWSBLUR.Preferences.st_title == 'larger') return 'xl';
        var old_preview = NEWSBLUR.Preferences.st_preview;
        if (!value && setting.pref == 'st_pcolor' && _.contains(['light', 'dark'], old_preview)) return old_preview == 'light' ? 'lighter' : 'dark';
        if (!value && setting.pref == 'st_psize' && old_preview == 'small') return 's';
        var old_title = { medium: ['l', 'medium'], large: ['l', 'bold'], bold: ['l', 'bold'], heavy: ['xl', 'bold'] }[NEWSBLUR.Preferences.sd_title];
        if (!value && old_title && setting.pref == 'sd_tsize') return old_title[0];
        if (!value && old_title && setting.pref == 'sd_tweight') return old_title[1];
        if (!value && setting.pref == 'fl_fweight' && NEWSBLUR.Preferences.fl_folders == 'quiet') return 'medium';
        if (!value && setting.pref == 'fl_foldericons') {
            var feed_style = this.global_style('feeds');
            var feed_variant = this.global_variant('feeds');
            return this.style_baseline('feeds', feed_style, feed_variant).fl_foldericons || setting.def;
        }
        if (!value && _.contains(['ss_site', 'st_site', 'sm_site', 'sg_site'], setting.pref)) {
            var site_area = setting.pref == 'sg_site' ? 'grid' : setting.pref == 'sm_site' ? 'magazine' : setting.pref == 'ss_site' ? 'split' : 'titles';
            var site_style = this.global_style(site_area);
            var site_variant = this.global_variant(site_area);
            return this.style_baseline(site_area, site_style, site_variant)[setting.pref] || setting.def;
        }
        if (!value && _.contains(['ss_siteicon', 'st_siteicon', 'sm_siteicon', 'sg_siteicon'], setting.pref)) {
            var matching_site_pref = setting.pref.replace('_siteicon', '_site');
            if (NEWSBLUR.Preferences[matching_site_pref] == 'off') return 'off';
        }
        if (!value && setting.pref == 'sd_tint') {
            var detail_style = this.global_style('detail');
            var detail_variant = this.global_variant('detail');
            return this.style_baseline('detail', detail_style, detail_variant).sd_tint || setting.def;
        }
        // appearance_popover.js: preset-owned Feed bar prefs fall back to the active Story preset's
        // baseline when unset, while honoring legacy sd_sticky=off for users who previously turned it off.
        if (!value && _.contains(['sd_bar', 'sd_bar_color', 'sd_bar_size', 'sd_bar_icon', 'sd_bar_site', 'sd_bar_title', 'sd_bar_date'], setting.pref)) {
            if (setting.pref == 'sd_bar' && NEWSBLUR.Preferences.sd_sticky == 'off') return 'off';
            var bar_style = this.global_style('detail');
            var bar_variant = this.global_variant('detail');
            var bar_baseline = this.style_baseline('detail', bar_style, bar_variant);
            if (setting.pref in bar_baseline) return bar_baseline[setting.pref];
            return setting.def;
        }
        if (value == 'semibold' && setting.values && _.contains(setting.values, 'bold') && !_.contains(setting.values, 'semibold')) return 'bold';
        if (setting.own && typeof value === 'number') value = String(value);
        if (setting.own && !_.contains(setting.values, value)) return setting.def;
        if (setting.pref == 'show_content_preview') {
            // appearance_popover.js: base.html seeds show_content_preview with boolean true.
            // Until List/Mobile writes an explicit string choice, follow Split when Split hides previews.
            if (value === undefined || value === null || value === '' || value === true) {
                var split_preview = NEWSBLUR.Preferences.ss_content_preview;
                if (split_preview === 'title' || split_preview === 'none' || split_preview === 0 || split_preview === '0' ||
                    split_preview === false || split_preview === 'false') {
                    return 'title';
                }
            }
            if (value === true || value === 1 || value === '1' || value === 'true') return 'medium';
            if (value === false || value === 0 || value === '0' || value === 'false' || value === 'none' || !value) return 'title';
        }
        if (setting.pref == 'ss_content_preview') {
            if (value === true || value === 1 || value === '1' || value === 'true') return 'medium';
            if (value === false || value === 0 || value === '0' || value === 'false' || value === 'none') return 'title';
        }
        if (setting.pref == 'image_preview' && !value) return 'none';
        if (setting.pref == 'ss_image_preview' && value === false) return 'none';
        if (value === undefined || value === null || value === '') return setting.def;
        if (value === true) return 1;
        if (value === false) return 0;
        return value;
    },

    // appearance_popover.js: resolves effective setting value using baseline-delta override resolution
    // so per-feed Style + Variant overrides adopt their own defaults while global Customize tweaks layer on top.
    value_for_override: function (setting, area_name, override) {
        var global_val = this.global_value(setting);
        if (!area_name || setting.keep_on_preset || setting.switched) return global_val;
        var resolved_val = global_val;
        if (override) {
            var area = this.areas()[area_name];
            if (setting.pref == area.style_pref) return override.style.name;
            if (setting.pref == area.variant_pref) return override.variant.id;

            var override_baseline = this.style_baseline(area_name, override.style, override.variant);
            var pinned = this.is_customize_key_pinned(area_name, setting.pref);

            if (setting.pref == 'sm_image') {
                if (global_val == 'none') return 'none';
                if (pinned && override_baseline.sm_image == 'none') return global_val;
                return 'sm_image' in override_baseline ? override_baseline.sm_image : setting.def;
            }

            var structural = this.STRUCTURAL_PREFS[area_name] || [];
            if (_.contains(structural, setting.pref) && !pinned) {
                resolved_val = setting.pref in override_baseline ? override_baseline[setting.pref] : setting.def;
            } else {
                var g_style = this.global_style(area_name);
                var g_variant = this.global_variant(area_name);
                var global_baseline = this.style_baseline(area_name, g_style, g_variant);
                var expected_global = setting.pref in global_baseline ? global_baseline[setting.pref] : setting.def;
                if (expected_global !== undefined && String(global_val) == String(expected_global) && !pinned) {
                    resolved_val = setting.pref in override_baseline ? override_baseline[setting.pref] : setting.def;
                }
            }
        }
        // appearance_popover.js: Standard does not draw the site title/favicon inside the story
        // header, so On scroll (underneath the header) is never valid for Standard; keep it at Top.
        if (setting.pref == 'sd_bar' && resolved_val == 'scroll') {
            var active_detail = override ? override.style : this.global_style('detail');
            if (active_detail && active_detail.name == 'standard') {
                return 'top';
            }
        }
        return resolved_val;
    },

    value: function (setting) {
        var area_name = setting.area;
        var override = area_name ? this.active_style_override(area_name) : null;
        return this.value_for_override(setting, area_name, override);
    },

    effective_pref_for_override: function (pref, area_name, override) {
        var settings = this.settings(area_name);
        for (var j = 0; j < settings.length; j++) {
            if (settings[j].pref == pref) {
                return this.value_for_override(settings[j], area_name, override);
            }
        }
        return NEWSBLUR.Preferences[pref];
    },

    // appearance_popover.js: reads the effective value for a named pref (respecting active overrides).
    effective_pref: function (pref, area_name) {
        var area_list = area_name ? [area_name] : ['split', 'titles', 'magazine', 'grid', 'detail', 'feeds'];
        for (var i = 0; i < area_list.length; i++) {
            var settings = this.settings(area_list[i]);
            for (var j = 0; j < settings.length; j++) {
                if (settings[j].pref == pref) {
                    return this.value(settings[j]);
                }
            }
        }
        return NEWSBLUR.Preferences[pref];
    },

    // appearance_popover.js: applies all linear story-title classes (NB-st-*, density, size, font,
    // preview, image) onto a target scope element (body, .NB-layout.NB-st-scope, or a Dashboard module).
    apply_linear_classes: function ($target, linear_area, override, options) {
        if (!$target || !$target.length) return;
        var self = this;
        var include_list_style = !(options && options.skip_list_style);
        _.each(this.settings(linear_area), function (setting) {
            if (!setting.own) return;
            var current = self.value_for_override(setting, linear_area, override);
            if (setting.key == 'siteicon' && options && options.hide_site_icon) current = 'off';
            _.each(setting.values, function (value) {
                $target.toggleClass('NB-st-' + setting.key + '-' + value, value == current);
            });
        });
        var is_split = linear_area == 'split';
        var title_size = this.effective_pref_for_override(is_split ? 'ss_font_size' : 'story_title_size', linear_area, override);
        var title_density = this.effective_pref_for_override(is_split ? 'ss_density' : 'story_title_density', linear_area, override);
        var list_style = this.effective_pref_for_override(is_split ? 'ss_list_style' : 'list_style', linear_area, override);
        var content_preview = this.effective_pref_for_override(is_split ? 'ss_content_preview' : 'show_content_preview', linear_area, override);
        var image_preview = this.effective_pref_for_override(is_split ? 'ss_image_preview' : 'image_preview', linear_area, override);
        var title_font = this.effective_pref_for_override(is_split ? 'ss_font' : 'feed_font', linear_area, override);
        _.each(['xs', 's', 'm', 'l', 'xl'], function (size) {
            $target.toggleClass('NB-theme-feed-size-' + size, size == title_size);
        });
        _.each(['tight', 'compact', 'comfortable', 'roomy', 'airy'], function (density) {
            $target.toggleClass('NB-density-' + density, density == title_density);
        });
        if (include_list_style) {
            $target.toggleClass('NB-list-style-single', list_style == 'single');
        }
        _.each(['title', 'small', 'medium', 'large'], function (preview) {
            $target.toggleClass('NB-content-preview-' + preview, preview == content_preview);
        });
        _.each(['none', 'small-left', 'small-right', 'large-left', 'large-right'], function (img) {
            $target.toggleClass('NB-image-preview-' + img, img == image_preview);
        });
        _.each(['whitney', 'lucida', 'gotham'], function (font) {
            $target.toggleClass('NB-st-font-' + font, font == title_font);
        });
    },

    // appearance_popover.js: applies a DashboardRiver module's own resolved folder/feed style
    // override (or global linear style when not overridden) onto its isolated .NB-st-scope container.
    apply_dashboard_river: function (river_view) {
        if (!river_view || !river_view.model || !river_view.$) return;
        var river_id = river_view.model.get('river_id');
        var $scope = river_view.$('.NB-module-item');
        if ($scope.first) $scope = $scope.first();
        if (!$scope || !$scope.length) return;
        $scope.addClass('NB-st-scope');
        var dash_ov = this.dashboard_linear_override(river_id);
        var area_name = dash_ov ? dash_ov.area : this.active_linear_area();
        this.apply_linear_classes($scope, area_name, dash_ov, { skip_list_style: true });
    },

    apply_dashboard_rivers: function () {
        var rivers_map = NEWSBLUR.app && NEWSBLUR.app.dashboard_rivers;
        if (!rivers_map) return;
        var self = this;
        _.each(['left', 'right'], function (side) {
            var side_view = rivers_map[side];
            if (!side_view || !side_view.rivers) return;
            _.each(side_view.rivers, function (river_view) {
                self.apply_dashboard_river(river_view);
            });
        });
    },

    // appearance_popover.js: called by reader.js apply_story_styling and feed switches.
    // Applies one body class per setting, projecting whichever linear area (split vs titles/List)
    // is active onto body and .NB-layout.NB-st-scope, and isolates each Dashboard module's own
    // folder/feed override onto its .NB-module-item.NB-st-scope container.
    apply: function () {
        var self = this;
        var $body = $('body');
        var linear_area = this.active_linear_area();
        var linear_override = this.active_style_override(linear_area);
        _.each(this.areas(), function (area, area_name) {
            if (self.is_linear_area(area_name)) return;
            var class_prefix = area.prefix;
            _.each(self.settings(area_name), function (setting) {
                if (!setting.own) return;
                var current = self.value(setting);
                _.each(setting.values, function (value) {
                    $body.toggleClass('NB-' + class_prefix + '-' + setting.key + '-' + value, value == current);
                });
            });
        });
        // appearance_popover.js: a single feed already has its icon in the header. Keep
        // the saved icon preference for folders and independent Dashboard modules.
        var layout = NEWSBLUR.reader && NEWSBLUR.reader.story_layout;
        var linear_options = { hide_site_icon: (layout == 'split' || layout == 'list') && this.is_single_feed() };
        this.apply_linear_classes($body, linear_area, linear_override, linear_options);
        var $layout_scope = $('.NB-layout');
        if ($layout_scope && $layout_scope.length) {
            $layout_scope.addClass('NB-st-scope');
            this.apply_linear_classes($layout_scope, linear_area, linear_override, linear_options);
        }
        this.apply_dashboard_rivers();
        var sd_bar = this.effective_pref('sd_bar', 'detail');
        $body.toggleClass('NB-sd-sticky-on', sd_bar != 'off');
        $body.toggleClass('NB-sd-sticky-off', sd_bar == 'off');
        if (typeof document !== 'undefined' && document.querySelectorAll) {
            var stories = document.querySelectorAll('.NB-feed-story');
            for (var s = 0; s < stories.length; s++) {
                var sv = stories[s].nb_story_detail_view;
                if (sv && sv.update_feed_bar_height) sv.update_feed_bar_height();
            }
        }
        this.label_triggers();
    },

    change: function (area_name, pref, value) {
        var setting = _.find(this.settings(area_name), function (s) { return s.pref == pref; });
        if (!setting) return;
        if (setting.switched) {
            NEWSBLUR.assets.preference(pref, value == 'on');
            $('.NB-feed-story').each(function () {
                if (this.nb_story_detail_view) this.nb_story_detail_view.refresh_sideoptions();
            });
            return;
        }
        if (!setting.keep_on_preset) {
            this.pin_customize_key(area_name, pref);
        }
        // appearance_popover.js: when Preview is hidden on a stacked style whose baseline puts
        // the byline in the middle (e.g. Index), Middle is hidden so clicking Below restores baseline.
        if ((pref == 'st_place' || pref == 'ss_place') && value == 'below') {
            var preview_pref = pref == 'ss_place' ? 'ss_content_preview' : 'show_content_preview';
            var active_style = this.current_style(area_name);
            var active_variant = this.current_variant(area_name);
            var active_baseline = this.style_baseline(area_name, active_style, active_variant);
            if (active_style.name != 'wire' && this.effective_pref(preview_pref, area_name) == 'title' && active_baseline[pref] == 'between') {
                value = 'between';
            }
        }
        if (!setting.own && (/^\d+$/).test(value)) value = parseInt(value, 10);
        if (setting.update) {
            NEWSBLUR.StoryOptionsPopover.prototype[setting.update](value);
            return;
        }
        // appearance_popover.js: do not pin the old default preview onto unset Split/Magazine/Grid
        // when the reader explicitly changes Preview in List or Mobile Web.
        if (pref != 'show_content_preview') {
            this.pin_inherited(pref);
        }
        this.pin_carried_over(pref);
        if (pref == 'fl_list') {
            this.choose_feed_layout(value);
        } else if (pref == 'sd_bar') {
            this.save_changes({ sd_bar: value, sd_sticky: value == 'off' ? 'off' : 'on' });
        } else {
            NEWSBLUR.assets.preference(pref, value);
        }
        NEWSBLUR.reader.apply_story_styling(!!setting.reset);
    },

    choose_feed_layout: function (layout) {
        var prefs = NEWSBLUR.Preferences;
        var resolved = this.resolve_style_and_variant('feeds', layout, 'default');
        layout = resolved.style.name;
        if (prefs.fl_list == layout) return;
        var changed = { fl_list: layout, fl_variant: resolved.variant.id };
        var caption = prefs.fl_list == 'large' && prefs.fl_counts == 'hidden';
        var needs_count = (layout == 'ledger' || layout == 'tintcounts') && prefs.fl_counts == 'hidden';
        if (layout == 'dots' || layout == 'large' || caption || needs_count) {
            changed.fl_counts = (resolved.style.set && resolved.style.set.fl_counts) || 'square';
        }
        if (layout == 'colordots') changed.fl_favicons = 'on';
        this.save_changes(changed);
    },

    // appearance_popover.js: snapshots effective values of settings that require a story list redraw.
    reset_setting_snapshot: function (area_name) {
        var self = this;
        var snap = {};
        _.each(this.settings(area_name), function (setting) {
            if (setting.reset) snap[setting.pref] = String(self.value(setting));
        });
        return snap;
    },

    // appearance_popover.js: writes a Style + Variant and its non-kept baseline settings to global
    // preferences, clearing pinned Customize keys for area_name so the new global default is authentic.
    apply_global_style: function (area_name, style, variant, force_reset) {
        this.clear_pinned_customize_keys(area_name);
        var baseline = this.style_baseline(area_name, style, variant);
        var reset = !!force_reset;
        var changed = {};
        var self = this;
        _.each(this.settings(area_name), function (setting) {
            if (setting.keep_on_preset || setting.switched) return;
            var target;
            if (setting.pref in baseline) {
                target = baseline[setting.pref];
                reset = reset || !!setting.reset;
            } else if (setting.own || setting.def !== undefined) {
                target = setting.def;
                if (setting.reset) reset = true;
            } else {
                return;
            }
            if (String(self.global_value(setting)) != String(target) || NEWSBLUR.Preferences[setting.pref] != target) {
                changed[setting.pref] = target;
            }
        });
        if (area_name == 'feeds' && ('density' in changed || 'feed_size' in changed)) {
            if ('density' in changed) this.pin_inherited('density');
            if ('feed_size' in changed) this.pin_inherited('feed_size');
        }
        if (area_name == 'titles') {
            _.each(['show_content_preview', 'image_preview', 'list_style'], function (pref) {
                if (pref in changed && !(pref == 'show_content_preview' && changed[pref] == 'title')) {
                    self.pin_inherited(pref);
                }
            });
        }
        if (area_name == 'detail' && 'sd_bar' in changed) {
            changed.sd_sticky = changed.sd_bar == 'off' ? 'off' : 'on';
        }
        this.save_changes(changed);
        NEWSBLUR.reader.apply_story_styling(reset);
    },

    // appearance_popover.js: select a Style (and optional Variant). When an active feed/folder/view
    // scope exists (titles/magazine/grid/detail), automatically saves a per-feed/folder override when
    // differing from the global default, or clears the override when returning to the global default.
    choose_style: function (area_name, style_name, variant_name) {
        var area = this.areas()[area_name];
        var scope = area_name != 'feeds' ? this.active_scope(area_name) : null;
        var has_explicit_variant = !!variant_name || !!(area.legacy_styles && area.legacy_styles[style_name]);
        var variant_hint = variant_name || 'default';
        if (scope && !has_explicit_variant) {
            var g_style_check = this.global_style(area_name);
            var raw_style_check = this.resolve_style_and_variant(area_name, style_name, 'default').style;
            if (raw_style_check.name == g_style_check.name && this.current_style(area_name).name != g_style_check.name) {
                variant_hint = this.global_variant(area_name).id;
            }
        }
        var resolved = this.resolve_style_and_variant(area_name, style_name, variant_hint);
        if (scope) {
            var g_style = this.global_style(area_name);
            var g_variant = this.global_variant(area_name);
            var before = this.reset_setting_snapshot(area_name);
            if (area_name == 'detail') {
                this.unpin_customize_keys('detail', this.FEED_BAR_PREFS);
            }
            if (resolved.style.name == g_style.name && resolved.variant.id == g_variant.id) {
                if (this.active_style_override(area_name)) {
                    NEWSBLUR.assets.clear_style_override(scope.feed_id, area_name);
                }
                if (area_name == 'detail') {
                    var g_base = this.style_baseline('detail', g_style, g_variant);
                    var restored = {};
                    _.each(this.FEED_BAR_PREFS, function (pref) {
                        if (pref in g_base && NEWSBLUR.Preferences[pref] != g_base[pref]) {
                            restored[pref] = g_base[pref];
                        }
                    });
                    if ('sd_bar' in restored) {
                        restored.sd_sticky = restored.sd_bar == 'off' ? 'off' : 'on';
                    }
                    if (!_.isEmpty(restored)) this.save_changes(restored);
                }
            } else {
                NEWSBLUR.assets.set_style_override(scope.feed_id, area_name, resolved.style.name, resolved.variant.id);
            }
            var after = this.reset_setting_snapshot(area_name);
            var needs_reset = !_.isEqual(before, after);
            NEWSBLUR.reader.apply_story_styling(needs_reset);
            return;
        }
        this.apply_global_style(area_name, resolved.style, resolved.variant, false);
    },

    // Legacy compatibility alias.
    choose_preset: function (area_name, preset_name) {
        this.choose_style(area_name, preset_name);
    },

    // appearance_popover.js: switch Per-Style Variant. Auto-overrides on active feed/folder/view scopes
    // without mutating global preferences, and clears the override when matching the global default.
    choose_variant: function (area_name, variant_id) {
        var area = this.areas()[area_name];
        var style = this.current_style(area_name);
        var old_variant = this.current_variant(area_name);
        var new_variant = _.find(style.variants || [], function (v) { return v.id == variant_id; });
        if (!new_variant || new_variant.id == old_variant.id) return;

        var scope = area_name != 'feeds' ? this.active_scope(area_name) : null;
        if (scope) {
            var g_style = this.global_style(area_name);
            var g_variant = this.global_variant(area_name);
            var before = this.reset_setting_snapshot(area_name);
            if (area_name == 'detail') {
                this.unpin_customize_keys('detail', this.FEED_BAR_PREFS);
            }
            if (style.name == g_style.name && new_variant.id == g_variant.id) {
                if (this.active_style_override(area_name)) {
                    NEWSBLUR.assets.clear_style_override(scope.feed_id, area_name);
                }
                if (area_name == 'detail') {
                    var gv_base = this.style_baseline('detail', g_style, g_variant);
                    var restored_v = {};
                    _.each(this.FEED_BAR_PREFS, function (pref) {
                        if (pref in gv_base && NEWSBLUR.Preferences[pref] != gv_base[pref]) {
                            restored_v[pref] = gv_base[pref];
                        }
                    });
                    if ('sd_bar' in restored_v) {
                        restored_v.sd_sticky = restored_v.sd_bar == 'off' ? 'off' : 'on';
                    }
                    if (!_.isEmpty(restored_v)) this.save_changes(restored_v);
                }
            } else {
                NEWSBLUR.assets.set_style_override(scope.feed_id, area_name, style.name, new_variant.id);
            }
            var after = this.reset_setting_snapshot(area_name);
            var needs_reset = !_.isEqual(before, after);
            NEWSBLUR.reader.apply_story_styling(needs_reset);
            return;
        }

        var old_baseline = this.style_baseline(area_name, style, old_variant);
        var new_baseline = this.style_baseline(area_name, style, new_variant);
        var changed = {};
        var reset = false;
        var self = this;
        changed[area.style_pref] = style.name;
        changed[area.variant_pref] = new_variant.id;

        var variant_keys = _.uniq(_.keys(old_variant.set || {}).concat(_.keys(new_variant.set || {})));
        _.each(variant_keys, function (pref) {
            var setting = _.find(self.settings(area_name), function (s) { return s.pref == pref; });
            if (!setting) return;
            var expected_new = pref in new_baseline ? new_baseline[pref] : setting.def;
            var expected_old = pref in old_baseline ? old_baseline[pref] : setting.def;
            // Update variant-owned keys (and if user is currently on old variant's value, transition cleanly).
            if (pref in (new_variant.set || {}) || String(self.value(setting)) == String(expected_old)) {
                if (NEWSBLUR.Preferences[pref] != expected_new) {
                    changed[pref] = expected_new;
                    reset = reset || !!setting.reset;
                }
            }
        });
        if (area_name == 'titles') {
            _.each(['show_content_preview', 'image_preview', 'list_style'], function (pref) {
                if (pref in changed && !(pref == 'show_content_preview' && changed[pref] == 'title')) {
                    self.pin_inherited(pref);
                }
            });
        }
        if (area_name == 'detail' && 'sd_bar' in changed) {
            changed.sd_sticky = changed.sd_bar == 'off' ? 'off' : 'on';
        }
        this.save_changes(changed);
        NEWSBLUR.reader.apply_story_styling(reset);
    },

    // appearance_popover.js: promotes the active feed/folder override Style + Variant to global
    // preferences while preserving every customized option currently active on screen, then clears
    // this feed's override.
    promote_style_to_default: function (area_name) {
        if (area_name == 'feeds') return;
        var area = this.areas()[area_name];
        var style = this.current_style(area_name);
        var variant = this.current_variant(area_name);
        var scope = this.active_scope(area_name);
        var self = this;
        var effective = {};
        _.each(this.settings(area_name), function (setting) {
            if (setting.keep_on_preset || setting.switched) return;
            effective[setting.pref] = self.value(setting);
        });
        effective[area.style_pref] = style.name;
        effective[area.variant_pref] = variant.id;
        this.clear_pinned_customize_keys(area_name);
        if (scope && this.active_style_override(area_name) && NEWSBLUR.assets && NEWSBLUR.assets.clear_style_override) {
            NEWSBLUR.assets.clear_style_override(scope.feed_id, area_name);
        }
        var changed = {};
        _.each(this.settings(area_name), function (setting) {
            if (setting.keep_on_preset || setting.switched) return;
            if (!(setting.pref in effective)) return;
            var target = effective[setting.pref];
            if (target === undefined) return;
            if (String(self.global_value(setting)) != String(target) || NEWSBLUR.Preferences[setting.pref] != target) {
                changed[setting.pref] = target;
            }
        });
        if (area_name == 'titles') {
            _.each(['show_content_preview', 'image_preview', 'list_style'], function (pref) {
                if (pref in changed && !(pref == 'show_content_preview' && changed[pref] == 'title')) {
                    self.pin_inherited(pref);
                }
            });
        }
        if (area_name == 'detail' && 'sd_bar' in changed) {
            changed.sd_sticky = changed.sd_bar == 'off' ? 'off' : 'on';
        }
        this.save_changes(changed);
        NEWSBLUR.reader.apply_story_styling(true);
    },

    // appearance_popover.js: inline Reset restores Customize controls to defaults while preserving
    // any active per-feed/folder style + variant override.
    reset_style: function (area_name) {
        this.clear_pinned_customize_keys(area_name);
        var g_style = this.global_style(area_name);
        var g_variant = this.global_variant(area_name);
        var override = this.active_style_override(area_name);
        if (override) {
            var area = this.areas()[area_name];
            var global_baseline = this.style_baseline(area_name, g_style, g_variant);
            var changed = {};
            var self = this;
            _.each(this.settings(area_name), function (setting) {
                if (setting.keep_on_preset || setting.switched) return;
                if (setting.pref == area.style_pref || setting.pref == area.variant_pref) return;
                var target = setting.pref in global_baseline ? global_baseline[setting.pref] : setting.def;
                if (target === undefined) return;
                if (String(self.global_value(setting)) != String(target) || NEWSBLUR.Preferences[setting.pref] != target) {
                    changed[setting.pref] = target;
                }
            });
            if (area_name == 'titles') {
                _.each(['show_content_preview', 'image_preview', 'list_style'], function (pref) {
                    if (pref in changed && !(pref == 'show_content_preview' && changed[pref] == 'title')) {
                        self.pin_inherited(pref);
                    }
                });
            }
            if (area_name == 'detail' && 'sd_bar' in changed) {
                changed.sd_sticky = changed.sd_bar == 'off' ? 'off' : 'on';
            }
            this.save_changes(changed);
            NEWSBLUR.reader.apply_story_styling(true);
            return;
        }
        this.apply_global_style(area_name, g_style, g_variant, true);
    },

    // appearance_popover.js: virtual streamlined spectrum controls backed by real preferences.
    virtual_value: function (area_name, virtual_key, values) {
        if (virtual_key == 'st_image_tier' || virtual_key == 'ss_image_tier') {
            var is_split = virtual_key == 'ss_image_tier';
            var ip = values[is_split ? 'ss_image_preview' : 'image_preview'] || 'none';
            if (ip == 'none') return 'none';
            if (ip.indexOf('large-') === 0) return 'large';
            if (values[is_split ? 'ss_image' : 'st_image'] == 'square') return 'small';
            return 'medium';
        }
        if (virtual_key == 'st_image_side' || virtual_key == 'ss_image_side') {
            var side_is_split = virtual_key == 'ss_image_side';
            var side_ip = String(values[side_is_split ? 'ss_image_preview' : 'image_preview'] || 'small-right');
            return side_ip.indexOf('-left') !== -1 ? 'left' : 'right';
        }
        if (virtual_key == 'sm_image_toggle') {
            return values.sm_image == 'none' ? 'none' : 'show';
        }
        if (virtual_key == 'sd_tags_tier') {
            if (values.sd_showtags == 'off') return 'off';
            return values.sd_tags == 'link' ? 'caps' : (values.sd_tags || 'pill');
        }
        return null;
    },

    virtual_default: function (area_name, virtual_key, baseline) {
        if (virtual_key == 'st_image_tier' || virtual_key == 'ss_image_tier') {
            var is_split = virtual_key == 'ss_image_tier';
            var ip = baseline[is_split ? 'ss_image_preview' : 'image_preview'] || 'small-right';
            if (ip == 'none') return 'none';
            if (ip.indexOf('large-') === 0) return 'large';
            if (baseline[is_split ? 'ss_image' : 'st_image'] == 'square') return 'small';
            return 'medium';
        }
        if (virtual_key == 'st_image_side' || virtual_key == 'ss_image_side') {
            var side_is_split = virtual_key == 'ss_image_side';
            var side_ip = String(baseline[side_is_split ? 'ss_image_preview' : 'image_preview'] || 'small-right');
            return side_ip.indexOf('-left') !== -1 ? 'left' : 'right';
        }
        if (virtual_key == 'sm_image_toggle') {
            return baseline.sm_image == 'none' ? 'none' : 'show';
        }
        if (virtual_key == 'sd_tags_tier') {
            if (baseline.sd_showtags == 'off') return 'off';
            return baseline.sd_tags == 'link' ? 'caps' : (baseline.sd_tags || 'pill');
        }
        return null;
    },

    change_virtual: function (area_name, virtual_key, value) {
        var changed = {};
        var reset = false;
        if (virtual_key == 'st_image_tier' || virtual_key == 'ss_image_tier') {
            var is_split = virtual_key == 'ss_image_tier';
            var target_area = is_split ? 'split' : 'titles';
            var ip_pref = is_split ? 'ss_image_preview' : 'image_preview';
            var shape_pref = is_split ? 'ss_image' : 'st_image';
            var style = this.current_style(target_area);
            var variant = this.current_variant(target_area);
            var cur_ip = String(this.effective_pref(ip_pref, target_area) || 'small-right');
            var side = cur_ip.indexOf('-left') !== -1 ? 'left' : 'right';
            if (value == 'none') {
                changed[ip_pref] = 'none';
            } else if (value == 'show') {
                var baseline = this.style_baseline(target_area, style, variant);
                changed[ip_pref] = (baseline[ip_pref] && baseline[ip_pref] != 'none') ? baseline[ip_pref] : ('large-' + side);
            } else if (value == 'small') {
                changed[ip_pref] = 'small-' + side;
                changed[shape_pref] = 'square';
            } else if (value == 'medium') {
                changed[ip_pref] = 'small-' + side;
                changed[shape_pref] = 'tall';
            } else if (value == 'large') {
                changed[ip_pref] = 'large-' + side;
                changed[shape_pref] = 'tall';
            }
            reset = true;
        } else if (virtual_key == 'st_image_side' || virtual_key == 'ss_image_side') {
            var side_is_split = virtual_key == 'ss_image_side';
            var side_area = side_is_split ? 'split' : 'titles';
            var side_ip_pref = side_is_split ? 'ss_image_preview' : 'image_preview';
            var existing_ip = String(this.effective_pref(side_ip_pref, side_area) || 'small-right');
            if (existing_ip != 'none') {
                var size = existing_ip.indexOf('large-') === 0 ? 'large' : 'small';
                changed[side_ip_pref] = size + '-' + (value == 'left' ? 'left' : 'right');
                reset = true;
            }
        } else if (virtual_key == 'sm_image_toggle') {
            if (value == 'none') {
                changed.sm_image = 'none';
            } else {
                var sm_style = this.current_style('magazine');
                var sm_variant = this.current_variant('magazine');
                var sm_base = this.style_baseline('magazine', sm_style, sm_variant);
                changed.sm_image = (sm_base.sm_image && sm_base.sm_image != 'none') ? sm_base.sm_image : 'right';
            }
        } else if (virtual_key == 'sd_tags_tier') {
            if (value == 'off') {
                changed.sd_showtags = 'off';
            } else {
                changed.sd_showtags = 'on';
                changed.sd_tags = value;
            }
        }
        var self = this;
        _.each(_.keys(changed), function (pref) {
            self.pin_inherited(pref);
            self.pin_customize_key(area_name, pref);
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

    // appearance_popover.js: sets textContent safely in jQuery and updates plain text in unit test mocks.
    set_node_text: function ($node, text) {
        if (typeof $node.text == 'function') {
            $node.text(text);
        } else {
            $node.text = text;
        }
        return $node;
    },

    // appearance_popover.js: builds the 14px source identity icon (feed favicon, folder SVG, or view SVG)
    // for the parallel H4 scope bars in View and Styles.
    make_scope_icon: function (scope) {
        if (scope.kind == 'feed' && scope.favicon_url) {
            return $.make('img', {
                className: 'NB-appearance-h4-favicon',
                src: scope.favicon_url,
                alt: '',
                'aria-hidden': 'true'
            });
        }
        if (scope.kind == 'feed') {
            var initial = (scope.name || '?').trim().charAt(0).toUpperCase() || '?';
            return this.set_node_text($.make('span', {
                className: 'NB-appearance-h4-badge',
                'aria-hidden': 'true'
            }), initial);
        }
        if (scope.kind == 'folder') {
            return $.make('span', {
                className: 'NB-appearance-h4-icon NB-appearance-h4-icon-folder',
                'aria-hidden': 'true'
            }, [$(this.icon('folder-filled'))]);
        }
        return $.make('span', {
            className: 'NB-appearance-h4-icon NB-appearance-h4-icon-view',
            'aria-hidden': 'true'
        }, [$(this.icon('view-scope'))]);
    },

    // appearance_popover.js: renders or updates a parallel fixed-height H4 scope bar in place for
    // both View and Styles (neutral All ... slot vs tinted source bar with promote pill and X).
    fill_h4_bar: function ($bar, opts) {
        var scope = opts.scope;
        var color = (scope && scope.color) || '#4c73d6';
        $bar.attr('style', '--ap-scope-color: ' + color + ';')
            .toggleClass('NB-is-override', !!opts.is_override)
            .toggleClass('NB-is-global', !opts.is_override)
            .empty();

        if (opts.is_override) {
            var $name = this.set_node_text($.make('span', {
                className: 'NB-appearance-h4-name',
                title: scope.name
            }), scope.name);
            var $source = $.make('span', { className: 'NB-appearance-h4-source' }, [
                this.make_scope_icon(scope),
                $name
            ]);
            var $promote = this.set_node_text($.make('button', {
                type: 'button',
                className: 'NB-appearance-h4-promote',
                'data-action': opts.promote_action
            }), opts.promote_text);
            var $clear = $.make('button', {
                type: 'button',
                className: 'NB-appearance-h4-clear',
                'data-action': opts.clear_action,
                title: opts.revert_label
            }, '\u00d7').attr('aria-label', opts.revert_label);
            var $actions = $.make('span', { className: 'NB-appearance-h4-actions' }, [$promote, $clear]);
            $bar.append($source).append($actions);
        } else {
            var $global_name = this.set_node_text($.make('span', {
                className: 'NB-appearance-h4-name',
                title: opts.global_text
            }), opts.global_text);
            var $global_source = $.make('span', { className: 'NB-appearance-h4-source NB-appearance-h4-source-global' }, [
                $.make('span', {
                    className: 'NB-appearance-h4-icon NB-appearance-h4-icon-globe',
                    'aria-hidden': 'true'
                }, [$(this.icon('globe'))]),
                $global_name
            ]);
            var $hint = this.set_node_text($.make('span', {
                className: 'NB-appearance-h4-hint'
            }), this.scope_saves_per_label(scope.kind));
            $bar.append($global_source).append($hint);
        }
        return $bar;
    },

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
        var resolve_active_view = function () {
            var current_layout = (popover && popover.view_layout) || (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) || 'split';
            return is_mobile ?
                (area_name == 'grid' ? 'grid' : area_name == 'magazine' ? 'magazine' : 'list') :
                (_.contains(['full', 'split', 'list', 'magazine', 'grid'], current_layout) ? current_layout : 'split');
        };
        var active_view = resolve_active_view();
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
        var scope = this.active_scope(area_name);
        var $view_bar = null;
        var update_view_bar = function () {
            if (!$view_bar) return;
            var live_feed = NEWSBLUR.reader && NEWSBLUR.reader.active_feed;
            var live_scope = self.active_scope(area_name) || scope;
            if (!live_feed || !live_scope) return;
            var default_layout = NEWSBLUR.Preferences['story_layout'] || 'split';
            var display_default = is_mobile && NEWSBLUR.mobile_utils ?
                NEWSBLUR.mobile_utils.mobile_story_layout(default_layout) :
                default_layout;
            var default_label = self.layout_meta(display_default).label;
            var has_override = !!(NEWSBLUR.assets && NEWSBLUR.assets.has_layout_override && NEWSBLUR.assets.has_layout_override(live_feed));
            self.fill_h4_bar($view_bar, {
                scope: live_scope,
                is_override: has_override,
                global_text: interpolate(gettext('All feeds (%(layout)s)'), { layout: default_label }, true),
                promote_text: gettext('Use as default'),
                promote_action: 'promote-view',
                clear_action: 'clear-view',
                revert_label: interpolate(gettext('Revert to default (%(layout)s)'), { layout: default_label }, true)
            });
        };
        if (active_feed && scope) {
            $view_bar = $.make('div', { className: 'NB-appearance-h4-bar NB-appearance-view-scope-bar' });
            update_view_bar();
            children.push($view_bar);
        }
        var $switcher = $.make('div', { className: 'NB-appearance-view-switcher' }, children);
        var apply_layout_choice = function (target_layout, skip_save) {
            var focused = document.activeElement;
            var focus_view = focused && $switcher[0].contains(focused) && focused.matches(':focus-visible');
            var target_area = target_layout == 'full' ? 'detail' :
                (target_layout == 'split' && area_name == 'detail') ? 'detail' :
                self.area_for_layout(target_layout);
            self._switching_from_popover = true;
            try {
                if (NEWSBLUR.reader && NEWSBLUR.reader.active_feed) {
                    if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active()) {
                        var feed_id = NEWSBLUR.reader.active_feed;
                        var mobile_default = NEWSBLUR.mobile_utils ?
                            NEWSBLUR.mobile_utils.mobile_story_layout(NEWSBLUR.Preferences['story_layout'] || 'split') :
                            'list';
                        if (skip_save) {
                            if (NEWSBLUR.reader.active_story) {
                                NEWSBLUR.reader.active_story.set('selected', false);
                            }
                            NEWSBLUR.reader.switch_story_layout(NEWSBLUR.assets.view_setting(feed_id, 'layout'), true, { skip_save: true });
                            NEWSBLUR.app.mobile.update_titles_bar();
                        } else if (target_layout == mobile_default) {
                            if (NEWSBLUR.assets && NEWSBLUR.assets.clear_view_settings) {
                                NEWSBLUR.assets.clear_view_settings('layout', null, feed_id);
                            }
                            if (NEWSBLUR.reader.active_story) {
                                NEWSBLUR.reader.active_story.set('selected', false);
                            }
                            NEWSBLUR.reader.switch_story_layout(NEWSBLUR.assets.view_setting(feed_id, 'layout'), true, { skip_save: true });
                            NEWSBLUR.app.mobile.update_titles_bar();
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
            self.apply();
            update_view_bar();
            if (popover && popover.switch_area) {
                popover.switch_area(target_area, target_layout, focus_view);
            }
        };
        $switcher.on('keydown', '.NB-appearance-view-option, .NB-appearance-h4-promote[data-action="promote-view"], .NB-appearance-h4-clear[data-action="clear-view"]', this.press_on_key);
        $switcher.on('click', '.NB-appearance-view-option', function (e) {
            e.preventDefault();
            e.stopPropagation();
            apply_layout_choice($(this).attr('data-view'), false);
        });
        $switcher.on('click', '.NB-appearance-h4-clear[data-action="clear-view"]', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var feed_id = NEWSBLUR.reader && NEWSBLUR.reader.active_feed;
            if (!feed_id) return;
            var fallback_layout = NEWSBLUR.Preferences['story_layout'] || 'split';
            if (is_mobile && NEWSBLUR.mobile_utils) {
                fallback_layout = NEWSBLUR.mobile_utils.mobile_story_layout(fallback_layout);
            }
            if (NEWSBLUR.assets && NEWSBLUR.assets.clear_view_settings) {
                NEWSBLUR.assets.clear_view_settings('layout', null, feed_id);
            }
            apply_layout_choice(fallback_layout, true);
        });
        $switcher.on('click', '.NB-appearance-h4-promote[data-action="promote-view"]', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var feed_id = NEWSBLUR.reader && NEWSBLUR.reader.active_feed;
            if (!feed_id) return;
            var cur_default = NEWSBLUR.Preferences['story_layout'] || 'split';
            var target_default_layout = resolve_active_view();
            if (is_mobile && target_default_layout == 'list') {
                target_default_layout = _.contains(['split', 'list'], cur_default) ? cur_default : 'list';
            }
            if (NEWSBLUR.assets && NEWSBLUR.assets.preference) {
                NEWSBLUR.assets.preference('story_layout', target_default_layout);
            } else {
                NEWSBLUR.Preferences['story_layout'] = target_default_layout;
            }
            if (NEWSBLUR.assets && NEWSBLUR.assets.clear_view_settings) {
                NEWSBLUR.assets.clear_view_settings('layout', null, feed_id);
            }
            update_view_bar();
        });
        return $switcher;
    },

    // appearance_popover.js: render the Per-Style Variant pills for the currently selected Style.
    render_variants: function ($root, area_name) {
        var style = this.current_style(area_name);
        var active_variant = this.current_variant(area_name);
        var g_style = this.global_style(area_name);
        var g_variant = this.global_variant(area_name);
        var has_override = !!this.active_style_override(area_name);
        var variants = (style && style.variants) || [];
        var $box = $root.find('.NB-appearance-variant-box');
        if (!$box.length) return;
        $box.toggle(variants.length > 1);
        $root.find('.NB-appearance-variant-pills').each(function () {
            var $pills = $(this);
            if ($pills.empty) $pills.empty();
            if (variants.length <= 1) return;
            _.each(variants, function (v) {
                var chosen = active_variant && active_variant.id == v.id;
                var is_global_def = has_override && g_style && g_variant && style.name == g_style.name && v.id == g_variant.id;
                var $pill = $.make('div', {
                    className: 'NB-appearance-variant-pill' + (chosen ? ' NB-active' : '') + (is_global_def ? ' NB-appearance-global-default' : ''),
                    role: 'button'
                }, v.label).attr({
                    'data-variant': v.id,
                    'tabindex': 0,
                    'aria-pressed': chosen ? 'true' : 'false'
                });
                $pills.append($pill);
            });
        });
    },

    // appearance_popover.js: draw an area's controls into $el.
    attach: function ($el, area_name, popover) {
        var self = this;
        var area = this.areas()[area_name];
        var option = function (pref, value, label, icon, extra_class) {
            var $option = $.make('div', { className: 'NB-appearance-option ' + (extra_class || ''), role: 'button', title: label || '' });
            $option.attr({ 'data-pref': pref, 'data-value': value, 'tabindex': 0, 'aria-label': label });
            if (icon) $option.append($(self.icon(icon)));
            if (label) $option.append($.make('span', label));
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
        if (area_name == 'detail' && !this.has_open_story()) {
            $root.append(this.make_no_story_banner(popover));
        }

        // Fixed-height Styles heading row: left holds "<VIEW> STYLES", right holds inline Reset (zero height shift).
        var $reset_btn = $.make('button', {
            type: 'button',
            className: 'NB-appearance-inline-reset NB-hidden'
        }, [$(this.icon('reset')), $.make('span', { className: 'NB-appearance-reset-text' }, gettext('Reset'))]);
        var $styles_head = $.make('div', { className: 'NB-appearance-group-title NB-appearance-styles-head' }, [
            $.make('span', { className: 'NB-appearance-styles-title' }, this.styles_heading_label(area_name)),
            $reset_btn
        ]);

        var scope = this.active_scope(area_name);
        var family_children = [$styles_head];
        if (scope) {
            family_children.push($.make('div', { className: 'NB-appearance-h4-bar NB-appearance-style-scope-bar' }));
        }

        // Wrap style families + Per-Style Variant box (excluding Customize) in .NB-appearance-styles-body
        // so the colored left accent spine visually frames only the per-feed/folder style section.
        var $styles_body = $.make('div', { className: 'NB-appearance-styles-body' });
        _.each(area.style_groups, function (group) {
            var styles = _.where(area.styles, { group: group[0] });
            var $chips = $.make('div', { className: 'NB-appearance-options NB-appearance-presets' }, _.map(styles, function (style) {
                var $chip = $.make('div', {
                    className: 'NB-appearance-option NB-appearance-preset',
                    role: 'button'
                }, [
                    $.make('span', style.label)
                ]);
                return $chip.attr({ 'data-style': style.name, 'data-preset': style.name, 'tabindex': 0 });
            }));
            var $family = row(group[1], 'preset', $chips);
            $styles_body.append($family.addClass('NB-appearance-control-wraps NB-appearance-preset-group'));
        });
        var $variant_box = $.make('div', { className: 'NB-appearance-variant-box' }, [
            $.make('div', { className: 'NB-appearance-variant-label' }, gettext('Variant')),
            $.make('div', { className: 'NB-appearance-variant-pills' })
        ]);
        $styles_body.append($variant_box);
        family_children.push($styles_body);

        var $families = $.make('div', { className: 'NB-appearance-preset-groups' }, family_children);
        $root.append($families);

        _.each(area.groups, function (group) {
            var $group = $.make('div', { className: 'NB-appearance-group' + (group.layout ? ' NB-appearance-group-layout-' + group.layout : '') }, [
                $.make('div', { className: 'NB-appearance-group-title' }, group.title)
            ]);
            if (group.key) $group.addClass('NB-appearance-group-' + group.key);
            _.each(group.controls, function (control) {
                var $options = $.make('div', {
                    className: 'NB-appearance-options' + (control.spectrum ? ' NB-appearance-spectrum' : '')
                });
                if (control.switches) {
                    _.each(control.switches, function (item) {
                        var $switch = option(item.pref, 'toggle', item.label, null, 'NB-appearance-toggle NB-appearance-switch');
                        $switch.prepend($.make('span', { className: 'NB-appearance-switch-icon NB-appearance-switch-icon-' + item.pref }));
                        $options.append($switch);
                    });
                } else if (control.toggles) {
                    _.each(control.toggles, function (toggle) {
                        var pref = area.prefix + '_' + toggle.key;
                        var $tog = option(pref, 'toggle', toggle.label, toggle.icon, 'NB-appearance-toggle NB-appearance-show-chip NB-appearance-toggle-' + pref);
                        if (toggle.on_value) $tog.attr('data-on-value', toggle.on_value);
                        if (toggle.off_value) $tog.attr('data-off-value', toggle.off_value);
                        $options.append($tog);
                    });
                } else if (control.virtual) {
                    _.each(control.options, function (choice) {
                        var extra = 'NB-appearance-spec-opt' + (choice[5] ? ' NB-appearance-is-hide' : '');
                        var $choice = $.make('div', { className: 'NB-appearance-option ' + extra, role: 'button', title: choice[1] || '' });
                        $choice.attr({ 'data-virtual': control.virtual, 'data-value': choice[0], 'tabindex': 0, 'aria-label': choice[1] });
                        $choice.append($.make('span', choice[1]));
                        $options.append($choice);
                    });
                    if (control.virtual == 'st_image_tier' || control.virtual == 'ss_image_tier') {
                        var $show = $.make('div', { className: 'NB-appearance-option NB-appearance-spec-opt', role: 'button', title: gettext('Show') });
                        $show.attr({ 'data-virtual': control.virtual, 'data-value': 'show', 'tabindex': 0, 'aria-label': gettext('Show') });
                        $show.append($.make('span', gettext('Show')));
                        $options.append($show);
                    }
                } else {
                    var pref = control.pref || (area.prefix + '_' + control.key);
                    _.each(control.options, function (choice) {
                        var locked = choice[3] && !NEWSBLUR.Globals.is_premium;
                        var extra = (control.spectrum ? 'NB-appearance-spec-opt' : '') +
                            (choice[5] ? ' NB-appearance-is-hide' : '') +
                            (locked ? ' NB-disabled' : '');
                        var $choice = option(pref, choice[0], choice[1], choice[2], extra.trim());
                        if (choice[4]) $choice.attr({ 'title': choice[4], 'aria-label': choice[4] });
                        $options.append($choice);
                    });
                }
                var $row = row(control.label, control.icon, $options);
                if (control.virtual) {
                    $row.addClass('NB-appearance-control-' + control.virtual);
                } else if (control.control_key) {
                    $row.addClass('NB-appearance-control-' + control.control_key);
                } else if (control.pref || control.key) {
                    $row.addClass('NB-appearance-control-' + (control.pref || area.prefix + '_' + control.key));
                }
                if (control.toggles) {
                    $row.addClass('NB-appearance-control-show');
                }
                if (control.switches || control.wraps) $row.addClass('NB-appearance-control-wraps');
                $group.append($row);
            });
            $root.append($group);
        });
        if (area.note) $root.append($.make('div', { className: 'NB-appearance-note' }).append(area.note));

        $root.on('keydown', '.NB-appearance-option, .NB-appearance-variant-pill, .NB-appearance-inline-reset, .NB-appearance-h4-promote[data-action="promote-style"], .NB-appearance-h4-clear[data-action="clear-style"]', this.press_on_key);
        $root.on('click', '.NB-appearance-h4-promote[data-action="promote-style"]', function (e) {
            e.preventDefault();
            e.stopPropagation();
            self.promote_style_to_default(area_name);
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-h4-clear[data-action="clear-style"]', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var active_scope = self.active_scope(area_name);
            if (!active_scope) return;
            if (self.active_style_override(area_name)) {
                NEWSBLUR.assets.clear_style_override(active_scope.feed_id, area_name);
                NEWSBLUR.reader.apply_story_styling(true);
            }
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-preset', function (e) {
            e.stopPropagation();
            self.choose_style(area_name, $(this).attr('data-style') || $(this).attr('data-preset'));
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-variant-pill', function (e) {
            e.stopPropagation();
            self.choose_variant(area_name, $(this).attr('data-variant'));
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-inline-reset', function (e) {
            e.preventDefault();
            e.stopPropagation();
            self.reset_style(area_name);
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-option[data-virtual]', function (e) {
            e.stopPropagation();
            var $opt = $(this);
            self.change_virtual(area_name, $opt.attr('data-virtual'), $opt.attr('data-value'));
            self.mark($root, area_name);
        });
        $root.on('click', '.NB-appearance-option[data-pref]', function (e) {
            e.stopPropagation();
            var $option = $(this);
            if ($option.hasClass('NB-disabled')) return;
            var pref = $option.attr('data-pref');
            var value = $option.attr('data-value');
            if (value == 'toggle') {
                var on_val = $option.attr('data-on-value') || 'on';
                var off_val = $option.attr('data-off-value') || 'off';
                value = $option.hasClass('NB-active') ? off_val : on_val;
            }
            self.change(area_name, pref, value);
            self.mark($root, area_name);
        });
        $el.append($root);
        this.mark($root, area_name);
        return $root;
    },

    mark_story_positions: function ($root) {
        var $content = $('.NB-feed-story .NB-story-content-wrapper:visible').first();
        $root.find('.NB-appearance-control-story_position').toggle(!$content.length || $content.width() > 700);
    },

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

        if (area_name == 'grid' && $('body').hasClass('NB-mobile') && _.contains(['3', '4'], values.sg_cols)) {
            values.sg_cols = '2';
        }
        var style = this.current_style(area_name);
        var variant = this.current_variant(area_name);
        var g_style = this.global_style(area_name);
        var baseline = this.style_baseline(area_name, style, variant);
        var modified = this.is_modified(area_name);
        var scope = this.active_scope(area_name);
        var has_style_override = !!this.active_style_override(area_name);
        var reader = NEWSBLUR.reader;
        var layout = reader && reader.story_layout;
        var site_name = !this.is_single_feed();

        var fixed_titles_image = this.is_linear_area(area_name) && (
            _.contains(['timeline', 'cover', 'duplex'], style.name) ||
            (style.name == 'card' && variant.id == 'banner') ||
            (style.name == 'gazette' && variant.id == 'front-page')
        );
        var fixed_grid_aspect = area_name == 'grid' && (
            values.sg_height != 'auto' || _.contains(['bento', 'cover', 'glass'], style.name)
        );

        // Update Style chips (sticky selection + amber modified dot + global default indicator tick).
        $root.find('.NB-appearance-preset').each(function () {
            var $chip = $(this);
            var chip_style = $chip.attr('data-style') || $chip.attr('data-preset');
            var chosen = !!style && style.name == chip_style;
            var is_global_default = has_style_override && !!g_style && g_style.name == chip_style;
            $chip.toggleClass('NB-active', chosen)
                .toggleClass('NB-modified', chosen && modified)
                .toggleClass('NB-appearance-global-default', is_global_default)
                .attr({
                    'aria-pressed': chosen ? 'true' : 'false',
                    'title': (is_global_default && !chosen) ? gettext('Default style (tap to revert)') : ''
                });
        });

        // Update inline Reset button in fixed-height Styles heading row.
        $root.find('.NB-appearance-inline-reset').each(function () {
            var $btn = $(this);
            var title = interpolate(gettext('Reset to %(style)s'), { style: style.label }, true);
            $btn.toggleClass('NB-hidden', !modified)
                .attr({ 'aria-hidden': modified ? 'false' : 'true', 'tabindex': modified ? 0 : -1, 'title': title, 'aria-label': title });
        });

        // Update parallel H4 Styles scope bar and colored left accent spine.
        if (scope) {
            var g_label = g_style ? g_style.label : style.label;
            $root.find('.NB-appearance-style-scope-bar').each(function () {
                self.fill_h4_bar($(this), {
                    scope: scope,
                    is_override: has_style_override,
                    global_text: self.scope_all_views_label(area_name, g_label),
                    promote_text: self.scope_promote_label(area_name),
                    promote_action: 'promote-style',
                    clear_action: 'clear-style',
                    revert_label: interpolate(gettext('Revert to default (%(style)s)'), { style: g_label }, true)
                });
            });
            $root.find('.NB-appearance-styles-body').each(function () {
                $(this)
                    .toggleClass('NB-is-override', has_style_override)
                    .attr('style', '--ap-scope-color: ' + (scope.color || '#4c73d6') + ';');
            });
        }

        // Update Per-Style Variant pills.
        this.render_variants($root, area_name);

        // Update standard option chips & spectrums.
        $root.find('.NB-appearance-option[data-pref]').each(function () {
            var $option = $(this);
            var pref = $option.attr('data-pref');
            var value = values[pref];
            var choice = $option.attr('data-value');
            var on_val = $option.attr('data-on-value') || 'on';
            var active = $option.hasClass('NB-appearance-toggle') ? String(value) == on_val : String(value) == choice;
            var setting = _.find(settings, function (s) { return s.pref == pref; });
            var expected = setting ? (pref in baseline ? baseline[pref] : setting.def) : undefined;
            var is_def = !$option.hasClass('NB-appearance-toggle') && expected !== undefined && String(expected) == choice;

            if (pref == 'fl_counts' && (choice == 'square' || choice == 'hidden')) {
                var label = choice == 'square' ?
                    (style.name == 'dots' ? gettext('Dots') : gettext('Square')) :
                    (style.name == 'large' ? gettext('Subtitle') : gettext('Hide'));
                $option.attr({ 'aria-label': label, title: label });
                $option.find('span').each(function () { this.textContent = label; });
            }
            if (pref == 'ss_place' || pref == 'st_place') {
                var is_wire_place = style.name == 'wire';
                var place_preview_pref = pref == 'ss_place' ? 'ss_content_preview' : 'show_content_preview';
                var hide_middle = is_wire_place || values[place_preview_pref] == 'title';
                var hide_split = is_wire_place;
                var place_label = is_wire_place ?
                    (choice == 'above' ? gettext('Start') : choice == 'below' ? gettext('End') : choice == 'split' ? gettext('Split') : gettext('Middle')) :
                    (choice == 'above' ? gettext('Above') : choice == 'between' ? gettext('Middle') : choice == 'split' ? gettext('Split') : gettext('Below'));
                $option.attr({ 'aria-label': place_label, title: place_label });
                $option.find('span').each(function () { this.textContent = place_label; });
                var place_visible = (!hide_middle || choice != 'between') && (!hide_split || choice != 'split');
                $option.toggle(place_visible);
                if (!place_visible) active = false;
                if (choice == 'below') {
                    if (hide_middle && String(value) == 'between') active = true;
                    if (hide_middle && String(expected) == 'between') is_def = true;
                    if (hide_split && String(value) == 'split') active = true;
                    if (hide_split && String(expected) == 'split') is_def = true;
                }
            }
            if (pref == 'ss_site' || pref == 'st_site' || pref == 'sg_site' || pref == 'sm_site' ||
                pref == 'ss_siteicon' || pref == 'st_siteicon') {
                $option.toggle(site_name);
            }
            if (pref == 'sd_bar' && choice == 'scroll') {
                $option.toggle(style.name != 'standard');
            }
            if (pref == 'sd_bar_title') {
                $option.toggle(values.sd_bar != 'off');
            }
            if (pref == 'sg_aspect' && fixed_grid_aspect) {
                var keep_choice = choice == 'none' || choice == String(value) || (value == 'none' && choice == '16x10');
                $option.toggle(keep_choice);
            } else if (pref == 'sg_aspect') {
                $option.toggle(true);
            }
            $option.toggleClass('NB-active', active)
                .toggleClass('NB-appearance-default', is_def)
                .attr('aria-pressed', active ? 'true' : 'false');
        });

        // Update virtual spectrum controls (Titles Image, Magazine Image, Detail Tags).
        $root.find('.NB-appearance-option[data-virtual]').each(function () {
            var $option = $(this);
            var vkey = $option.attr('data-virtual');
            var choice = $option.attr('data-value');
            var cur = self.virtual_value(area_name, vkey, values);
            var def = self.virtual_default(area_name, vkey, baseline);
            var visible = true;
            var active = choice == cur;
            var is_def = choice == def;

            if (vkey == 'st_image_tier' || vkey == 'ss_image_tier') {
                if (fixed_titles_image) {
                    visible = choice == 'none' || choice == 'show';
                    active = choice == 'show' ? cur != 'none' : cur == 'none';
                    is_def = choice == 'show' ? def != 'none' : def == 'none';
                } else {
                    visible = choice != 'show';
                }
            }
            $option.toggle(visible)
                .toggleClass('NB-active', visible && active)
                .toggleClass('NB-appearance-default', visible && is_def)
                .attr('aria-pressed', visible && active ? 'true' : 'false');
        });

        var fixed_titles_place = this.is_linear_area(area_name) && (
            _.contains(['timeline', 'dateline', 'block', 'cover', 'duplex'], style.name) ||
            (style.name == 'gazette' && variant.id == 'front-page') ||
            (style.name == 'card' && variant.id == 'banner')
        );
        // Contextual control visibility per area.
        if (area_name == 'feeds') {
            $root.find('.NB-appearance-control-feed_font').toggle(style.name != 'terminal');
        } else if (area_name == 'split') {
            var split_single = values.ss_list_style == 'single' && !$('body').hasClass('NB-mobile');
            var split_has_site = site_name && (values.ss_siteicon == 'on' || values.ss_site == 'on');
            var split_has_byline = style.name == 'wire' ?
                split_has_site :
                (split_has_site || values.ss_author == 'on' || values.ss_time == 'on');
            $root.find('.NB-appearance-control-ss_place').toggle(!fixed_titles_place && !split_single && split_has_byline);
            var split_order_visible = values.ss_author == 'on' && values.ss_time == 'on' &&
                style.name != 'dateline' && values.ss_meta != 'time' && !split_single;
            $root.find('.NB-appearance-control-ss_order').toggle(split_order_visible);
            $root.find('.NB-appearance-control-ss_image_tier').toggle(style.name != 'wire');
            $root.find('.NB-appearance-control-ss_image_side').toggle(
                style.name != 'wire' && !fixed_titles_image && values.ss_image_preview != 'none'
            );
            $root.find('.NB-appearance-control-ss_content_preview').toggle(style.name != 'cover');
            $root.find('.NB-appearance-control-ss_pcolor').toggle(style.name != 'cover' && values.ss_content_preview != 'title');
            $root.find('.NB-appearance-control-ss_font').toggle(style.name != 'terminal');
            $root.find('.NB-appearance-control-story_pane_anchor').toggle(!$('body').hasClass('NB-mobile'));
            var split_horizontal = _.contains(['north', 'south'], values.story_pane_anchor);
            var split_column_visible = !$('body').hasClass('NB-mobile') && split_horizontal;
            if (split_column_visible) {
                var split_pane = $('#story_titles.NB-layout-split')[0];
                if (split_pane) {
                    var split_available = pane_width || split_pane.clientWidth;
                    if (split_available) split_column_visible = split_available > this.linear_column_width(split_pane);
                }
            }
            $root.find('.NB-appearance-control-ss_column').toggle(split_column_visible);
        } else if (area_name == 'titles') {
            var titles_single = values.list_style == 'single' && !$('body').hasClass('NB-mobile');
            var titles_has_site = site_name && (values.st_siteicon == 'on' || values.st_site == 'on');
            var titles_has_byline = style.name == 'wire' ?
                titles_has_site :
                (titles_has_site || values.st_author == 'on' || values.st_time == 'on');
            $root.find('.NB-appearance-control-st_place').toggle(!fixed_titles_place && !titles_single && titles_has_byline);
            var titles_order_visible = values.st_author == 'on' && values.st_time == 'on' &&
                style.name != 'dateline' && values.st_meta != 'time' && !titles_single;
            $root.find('.NB-appearance-control-st_order').toggle(titles_order_visible);
            $root.find('.NB-appearance-control-st_image_tier').toggle(style.name != 'wire');
            $root.find('.NB-appearance-control-st_image_side').toggle(
                style.name != 'wire' && !fixed_titles_image && values.image_preview != 'none'
            );
            $root.find('.NB-appearance-control-show_content_preview').toggle(style.name != 'cover');
            $root.find('.NB-appearance-control-st_pcolor').toggle(style.name != 'cover' && values.show_content_preview != 'title');
            $root.find('.NB-appearance-control-feed_font').toggle(style.name != 'terminal');
            var titles_column_visible = !$('body').hasClass('NB-mobile');
            if (titles_column_visible) {
                var titles_pane = $('#story_titles.NB-layout-list')[0];
                if (titles_pane) {
                    var titles_available = pane_width || titles_pane.clientWidth;
                    if (titles_available) titles_column_visible = titles_available > this.linear_column_width(titles_pane);
                }
            }
            $root.find('.NB-appearance-control-st_column').toggle(titles_column_visible);
        } else if (area_name == 'magazine') {
            var pane = $('#story_titles.NB-layout-magazine')[0];
            if (pane) {
                var computed = window.getComputedStyle(pane);
                var column = parseFloat(computed.getPropertyValue('--sm-max-width')) +
                    2 * parseFloat(computed.getPropertyValue('--sm-pad-x'));
                var available = pane_width || pane.clientWidth;
                $root.find('.NB-appearance-control-sm_column').toggle(!$('body').hasClass('NB-mobile') && available > column);
            }
            $root.find('.NB-appearance-control-sm_preview').toggle(style.name != 'cover');
        } else if (area_name == 'grid') {
            $root.find('.NB-appearance-control-sg_preview').toggle(style.name != 'cover' && style.name != 'polaroid');
        } else if (area_name == 'detail') {
            var has_actions = $('body').hasClass('NB-pref-manual-read') || _.some(settings, function (setting) {
                return setting.switched && values[setting.pref] == 'on';
            });
            $root.find('.NB-appearance-control-sd_actionrest').toggle(has_actions);
            var bar_shown = values.sd_bar != 'off' || style.name == 'standard';
            $root.find('.NB-appearance-control-sd_bar_color').toggle(bar_shown);
            $root.find('.NB-appearance-control-sd_bar_size').toggle(bar_shown);
            $root.find('.NB-appearance-control-sd_bar_show').toggle(bar_shown);
            this.mark_story_positions($root);
            $root.find('.NB-appearance-group-layout-split').toggle(layout == 'split');
        }
    },

    press_on_key: function (e) {
        if (e.which != 13 && e.which != 32) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        $(this).trigger('click');
        if ($(this).is('.NB-appearance-trigger, .NB-taskbar-options')) {
            NEWSBLUR.Appearance.focus_menu();
        }
    },

    focus_menu: function (focus_view) {
        var menu = this.active_popover;
        if (!menu) return;
        menu.$(focus_view ? '.NB-appearance-view-option.NB-active' : '.NB-appearance-tab.NB-active').trigger('focus');
    },

    make_trigger: function (area_name, options) {
        options = options || {};
        var $trigger = $.make('div', { className: 'NB-appearance-trigger NB-appearance-trigger-' + area_name + ' ' + (options.className || ''), role: 'button' });
        $trigger.attr({ 'data-area': area_name, 'tabindex': 0 });
        $trigger.on('keydown', this.press_on_key);
        this.fill_trigger($trigger);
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
        var style = this.current_style(resolved);
        var modified = this.is_modified(resolved);
        var name = area.label + ': ' + style.label + (modified ? ' (' + gettext('Modified') + ')' : '');
        $trigger.empty().attr({ 'title': name, 'aria-label': name });
        $trigger.toggleClass('NB-modified', modified);
        $trigger.append($(this.icon('sliders')));
        if (!$trigger.hasClass('NB-appearance-trigger-icon')) {
            $trigger.append($.make('span', { className: 'NB-appearance-trigger-label' }, gettext('Style')));
            var $val = $.make('span', { className: 'NB-appearance-trigger-value' }, style.label);
            $trigger.append($val);
        }
    },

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
        var layout = (NEWSBLUR.reader && NEWSBLUR.reader.story_layout) || 'split';
        var meta = this.layout_meta(layout);
        var area_name = this.taskbar_area();
        var style = this.current_style(area_name);
        var modified = this.is_modified(area_name);
        var style_label = style.label;
        var accessible_label = gettext('Style') + ': ' + meta.label + ' \u00b7 ' + style_label + (modified ? ' (' + gettext('Modified') + ')' : '');
        var $style = $('.NB-taskbar-options');
        $style.empty().attr({ 'title': accessible_label, 'aria-label': accessible_label });
        if (modified) $style.addClass('NB-modified');
        else $style.removeClass('NB-modified');
        $style.append($.make('span', { className: 'NB-appearance-layout-icon ' + meta.icon_class, 'aria-hidden': 'true' }));
        $style.append($.make('span', { className: 'NB-taskbar-style-layout' }, meta.label));
        var $val = $.make('span', { className: 'NB-appearance-trigger-value' }, style_label);
        $style.append($val);
        $style.append($.make('div', { className: 'NB-icon' }));
    },

    open_taskbar_menu: function ($anchor) {
        var opts = this.taskbar_popover_options($anchor);
        var area_name = this.taskbar_area();
        if (area_name == 'detail') {
            return NEWSBLUR.StoryOptionsPopover.create(opts);
        }
        return NEWSBLUR.AppearancePopover.create(_.extend({ area: area_name }, opts));
    },

    fit_width: function ($el) {
        var $measure = $.make('div', { className: 'NB-appearance-measure' }).append($el).appendTo('body');
        $measure.addClass('NB-appearance-measure-names');
        var label_width = _.max($el.find('.NB-appearance-label').map(function () {
            return Math.ceil(this.getBoundingClientRect().width);
        }).get());
        if (label_width > 0) $el.css('--ap-label-width', (label_width + 10) + 'px');
        $measure.removeClass('NB-appearance-measure-names');
        var width = Math.max(460, Math.ceil($el.outerWidth()) + 18);
        $el.detach();
        $measure.remove();
        return Math.min(width, $(window).width() - 24);
    },

    settle_width: function (popover) {
        var taken = popover.options.width - popover.$el.outerWidth();
        if (taken > 0) popover.$popover.width(popover.$popover.width() + taken);
        this.align_menu(popover);
    },

    // appearance_popover.js: concise status summary for the V6 Story titles appearance row in
    // views/feed_options_popover.js (layout, active style, override flag, and preview state).
    titles_summary: function (area_name, options) {
        var on_dashboard = !!(options && options.on_dashboard);
        var dash_ov = (on_dashboard && options && options.feed_id) ?
            this.dashboard_linear_override(options.feed_id) :
            null;
        var area = dash_ov ? dash_ov.area : (area_name || (on_dashboard ? this.active_linear_area() : this.active_titles_area()));
        var layout = area == 'titles' ? 'list' : area;
        var style = dash_ov ? dash_ov.style : (on_dashboard ? this.global_style(area) : this.current_style(area));
        var is_override = on_dashboard ? !!dash_ov : !!this.active_style_override(area);
        var preview_prefs = {
            split: 'ss_content_preview',
            titles: 'show_content_preview',
            magazine: 'sm_preview',
            grid: 'sg_preview'
        };
        var preview_labels = {
            title: gettext('Hide preview'),
            small: gettext('Short'),
            medium: gettext('Medium'),
            large: gettext('Long')
        };
        var preview_pref = preview_prefs[area];
        var preview_val = preview_pref ?
            (on_dashboard ?
                this.effective_pref_for_override(preview_pref, area, dash_ov) :
                this.effective_pref(preview_pref, area)) :
            null;
        var preview_label = (style && style.name == 'cover' && this.is_linear_area(area)) ?
            null :
            (preview_labels[preview_val] || null);
        return {
            area: area,
            layout: layout,
            layout_label: this.layout_meta(layout).label,
            style_name: style ? style.name : 'standard',
            style_label: style ? style.label : gettext('Standard'),
            is_override: is_override,
            preview_label: preview_label
        };
    },

    align_menu: function (popover) {
        var $anchor = popover.anchor();
        if ($('body').hasClass('NB-mobile') || !$anchor.is(':visible')) return;
        var rtl = NEWSBLUR.utils.is_rtl();
        var button = $anchor[0].getBoundingClientRect();
        if ($anchor.is('.NB-taskbar-options')) {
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
        if ($anchor.is('.NB-appearance-trigger-titles, .NB-feedbar-options')) {
            position -= popover.options.offset.left + width;
            var height = popover.$popover.outerHeight();
            var top = button.top + popover.options.offset.top;
            popover.$popover.css('top', Math.max(8, Math.min(document.documentElement.clientHeight - height - 8, top)));
        } else if ($anchor.is('.NB-appearance-trigger-feeds')) {
            position -= 16;
            var height = popover.$popover.outerHeight();
            var margin_top = parseFloat(popover.$popover.css('margin-top')) || 0;
            var top = button.bottom;
            popover.$popover.css('top', Math.max(8, Math.min(document.documentElement.clientHeight - height - margin_top - 8, top)));
        }
        var inset = Math.max(8, Math.min(viewport - width - 8, position));
        popover.$popover.css(rtl ? { right: inset, left: 'auto' } : { left: inset, right: 'auto' });
        var arrow = start + button.width / 2 - inset;
        popover.$popover.children('.arrow').css(rtl ? 'right' : 'left', Math.max(20, Math.min(width - 20, arrow)));
    },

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
        popover.$el.off('keydown.appearance_escape').on('keydown.appearance_escape', function (e) {
            if (e.which == 27) popover.anchor().trigger('focus');
        });
        $tabs.on('keydown', '.NB-appearance-tab', this.press_on_key);
        $tabs.on('click', '.NB-appearance-tab:not(.NB-active)', function () {
            var name = $(this).attr('data-area');
            var keyboard = this.matches(':focus-visible');
            var here = _.pick(popover.options, 'anchor', 'placement', 'offset', 'overlay_top', 'overlay_bottom', 'scope_feed_id');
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

    open_area: function (area_name, fallback) {
        var on_splash = !!(NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.splash_page_frontmost);
        var trigger_key = this.is_titles_area(area_name) ? 'titles' : area_name;
        var target_area = (area_name == 'titles' && !(fallback && fallback.view_layout)) ?
            (on_splash ? this.active_linear_area() : this.active_titles_area()) :
            area_name;
        var buttons = { feeds: '.NB-appearance-trigger-feeds', titles: '.NB-appearance-trigger-titles', detail: '.NB-taskbar-options' };
        var selector = buttons[trigger_key];
        // appearance_popover.js: on the Dashboard (#NB-splash), story titles and taskbar buttons
        // sit behind the splash overlay, so use the caller's fallback anchor instead.
        var $button = (on_splash && trigger_key != 'feeds') ? $() : $(selector).filter(':visible').first();
        var where;
        if ($button.length) {
            where = {
                feeds: { placement: '-bottom', offset: { top: $button.outerHeight(), left: 0 }, overlay_top: true, overlay_bottom: false },
                titles: { placement: '-bottom right', offset: { top: $button.outerHeight() + 14, left: -140 }, overlay_top: true, overlay_bottom: false },
                detail: this.taskbar_popover_options($button)
            }[trigger_key];
            where.anchor = function () {
                return $(selector).filter(':visible').first();
            };
            if (fallback && fallback.scope_feed_id !== undefined) {
                where.scope_feed_id = fallback.scope_feed_id;
            }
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

    pin_inherited: function (pref) {
        var self = this;
        _.each(['titles', 'split', 'magazine', 'grid'], function (area_name) {
            _.each(self.settings(area_name), function (setting) {
                var current = NEWSBLUR.Preferences[setting.pref];
                var is_unset = current === undefined || current === null || current === '';
                if (!is_unset) return;
                if (setting.inherit == pref) {
                    var inherited = self.global_value(setting);
                    if (inherited !== undefined) {
                        NEWSBLUR.assets.preference(setting.pref, inherited);
                    }
                } else if (pref == 'show_content_preview' && (setting.pref == 'sm_preview' || setting.pref == 'sg_preview')) {
                    var legacy_preview = NEWSBLUR.Preferences.show_content_preview;
                    if (legacy_preview === 'title' || legacy_preview === 0 || legacy_preview === '0' ||
                        legacy_preview === false || legacy_preview === 'false') {
                        NEWSBLUR.assets.preference(setting.pref, 'title');
                    }
                } else if (pref == 'image_preview' && (setting.pref == 'sm_image' || setting.pref == 'sg_aspect')) {
                    var legacy_image = NEWSBLUR.Preferences.image_preview;
                    if (legacy_image === 'none' || legacy_image === false || legacy_image === 'false') {
                        NEWSBLUR.assets.preference(setting.pref, 'none');
                    }
                }
            });
        });
    },

    pin_carried_over: function (pref) {
        var prefs = NEWSBLUR.Preferences;
        if (pref == 'st_title' && prefs.st_title == 'larger' && !prefs.st_size) {
            NEWSBLUR.assets.preference('st_size', 'xl');
        }
        if (pref == 'fl_folders' && prefs.fl_folders == 'quiet' && !prefs.fl_fweight) {
            NEWSBLUR.assets.preference('fl_fweight', 'medium');
        }
        if (_.contains(['ss_site', 'st_site', 'sm_site', 'sg_site'], pref)) {
            var icon_pref = pref + 'icon';
            if (!prefs[icon_pref]) {
                NEWSBLUR.assets.preference(icon_pref, prefs[pref] == 'off' ? 'off' : 'on');
            }
        }
    },

    initialize: function () {
        var self = this;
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
        this.$trigger = $(_.result(this.options, 'anchor')).filter('.NB-appearance-trigger, .NB-taskbar-options, .NB-feedbar-options').addClass('NB-active');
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

    resize_titles: function (pane_width) {
        var mobile = $('body').hasClass('NB-mobile');
        var area = this.options.area;
        var switched = mobile != this.mobile;
        if (switched) {
            this.mobile = mobile;
            if (mobile && area == 'split') {
                NEWSBLUR.Appearance.apply();
                this.switch_area('titles', 'list');
                return;
            }
            if (!mobile && area == 'titles' && NEWSBLUR.reader && NEWSBLUR.reader.story_layout == 'split') {
                NEWSBLUR.Appearance.apply();
                this.switch_area('split', 'split');
                return;
            }
            this.$('.NB-appearance-view-switcher').replaceWith(NEWSBLUR.Appearance.make_view_switcher(area, this));
        }
        if (switched || area == 'magazine' || area == 'titles' || area == 'split') {
            NEWSBLUR.Appearance.mark(this.$el, area, pane_width);
        }
        if (switched) this.fit_area();
        else NEWSBLUR.Appearance.align_menu(this);
    },

    switch_area: function (area_name, view_layout, focus_view) {
        if (!this.$popover) return;
        if (area_name == 'detail') {
            var $cur_anchor = this.anchor();
            var where = ($cur_anchor && $cur_anchor.is('.NB-taskbar-options')) ?
                NEWSBLUR.Appearance.taskbar_popover_options($cur_anchor) :
                _.pick(this.options, 'anchor', 'placement', 'offset', 'overlay_top', 'overlay_bottom');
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
            var self_pop = this;
            _.defer(function () {
                if (self_pop.$popover && self_pop.$popover.is(':visible')) {
                    NEWSBLUR.Appearance.settle_width(self_pop);
                }
            });
        }
        this.$el.scrollTop(0);
        this.$trigger = $(_.result(this.options, 'anchor')).filter('.NB-appearance-trigger, .NB-taskbar-options, .NB-feedbar-options').addClass('NB-active');
    }

});

$(document).ready(function () {
    NEWSBLUR.Appearance.initialize();
});
