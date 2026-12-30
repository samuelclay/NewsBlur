// keyboard_shortcuts.js: Centralized keyboard shortcut registry, presets,
// conflict detection, account persistence, chord HUD, and runtime dispatcher.

(function ($) {

    var IS_MAC = typeof navigator !== 'undefined' &&
        /Mac|iPod|iPhone|iPad/i.test(navigator.platform || navigator.userAgent || '');

    var MODIFIER_ORDER = ['ctrl', 'alt', 'shift', 'meta'];
    var MODIFIER_ALIASES = {
        control: 'ctrl',
        ctl: 'ctrl',
        option: 'alt',
        opt: 'alt',
        cmd: 'meta',
        command: 'meta',
        super: 'meta',
        win: 'meta'
    };

    var KEY_ALIASES = {
        'return': 'enter',
        'escape': 'esc',
        ' ': 'space',
        'spacebar': 'space',
        'arrowdown': 'down',
        'arrowup': 'up',
        'arrowleft': 'left',
        'arrowright': 'right',
        'delete': 'del',
        'pgup': 'pageup',
        'pgdn': 'pagedown',
        'plus': '+',
        'minus': '-',
        'question': '?'
    };

    var VALID_NAMED_KEYS = {
        enter: true, esc: true, space: true, tab: true, backspace: true,
        del: true, insert: true, up: true, down: true, left: true, right: true,
        home: true, end: true, pageup: true, pagedown: true,
        f1: true, f2: true, f3: true, f4: true, f5: true, f6: true,
        f7: true, f8: true, f9: true, f10: true, f11: true, f12: true
    };

    var SHIFTED_SYMBOLS = '?!@#$%^&*()_+{}|:"<>~';
    var SHIFT_UNSHIFTED_MAP = {
        '/': '?',
        '=': '+',
        '[': '{',
        ']': '}'
    };

    var BROWSER_RESERVED = {
        'meta+w': true, 'meta+q': true, 'meta+t': true, 'meta+r': true,
        'meta+l': true, 'meta+n': true, 'meta+tab': true,
        'ctrl+w': true, 'ctrl+t': true, 'ctrl+n': true, 'ctrl+tab': true
    };

    var CODE_FALLBACK_SYMBOLS = {
        Minus: '-', Equal: '=', BracketLeft: '[', BracketRight: ']',
        Backslash: '\\', Semicolon: ';', Quote: "'", Backquote: '`',
        Comma: ',', Period: '.', Slash: '/'
    };

    var KEY_DISPLAY_LABELS = {
        enter: 'Enter',
        esc: 'Esc',
        space: 'Space',
        tab: 'Tab',
        backspace: 'Bksp',
        del: 'Del',
        insert: 'Ins',
        up: '\u2191',
        down: '\u2193',
        left: '\u2190',
        right: '\u2192',
        home: 'Home',
        end: 'End',
        pageup: 'PgUp',
        pagedown: 'PgDn',
        ctrl: 'Ctrl',
        alt: IS_MAC ? 'Option' : 'Alt',
        shift: 'Shift',
        meta: IS_MAC ? 'Cmd' : 'Meta'
    };

    var CATEGORIES = [
        { id: 'all', label: function () { return gettext('All'); } },
        { id: 'stories', label: function () { return gettext('Stories'); } },
        { id: 'feeds', label: function () { return gettext('Feeds & Folders'); } },
        { id: 'views', label: function () { return gettext('Views & Layout'); } },
        { id: 'goto', label: function () { return gettext('Go To & Tools'); } }
    ];

    var GROUPS = {
        reading: function () { return gettext('Reading & moving'); },
        story_actions: function () { return gettext('Story actions'); },
        subscriptions: function () { return gettext('Navigating subscriptions'); },
        feed_management: function () { return gettext('Filtering, sorting & management'); },
        story_views: function () { return gettext('Story views'); },
        appearance: function () { return gettext('Panes, layouts & theme'); },
        jump_to: function () { return gettext('Jump to section'); },
        tools: function () { return gettext('Search & dialogs'); }
    };

    var ACTIONS = [
        // Stories — Reading & moving
        {
            id: 'next_story',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Next story'); },
            description: function () { return gettext('Select the next story in the list'); }
        },
        {
            id: 'previous_story',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Previous story'); },
            description: function () { return gettext('Select the previous story in the list'); }
        },
        {
            id: 'next_unread_story',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Next unread story'); },
            description: function () { return gettext('Jump to the next unread story across feeds'); }
        },
        {
            id: 'previous_visited_story',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Previously viewed story'); },
            description: function () { return gettext('Step back to the last story you read'); }
        },
        {
            id: 'oldest_unread_story',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Oldest unread story'); },
            description: function () { return gettext('Jump to the oldest unread story in this feed'); }
        },
        {
            id: 'page_down',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Page down'); },
            description: function () { return gettext('Scroll down a page or advance to the next unread story'); }
        },
        {
            id: 'page_up',
            category: 'stories',
            group: 'reading',
            label: function () { return gettext('Page up'); },
            description: function () { return gettext('Scroll up a page inside the current story'); }
        },
        {
            id: 'scroll_story_down',
            category: 'stories',
            group: 'reading',
            is_new: true,
            label: function () { return gettext('Scroll down in story'); },
            description: function () { return gettext('Scroll smoothly downward without jumping stories'); }
        },
        {
            id: 'scroll_story_up',
            category: 'stories',
            group: 'reading',
            is_new: true,
            label: function () { return gettext('Scroll up in story'); },
            description: function () { return gettext('Scroll smoothly upward inside the current story'); }
        },
        {
            id: 'first_story',
            category: 'stories',
            group: 'reading',
            is_new: true,
            label: function () { return gettext('Jump to first story'); },
            description: function () { return gettext('Select the first visible story in the list'); }
        },
        {
            id: 'last_story',
            category: 'stories',
            group: 'reading',
            is_new: true,
            label: function () { return gettext('Jump to last story'); },
            description: function () { return gettext('Select the last loaded story in the list'); }
        },

        // Stories — Story actions
        {
            id: 'toggle_read',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Toggle read / unread'); },
            description: function () { return gettext('Mark the active story read or unread'); }
        },
        {
            id: 'mark_above_read',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Mark stories above read'); },
            description: function () { return gettext('Mark every story above the current one as read'); }
        },
        {
            id: 'mark_below_read',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Mark stories below read'); },
            description: function () { return gettext('Mark every story below the current one as read'); }
        },
        {
            id: 'toggle_save',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Save / unsave story'); },
            description: function () { return gettext('Star or unstar the current story'); }
        },
        {
            id: 'open_story_new_tab',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Open in background tab'); },
            description: function () { return gettext('Open the original article link in a new tab'); }
        },
        {
            id: 'open_story_new_window',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Open in new window'); },
            description: function () { return gettext('Open the original article in a foreground tab or window'); }
        },
        {
            id: 'open_story_view',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Open in Story view'); },
            description: function () { return gettext('Toggle the live Story web view for the active story'); }
        },
        {
            id: 'open_text_view_temp',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Open in Text view'); },
            description: function () { return gettext('Fetch and toggle extracted full-text view for the story'); }
        },
        {
            id: 'toggle_collapse_story',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Collapse / toggle story'); },
            description: function () { return gettext('Toggle selection or collapse the current story'); }
        },
        {
            id: 'expand_story',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Expand story'); },
            description: function () { return gettext('Expand a truncated story in place'); }
        },
        {
            id: 'share_story',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Share story'); },
            description: function () { return gettext('Open the share box for your blurblog'); }
        },
        {
            id: 'email_story',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Email story'); },
            description: function () { return gettext('Send the active story by email'); }
        },
        {
            id: 'copy_story_url',
            category: 'stories',
            group: 'story_actions',
            is_new: true,
            label: function () { return gettext('Copy story link'); },
            description: function () { return gettext('Copy the active story URL to your clipboard'); }
        },
        {
            id: 'copy_story_text',
            category: 'stories',
            group: 'story_actions',
            is_new: true,
            label: function () { return gettext('Copy story text'); },
            description: function () { return gettext('Copy title, link, and plain text to your clipboard'); }
        },
        {
            id: 'print_story',
            category: 'stories',
            group: 'story_actions',
            is_new: true,
            label: function () { return gettext('Print story'); },
            description: function () { return gettext('Open a clean printable version of the story'); }
        },
        {
            id: 'scroll_to_comments',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Scroll to comments'); },
            description: function () { return gettext('Jump directly to comments on the active story'); }
        },
        {
            id: 'open_story_trainer',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Open story trainer'); },
            description: function () { return gettext('Train intelligence classifiers for this story'); }
        },
        {
            id: 'ask_ai',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Ask AI about story'); },
            description: function () { return gettext('Open the Ask AI prompt menu for the active story'); }
        },
        {
            id: 'listen_story',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Listen to story'); },
            description: function () { return gettext('Read the current story aloud or toggle playback'); }
        },
        {
            id: 'relevance_more',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('More like this'); },
            description: function () { return gettext('Teach Sort by relevance to rank similar stories higher'); }
        },
        {
            id: 'relevance_less',
            category: 'stories',
            group: 'story_actions',
            label: function () { return gettext('Less like this'); },
            description: function () { return gettext('Teach Sort by relevance to rank similar stories lower'); }
        },
        {
            id: 'submit_comment',
            category: 'stories',
            group: 'story_actions',
            scope: 'editor',
            label: function () { return gettext('Save comments / send email'); },
            description: function () { return gettext('Submit when focused inside a comment, share, or email box'); }
        },

        // Feeds & Folders — Navigating subscriptions
        {
            id: 'next_feed',
            category: 'feeds',
            group: 'subscriptions',
            label: function () { return gettext('Next site'); },
            description: function () { return gettext('Open the next site in the sidebar'); }
        },
        {
            id: 'previous_feed',
            category: 'feeds',
            group: 'subscriptions',
            label: function () { return gettext('Previous site'); },
            description: function () { return gettext('Open the previous site in the sidebar'); }
        },
        {
            id: 'next_folder',
            category: 'feeds',
            group: 'subscriptions',
            is_new: true,
            label: function () { return gettext('Next folder'); },
            description: function () { return gettext('Open the next folder river in the sidebar'); }
        },
        {
            id: 'previous_folder',
            category: 'feeds',
            group: 'subscriptions',
            is_new: true,
            label: function () { return gettext('Previous folder'); },
            description: function () { return gettext('Open the previous folder river in the sidebar'); }
        },

        // Feeds & Folders — Filtering, sorting & management
        {
            id: 'mark_all_read',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Mark all as read'); },
            description: function () { return gettext('Mark every story in the current site or folder read'); }
        },
        {
            id: 'mark_read_by_date',
            category: 'feeds',
            group: 'feed_management',
            is_new: true,
            label: function () { return gettext('Mark read by date'); },
            description: function () { return gettext('Open the Mark Stories Read by Date dialog'); }
        },
        {
            id: 'reload_feed',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Reload feed / folder'); },
            description: function () { return gettext('Refresh stories for the active site or folder'); }
        },
        {
            id: 'force_instafetch',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Force fetch site'); },
            description: function () { return gettext('Immediately re-fetch the active site from its server'); }
        },
        {
            id: 'open_feed_trainer',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Open site / feed trainer'); },
            description: function () { return gettext('Train intelligence classifiers for the active site'); }
        },
        {
            id: 'search_feed',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Search feed'); },
            description: function () { return gettext('Focus the search input for the active site or folder'); }
        },
        {
            id: 'toggle_read_filter',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Toggle unread / all'); },
            description: function () { return gettext('Switch between showing only unread stories or all stories'); }
        },
        {
            id: 'toggle_sort_order',
            category: 'feeds',
            group: 'feed_management',
            is_new: true,
            label: function () { return gettext('Toggle newest / oldest'); },
            description: function () { return gettext('Flip story sort order between newest first and oldest first'); }
        },
        {
            id: 'intelligence_up',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Increase focus level'); },
            description: function () { return gettext('Move intelligence slider right (All \u2192 Unread \u2192 Focus \u2192 Saved)'); }
        },
        {
            id: 'intelligence_down',
            category: 'feeds',
            group: 'feed_management',
            label: function () { return gettext('Decrease focus level'); },
            description: function () { return gettext('Move intelligence slider left (Saved \u2192 Focus \u2192 Unread \u2192 All)'); }
        },
        {
            id: 'open_feed_settings',
            category: 'feeds',
            group: 'feed_management',
            is_new: true,
            label: function () { return gettext('Site settings'); },
            description: function () { return gettext('Open site settings for the active feed'); }
        },
        {
            id: 'open_feed_statistics',
            category: 'feeds',
            group: 'feed_management',
            is_new: true,
            label: function () { return gettext('Site statistics'); },
            description: function () { return gettext('View publishing cadence and stats for the active feed'); }
        },
        {
            id: 'open_feed_notifications',
            category: 'feeds',
            group: 'feed_management',
            is_new: true,
            label: function () { return gettext('Site notifications'); },
            description: function () { return gettext('Configure email, push, or web alerts for the active feed'); }
        },

        // Views & Layout — Story views
        {
            id: 'prev_view',
            category: 'views',
            group: 'story_views',
            label: function () { return gettext('Previous view'); },
            description: function () { return gettext('Step left across Original, Feed, Text, and Story views'); }
        },
        {
            id: 'next_view',
            category: 'views',
            group: 'story_views',
            label: function () { return gettext('Next view'); },
            description: function () { return gettext('Step right across Original, Feed, Text, and Story views'); }
        },
        {
            id: 'view_original',
            category: 'views',
            group: 'story_views',
            is_new: true,
            label: function () { return gettext('Original view'); },
            description: function () { return gettext('Switch directly to Original site view'); }
        },
        {
            id: 'view_feed',
            category: 'views',
            group: 'story_views',
            is_new: true,
            label: function () { return gettext('Feed view'); },
            description: function () { return gettext('Switch directly to Feed view'); }
        },
        {
            id: 'view_text',
            category: 'views',
            group: 'story_views',
            is_new: true,
            label: function () { return gettext('Text view'); },
            description: function () { return gettext('Switch directly to extracted Text view'); }
        },
        {
            id: 'view_story',
            category: 'views',
            group: 'story_views',
            is_new: true,
            label: function () { return gettext('Story view'); },
            description: function () { return gettext('Switch directly to Story view'); }
        },

        // Views & Layout — Panes, layouts & theme
        {
            id: 'toggle_sidebar',
            category: 'views',
            group: 'appearance',
            label: function () { return gettext('Hide / show sites sidebar'); },
            description: function () { return gettext('Toggle the left sites and folders pane'); }
        },
        {
            id: 'toggle_fullscreen',
            category: 'views',
            group: 'appearance',
            label: function () { return gettext('Full screen'); },
            description: function () { return gettext('Hide both sidebar and story list for distraction-free reading'); }
        },
        {
            id: 'cycle_layout',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('Cycle story layout'); },
            description: function () { return gettext('Cycle through Split, Full, List, Grid, and Magazine layouts'); }
        },
        {
            id: 'layout_full',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('Full layout'); },
            description: function () { return gettext('Switch to Full story layout'); }
        },
        {
            id: 'layout_split',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('Split layout'); },
            description: function () { return gettext('Switch to Split pane layout'); }
        },
        {
            id: 'layout_list',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('List layout'); },
            description: function () { return gettext('Switch to compact List layout'); }
        },
        {
            id: 'layout_grid',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('Grid layout'); },
            description: function () { return gettext('Switch to card Grid layout'); }
        },
        {
            id: 'layout_magazine',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('Magazine layout'); },
            description: function () { return gettext('Switch to Magazine layout'); }
        },
        {
            id: 'cycle_theme',
            category: 'views',
            group: 'appearance',
            is_new: true,
            label: function () { return gettext('Cycle color theme'); },
            description: function () { return gettext('Switch through Light, Sepia, Gray, and Dark themes'); }
        },

        // Go To & Tools — Jump to section
        {
            id: 'open_dashboard',
            category: 'goto',
            group: 'jump_to',
            label: function () { return gettext('Dashboard'); },
            description: function () { return gettext('Return to the NewsBlur dashboard'); }
        },
        {
            id: 'open_everything',
            category: 'goto',
            group: 'jump_to',
            label: function () { return gettext('Open Everything'); },
            description: function () { return gettext('Open All Site Stories across all subscriptions'); }
        },
        {
            id: 'open_daily_briefing',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Daily Briefing'); },
            description: function () { return gettext('Open your AI Daily Briefing'); }
        },
        {
            id: 'open_saved_stories',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Saved Stories'); },
            description: function () { return gettext('Open your Saved / Starred stories'); }
        },
        {
            id: 'open_read_stories',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Read Stories'); },
            description: function () { return gettext('Open your recently Read stories'); }
        },
        {
            id: 'open_shared_stories',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Shared Stories'); },
            description: function () { return gettext('Open stories shared by people you follow'); }
        },
        {
            id: 'open_global_shared',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Global Shared Stories'); },
            description: function () { return gettext('Open stories shared across NewsBlur'); }
        },
        {
            id: 'open_infrequent_stories',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Infrequent Site Stories'); },
            description: function () { return gettext('Open stories from low-volume sites'); }
        },
        {
            id: 'open_trending',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Widely Read / Trending'); },
            description: function () { return gettext('Open Widely Read stories across NewsBlur'); }
        },
        {
            id: 'open_archive',
            category: 'goto',
            group: 'jump_to',
            is_new: true,
            label: function () { return gettext('Story Archive'); },
            description: function () { return gettext('Open the searchable Story Archive'); }
        },

        // Go To & Tools — Search & dialogs
        {
            id: 'quick_search_site',
            category: 'goto',
            group: 'tools',
            label: function () { return gettext('Quick search for a site'); },
            description: function () { return gettext('Open the quick site and folder switcher'); }
        },
        {
            id: 'add_site',
            category: 'goto',
            group: 'tools',
            label: function () { return gettext('Add site / folder'); },
            description: function () { return gettext('Open the Add Site dialog'); }
        },
        {
            id: 'open_preferences',
            category: 'goto',
            group: 'tools',
            is_new: true,
            label: function () { return gettext('Preferences'); },
            description: function () { return gettext('Open the NewsBlur Preferences dialog'); }
        },
        {
            id: 'open_organizer',
            category: 'goto',
            group: 'tools',
            is_new: true,
            label: function () { return gettext('Organize sites'); },
            description: function () { return gettext('Open the Organize Sites & Folders dialog'); }
        },
        {
            id: 'open_keyboard_shortcuts',
            category: 'goto',
            group: 'tools',
            label: function () { return gettext('Keyboard shortcuts'); },
            description: function () { return gettext('Open or close the Keyboard Shortcuts customizer'); }
        }
    ];

    var ACTIONS_BY_ID = {};
    _.each(ACTIONS, function (action) {
        ACTIONS_BY_ID[action.id] = action;
    });

    var PRESET_ORDER = ['newsblur', 'google_reader', 'feedly', 'inoreader', 'vim'];

    var PRESETS = {
        newsblur: {
            id: 'newsblur',
            name: function () { return gettext('NewsBlur'); },
            badge: function () { return gettext('Default'); },
            tagline: function () {
                return gettext('Classic NewsBlur keys plus defaults for views (1\u20134), folders ([ / ]), text view (w), theme (d), and preferences (,).');
            },
            highlights: ['j / k', '1\u20134', 'w', '[ / ]', 'g'],
            bindings: {
                next_story: ['j', 'down'],
                previous_story: ['k', 'up'],
                next_unread_story: ['n'],
                previous_visited_story: ['p', 'b'],
                oldest_unread_story: ['shift+m'],
                page_down: ['space'],
                page_up: ['shift+space'],
                scroll_story_down: [],
                scroll_story_up: [],
                first_story: [],
                last_story: [],

                toggle_read: ['u', 'm'],
                mark_above_read: ['shift+y'],
                mark_below_read: ['shift+b'],
                toggle_save: ['s'],
                open_story_new_tab: ['o', 'v'],
                open_story_new_window: ['shift+v'],
                open_story_view: ['enter'],
                open_text_view_temp: ['shift+enter', 'w'],
                toggle_collapse_story: ['x'],
                expand_story: ['shift+x'],
                share_story: ['shift+s'],
                email_story: ['e'],
                copy_story_url: ['shift+c'],
                copy_story_text: [],
                print_story: [],
                scroll_to_comments: ['c'],
                open_story_trainer: ['t'],
                ask_ai: ['i'],
                listen_story: ['y'],
                relevance_more: ['}'],
                relevance_less: ['{'],
                submit_comment: ['ctrl+enter', 'meta+enter'],

                next_feed: ['shift+down', 'shift+j', 'shift+n'],
                previous_feed: ['shift+up', 'shift+k', 'shift+p'],
                next_folder: [']'],
                previous_folder: ['['],

                mark_all_read: ['shift+a'],
                mark_read_by_date: [],
                reload_feed: ['r'],
                force_instafetch: ['shift+r'],
                open_feed_trainer: ['shift+t'],
                search_feed: ['/'],
                toggle_read_filter: ['shift+l'],
                toggle_sort_order: ['shift+o'],
                intelligence_up: ['+'],
                intelligence_down: ['-'],
                open_feed_settings: [],
                open_feed_statistics: [],
                open_feed_notifications: [],

                prev_view: ['left', 'h'],
                next_view: ['right', 'l'],
                view_original: ['1'],
                view_feed: ['2'],
                view_text: ['3'],
                view_story: ['4'],

                toggle_sidebar: ['shift+u'],
                toggle_fullscreen: ['shift+f', 'f'],
                cycle_layout: ['shift+w'],
                layout_full: [],
                layout_split: [],
                layout_list: [],
                layout_grid: [],
                layout_magazine: [],
                cycle_theme: ['d'],

                open_dashboard: ['esc', 'shift+d'],
                open_everything: ['shift+e'],
                open_daily_briefing: ['shift+g'],
                open_saved_stories: [],
                open_read_stories: [],
                open_shared_stories: [],
                open_global_shared: [],
                open_infrequent_stories: [],
                open_trending: [],
                open_archive: [],

                quick_search_site: ['g'],
                add_site: ['a'],
                open_preferences: [','],
                open_organizer: [],
                open_keyboard_shortcuts: ['?']
            }
        },

        google_reader: {
            id: 'google_reader',
            name: function () { return gettext('Google Reader'); },
            tagline: function () {
                return gettext('Iconic Google Reader bindings: g chords (g a, g s, g h, g u), u sidebar, f full screen, v original tab, 1/2 layouts.');
            },
            highlights: ['g a', 'g s', 'g h', 'u', '1 / 2'],
            bindings: {
                next_story: ['j', 'down'],
                previous_story: ['k', 'up'],
                next_unread_story: ['n'],
                previous_visited_story: ['p'],
                oldest_unread_story: ['shift+m'],
                page_down: ['space'],
                page_up: ['shift+space'],
                scroll_story_down: [],
                scroll_story_up: [],
                first_story: [],
                last_story: [],

                toggle_read: ['m'],
                mark_above_read: ['shift+y'],
                mark_below_read: ['shift+b'],
                toggle_save: ['s'],
                open_story_new_tab: ['v'],
                open_story_new_window: ['shift+v'],
                open_story_view: ['o', 'enter'],
                open_text_view_temp: ['w', 'shift+enter'],
                toggle_collapse_story: ['x'],
                expand_story: ['shift+x'],
                share_story: ['shift+s'],
                email_story: ['e'],
                copy_story_url: ['shift+c'],
                copy_story_text: [],
                print_story: [],
                scroll_to_comments: ['c'],
                open_story_trainer: ['t'],
                ask_ai: ['i'],
                listen_story: ['y'],
                relevance_more: ['}'],
                relevance_less: ['{'],
                submit_comment: ['ctrl+enter', 'meta+enter'],

                next_feed: ['shift+n', 'shift+j', 'shift+down'],
                previous_feed: ['shift+p', 'shift+k', 'shift+up'],
                next_folder: [']'],
                previous_folder: ['['],

                mark_all_read: ['shift+a'],
                mark_read_by_date: [],
                reload_feed: ['r'],
                force_instafetch: ['shift+r'],
                open_feed_trainer: ['shift+t'],
                search_feed: ['/'],
                toggle_read_filter: ['shift+l'],
                toggle_sort_order: ['shift+o'],
                intelligence_up: ['+'],
                intelligence_down: ['-'],
                open_feed_settings: [],
                open_feed_statistics: [],
                open_feed_notifications: [],

                prev_view: ['left', 'h'],
                next_view: ['right', 'l'],
                view_original: [],
                view_feed: [],
                view_text: [],
                view_story: [],

                toggle_sidebar: ['u'],
                toggle_fullscreen: ['f', 'shift+f'],
                cycle_layout: ['shift+w'],
                layout_full: ['1'],
                layout_list: ['2'],
                layout_split: ['3'],
                layout_grid: ['4'],
                layout_magazine: ['5'],
                cycle_theme: ['d'],

                open_dashboard: ['g h', 'esc', 'shift+d'],
                open_everything: ['g a', 'shift+e'],
                open_daily_briefing: ['g b'],
                open_saved_stories: ['g s'],
                open_read_stories: ['g r'],
                open_shared_stories: ['g f'],
                open_global_shared: ['g g'],
                open_infrequent_stories: ['g i'],
                open_trending: ['g p'],
                open_archive: ['g d'],

                quick_search_site: ['g u'],
                add_site: ['a'],
                open_preferences: [','],
                open_organizer: [],
                open_keyboard_shortcuts: ['?']
            }
        },

        feedly: {
            id: 'feedly',
            name: function () { return gettext('Feedly'); },
            tagline: function () {
                return gettext('Feedly-style shortcuts: g g jump to site, g l Read Later, g a All, w full text, v visit website, 1\u20135 layouts.');
            },
            highlights: ['g g', 'g l', 'w', 'v', '1\u20135'],
            bindings: {
                next_story: ['j', 'down'],
                previous_story: ['k', 'up'],
                next_unread_story: ['n'],
                previous_visited_story: ['p'],
                oldest_unread_story: ['shift+m'],
                page_down: ['space'],
                page_up: ['shift+space'],
                scroll_story_down: [],
                scroll_story_up: [],
                first_story: [],
                last_story: [],

                toggle_read: ['m'],
                mark_above_read: ['shift+y'],
                mark_below_read: ['shift+b'],
                toggle_save: ['s'],
                open_story_new_tab: ['v'],
                open_story_new_window: ['shift+v'],
                open_story_view: ['o', 'enter'],
                open_text_view_temp: ['w', 'shift+enter'],
                toggle_collapse_story: ['x'],
                expand_story: ['shift+x'],
                share_story: ['shift+s'],
                email_story: ['e'],
                copy_story_url: ['shift+c'],
                copy_story_text: [],
                print_story: [],
                scroll_to_comments: ['c'],
                open_story_trainer: ['t'],
                ask_ai: ['i'],
                listen_story: ['y'],
                relevance_more: ['}'],
                relevance_less: ['{'],
                submit_comment: ['ctrl+enter', 'meta+enter'],

                next_feed: ['shift+j', 'shift+n', 'shift+down'],
                previous_feed: ['shift+k', 'shift+p', 'shift+up'],
                next_folder: [']'],
                previous_folder: ['['],

                mark_all_read: ['shift+a'],
                mark_read_by_date: [],
                reload_feed: ['r'],
                force_instafetch: ['shift+r'],
                open_feed_trainer: ['shift+t'],
                search_feed: ['/'],
                toggle_read_filter: ['shift+l'],
                toggle_sort_order: ['shift+o'],
                intelligence_up: ['+'],
                intelligence_down: ['-'],
                open_feed_settings: [],
                open_feed_statistics: [],
                open_feed_notifications: [],

                prev_view: ['left', 'h'],
                next_view: ['right', 'l'],
                view_original: [],
                view_feed: [],
                view_text: [],
                view_story: [],

                toggle_sidebar: ['u'],
                toggle_fullscreen: ['f', 'shift+f'],
                cycle_layout: ['shift+w'],
                layout_list: ['1'],
                layout_magazine: ['2'],
                layout_grid: ['3'],
                layout_full: ['4'],
                layout_split: ['5'],
                cycle_theme: ['d'],

                open_dashboard: ['g h', 'esc', 'shift+d'],
                open_everything: ['g a', 'shift+e'],
                open_daily_briefing: ['g b'],
                open_saved_stories: ['g l', 'g s'],
                open_read_stories: ['g r'],
                open_shared_stories: ['g f'],
                open_global_shared: ['g o'],
                open_infrequent_stories: ['g i'],
                open_trending: ['g e'],
                open_archive: ['g d'],

                quick_search_site: ['g g'],
                add_site: ['a'],
                open_preferences: [','],
                open_organizer: [],
                open_keyboard_shortcuts: ['?']
            }
        },

        inoreader: {
            id: 'inoreader',
            name: function () { return gettext('Inoreader'); },
            tagline: function () {
                return gettext('Inoreader power layout: w full content, b background tab, f/s star, q sidebar, d theme, z unread/all, 1\u20135 layouts.');
            },
            highlights: ['w', 'b', 'q', 'd', 'z'],
            bindings: {
                next_story: ['j', 'down'],
                previous_story: ['k', 'up'],
                next_unread_story: ['n'],
                previous_visited_story: ['p'],
                oldest_unread_story: ['shift+m'],
                page_down: ['space'],
                page_up: ['shift+space'],
                scroll_story_down: [],
                scroll_story_up: [],
                first_story: [],
                last_story: [],

                toggle_read: ['m'],
                mark_above_read: ['shift+y'],
                mark_below_read: ['shift+b'],
                toggle_save: ['f', 's'],
                open_story_new_tab: ['b', 'v'],
                open_story_new_window: ['shift+v'],
                open_story_view: ['o', 'enter'],
                open_text_view_temp: ['w', 'shift+enter'],
                toggle_collapse_story: ['x'],
                expand_story: ['shift+x'],
                share_story: ['shift+s'],
                email_story: ['e'],
                copy_story_url: ['shift+c'],
                copy_story_text: [],
                print_story: [],
                scroll_to_comments: ['c'],
                open_story_trainer: ['t'],
                ask_ai: ['i'],
                listen_story: ['y'],
                relevance_more: ['}'],
                relevance_less: ['{'],
                submit_comment: ['ctrl+enter', 'meta+enter'],

                next_feed: ['shift+n', 'shift+j', 'shift+down'],
                previous_feed: ['shift+p', 'shift+k', 'shift+up'],
                next_folder: [']'],
                previous_folder: ['['],

                mark_all_read: ['shift+a'],
                mark_read_by_date: [],
                reload_feed: ['r'],
                force_instafetch: ['shift+r'],
                open_feed_trainer: ['shift+t'],
                search_feed: ['/'],
                toggle_read_filter: ['z', 'shift+l'],
                toggle_sort_order: ['shift+o'],
                intelligence_up: ['+'],
                intelligence_down: ['-'],
                open_feed_settings: [],
                open_feed_statistics: [],
                open_feed_notifications: [],

                prev_view: ['left', 'h'],
                next_view: ['right', 'l'],
                view_original: [],
                view_feed: [],
                view_text: [],
                view_story: [],

                toggle_sidebar: ['q', 'u'],
                toggle_fullscreen: ['shift+f'],
                cycle_layout: ['shift+w'],
                layout_list: ['1'],
                layout_full: ['2'],
                layout_split: ['3'],
                layout_grid: ['4'],
                layout_magazine: ['5'],
                cycle_theme: ['d'],

                open_dashboard: ['g h', 'esc', 'shift+d'],
                open_everything: ['g a', 'shift+e'],
                open_daily_briefing: ['g b'],
                open_saved_stories: ['g s'],
                open_read_stories: ['g r'],
                open_shared_stories: ['g f'],
                open_global_shared: ['g g'],
                open_infrequent_stories: ['g i'],
                open_trending: ['g p'],
                open_archive: ['g d'],

                quick_search_site: ['g u'],
                add_site: ['a'],
                open_preferences: [','],
                open_organizer: [],
                open_keyboard_shortcuts: ['?']
            }
        },

        vim: {
            id: 'vim',
            name: function () { return gettext('Vim'); },
            tagline: function () {
                return gettext('Vim-inspired motions: hjkl, Ctrl+d/u scroll, gg/G top & bottom, dd mark read, yy yank link, gf jump to site.');
            },
            highlights: ['gg / G', 'Ctrl+d/u', 'dd', 'yy', 'gf'],
            bindings: {
                next_story: ['j', 'down'],
                previous_story: ['k', 'up'],
                next_unread_story: ['n'],
                previous_visited_story: ['ctrl+o', 'p'],
                oldest_unread_story: ['shift+m'],
                page_down: ['space'],
                page_up: ['shift+space'],
                scroll_story_down: ['ctrl+d'],
                scroll_story_up: ['ctrl+u'],
                first_story: ['g g'],
                last_story: ['shift+g'],

                toggle_read: ['d d', 'm', 'u'],
                mark_above_read: ['d a'],
                mark_below_read: ['d b'],
                toggle_save: ['s'],
                open_story_new_tab: ['v'],
                open_story_new_window: ['shift+v'],
                open_story_view: ['o', 'enter'],
                open_text_view_temp: ['w', 'shift+enter'],
                toggle_collapse_story: ['x'],
                expand_story: ['shift+x'],
                share_story: ['shift+s'],
                email_story: ['e'],
                copy_story_url: ['y y'],
                copy_story_text: ['y t'],
                print_story: [],
                scroll_to_comments: ['c'],
                open_story_trainer: ['t'],
                ask_ai: ['i'],
                listen_story: ['q'],
                relevance_more: ['}'],
                relevance_less: ['{'],
                submit_comment: ['ctrl+enter', 'meta+enter'],

                next_feed: ['shift+j', 'shift+n', 'shift+down'],
                previous_feed: ['shift+k', 'shift+p', 'shift+up'],
                next_folder: [']'],
                previous_folder: ['['],

                mark_all_read: ['shift+a'],
                mark_read_by_date: [],
                reload_feed: ['r'],
                force_instafetch: ['shift+r'],
                open_feed_trainer: ['shift+t'],
                search_feed: ['/'],
                toggle_read_filter: ['shift+l'],
                toggle_sort_order: ['shift+o'],
                intelligence_up: ['+'],
                intelligence_down: ['-'],
                open_feed_settings: [],
                open_feed_statistics: [],
                open_feed_notifications: [],

                prev_view: ['h', 'left'],
                next_view: ['l', 'right'],
                view_original: ['1'],
                view_feed: ['2'],
                view_text: ['3'],
                view_story: ['4'],

                toggle_sidebar: ['shift+u'],
                toggle_fullscreen: ['z', 'shift+f'],
                cycle_layout: ['shift+w'],
                layout_full: [],
                layout_split: [],
                layout_list: [],
                layout_grid: [],
                layout_magazine: [],
                cycle_theme: ['shift+c'],

                open_dashboard: ['g h', 'esc', 'shift+d'],
                open_everything: ['g a', 'shift+e'],
                open_daily_briefing: ['g b'],
                open_saved_stories: ['g s'],
                open_read_stories: ['g r'],
                open_shared_stories: ['g o'],
                open_global_shared: ['g l'],
                open_infrequent_stories: ['g i'],
                open_trending: ['g p'],
                open_archive: ['g d'],

                quick_search_site: ['g f'],
                add_site: ['a'],
                open_preferences: [','],
                open_organizer: [],
                open_keyboard_shortcuts: ['?']
            }
        }
    };

    var EDITABLE_INPUT_RE = /^(text|password|url|search|email|tel|number|date|datetime-local|month|week|time)$/i;

    function is_editable_target(target) {
        if (!target || !target.nodeName) return false;
        var tag = target.nodeName;
        if (/^(textarea|select)$/i.test(tag)) return true;
        if (/^input$/i.test(tag)) {
            return EDITABLE_INPUT_RE.test(target.type || 'text');
        }
        return !!target.isContentEditable;
    }

    function split_stroke_tokens(raw_stroke) {
        if (typeof raw_stroke !== 'string') return null;
        var stroke = raw_stroke.replace(/^\s+|\s+$/g, '');
        if (!stroke) return null;
        if (stroke === '+') return ['+'];

        var tokens = [];
        var current = '';
        for (var i = 0; i < stroke.length; i++) {
            var ch = stroke.charAt(i);
            if (ch === '+') {
                if (current) {
                    tokens.push(current);
                    current = '';
                } else if (i === stroke.length - 1 || stroke.charAt(i + 1) === '+') {
                    tokens.push('+');
                } else {
                    return null;
                }
            } else {
                current += ch;
            }
        }
        if (current) tokens.push(current);
        return tokens.length ? tokens : null;
    }

    function normalize_stroke(raw_stroke) {
        var tokens = split_stroke_tokens(raw_stroke);
        if (!tokens) return null;

        var mods = {};
        var key = null;
        for (var i = 0; i < tokens.length; i++) {
            var is_last = i === tokens.length - 1;
            var lower = tokens[i].toLowerCase();
            var canonical_mod = MODIFIER_ALIASES[lower] || lower;
            if (!is_last) {
                if (MODIFIER_ORDER.indexOf(canonical_mod) === -1) return null;
                mods[canonical_mod] = true;
            } else {
                if (MODIFIER_ORDER.indexOf(canonical_mod) !== -1) return null;
                key = KEY_ALIASES[lower] || lower;
            }
        }

        if (!key) return null;
        if (key.length === 1) {
            var code = key.charCodeAt(0);
            if (code < 0x21 || code > 0x7E) return null;
            if (mods.shift && SHIFT_UNSHIFTED_MAP[key]) {
                key = SHIFT_UNSHIFTED_MAP[key];
                delete mods.shift;
            } else if (SHIFTED_SYMBOLS.indexOf(key) !== -1 && mods.shift) {
                delete mods.shift;
            }
        } else if (!VALID_NAMED_KEYS[key]) {
            return null;
        }

        var parts = [];
        for (var m = 0; m < MODIFIER_ORDER.length; m++) {
            if (mods[MODIFIER_ORDER[m]]) parts.push(MODIFIER_ORDER[m]);
        }
        parts.push(key);
        return parts.join('+');
    }

    function normalize_spec(raw_spec) {
        if (typeof raw_spec !== 'string') return null;
        var trimmed = raw_spec.replace(/^\s+|\s+$/g, '');
        if (!trimmed) return null;
        var raw_steps = trimmed.split(/\s+/);
        if (raw_steps.length > 2) return null;
        var out = [];
        for (var i = 0; i < raw_steps.length; i++) {
            var norm = normalize_stroke(raw_steps[i]);
            if (!norm) return null;
            out.push(norm);
        }
        return out.join(' ');
    }

    function event_to_key(e) {
        var raw_key = e.key;
        if (!raw_key || raw_key === 'Unidentified' || raw_key === 'Dead') return null;
        if (raw_key === 'Shift' || raw_key === 'Control' || raw_key === 'Alt' ||
            raw_key === 'Meta' || raw_key === 'CapsLock' || raw_key === 'OS') {
            return null;
        }

        var key = raw_key;
        // On macOS, Alt+letter produces accented symbols like ß or ∂; fall back to physical key code.
        if (e.altKey && e.code) {
            if (/^Key([A-Z])$/.test(e.code)) {
                key = e.code.slice(3).toLowerCase();
            } else if (/^Digit([0-9])$/.test(e.code)) {
                key = e.code.slice(5);
            } else if (CODE_FALLBACK_SYMBOLS[e.code]) {
                key = CODE_FALLBACK_SYMBOLS[e.code];
            }
        }

        var lower = key.toLowerCase();
        var canonical_key = KEY_ALIASES[lower] || lower;
        if (canonical_key.length === 1) {
            var codepoint = canonical_key.charCodeAt(0);
            if (codepoint < 0x21 || codepoint > 0x7E) return null;
        } else if (!VALID_NAMED_KEYS[canonical_key]) {
            return null;
        }

        var mods = [];
        if (e.ctrlKey) mods.push('ctrl');
        if (e.altKey) mods.push('alt');
        var shifted_mapped = e.shiftKey && SHIFT_UNSHIFTED_MAP[canonical_key];
        if (shifted_mapped) {
            canonical_key = shifted_mapped;
        } else {
            var is_shifted_symbol = canonical_key.length === 1 && SHIFTED_SYMBOLS.indexOf(canonical_key) !== -1;
            if (e.shiftKey && !is_shifted_symbol) mods.push('shift');
        }
        if (e.metaKey) mods.push('meta');

        mods.push(canonical_key);
        return mods.join('+');
    }

    function format_stroke_parts(stroke) {
        var tokens = split_stroke_tokens(stroke) || [stroke];
        return _.map(tokens, function (token, idx) {
            var is_last = idx === tokens.length - 1;
            var lower = token.toLowerCase();
            if (!is_last && KEY_DISPLAY_LABELS[lower]) {
                return KEY_DISPLAY_LABELS[lower];
            }
            if (KEY_DISPLAY_LABELS[lower]) {
                return KEY_DISPLAY_LABELS[lower];
            }
            if (/^f\d{1,2}$/.test(lower)) {
                return lower.toUpperCase();
            }
            if (token.length === 1 && /^[a-z]$/.test(token)) {
                // Show lowercase letters crisp and clear; uppercase only when combined with Shift?
                // Keep lowercase letters as lowercase (j, k, g) for NewsBlur familiarity,
                // or uppercase if there's a modifier? Actually 'Shift' + 'A' reads cleanest with uppercase A.
                return tokens.length > 1 ? token.toUpperCase() : token;
            }
            return token;
        });
    }

    function format_spec_steps(spec) {
        var norm = normalize_spec(spec);
        if (!norm) return [];
        var steps = norm.split(' ');
        return _.map(steps, function (step) {
            return format_stroke_parts(step);
        });
    }

    function format_spec_text(spec) {
        var steps = format_spec_steps(spec);
        return _.map(steps, function (parts) {
            return parts.join('+');
        }).join(' ');
    }

    function parse_stored_overrides(raw) {
        var parsed = raw;
        if (typeof raw === 'string') {
            if (!raw) return {};
            try {
                parsed = JSON.parse(raw);
            } catch (err) {
                return {};
            }
        }
        if (!parsed || typeof parsed !== 'object' || _.isArray(parsed)) return {};
        var clean = {};
        _.each(parsed, function (list, action_id) {
            if (!ACTIONS_BY_ID[action_id] || !_.isArray(list)) return;
            var seen = {};
            var items = [];
            _.each(list, function (spec) {
                var norm = normalize_spec(spec);
                if (norm && !seen[norm]) {
                    seen[norm] = true;
                    items.push(norm);
                }
            });
            clean[action_id] = items;
        });
        return clean;
    }

    function clone_overrides(overrides) {
        var copy = {};
        _.each(overrides, function (list, action_id) {
            copy[action_id] = list.slice(0);
        });
        return copy;
    }

    function arrays_equal(a, b) {
        if (!a && !b) return true;
        if (!a || !b || a.length !== b.length) return false;
        for (var i = 0; i < a.length; i++) {
            if (a[i] !== b[i]) return false;
        }
        return true;
    }

    function KeyboardShortcutsManager() {
        this.reader = null;
        this.handlers = {};
        this.attached = false;
        this.recording = false;
        this.pending_prefix = null;
        this.pending_timer = null;
        this.$chord_hud = null;
        this.$toast = null;
        this.toast_timer = null;
        this.listeners = [];
        this.lookup_single = {};
        this.lookup_chord = {};
        this.lookup_prefixes = {};
        this.bound_keydown = _.bind(this.handle_keydown, this);
    }

    KeyboardShortcutsManager.prototype = {

        IS_MAC: IS_MAC,
        CATEGORIES: CATEGORIES,
        GROUPS: GROUPS,
        ACTIONS: ACTIONS,
        ACTIONS_BY_ID: ACTIONS_BY_ID,
        PRESET_ORDER: PRESET_ORDER,
        PRESETS: PRESETS,
        MAX_BINDINGS_PER_ACTION: 6,

        normalize_spec: normalize_spec,
        normalize_stroke: normalize_stroke,
        event_to_key: event_to_key,
        format_spec_steps: format_spec_steps,
        format_spec_text: format_spec_text,

        is_browser_reserved: function (spec) {
            var norm = normalize_spec(spec);
            if (!norm) return false;
            var first = norm.split(' ')[0];
            return !!BROWSER_RESERVED[first];
        },

        has_non_shift_modifier: function (spec) {
            var norm = normalize_spec(spec);
            if (!norm || norm.indexOf(' ') !== -1) return false;
            return /(?:^|\+)(ctrl|alt|meta)\+/.test(norm);
        },

        // ==============
        // = State read =
        // ==============

        can_customize: function () {
            return !!(NEWSBLUR.Globals && NEWSBLUR.Globals.is_premium);
        },

        get_preset_id: function () {
            if (!this.can_customize()) return 'newsblur';
            var pref = NEWSBLUR.Preferences && NEWSBLUR.Preferences.keyboard_shortcut_preset;
            return (pref && PRESETS[pref]) ? pref : 'newsblur';
        },

        get_preset: function (preset_id) {
            return PRESETS[preset_id || this.get_preset_id()] || PRESETS.newsblur;
        },

        get_preset_bindings: function (action_id, preset_id) {
            var preset = this.get_preset(preset_id);
            var list = preset.bindings[action_id];
            return list ? list.slice(0) : [];
        },

        get_overrides: function () {
            if (!this.can_customize()) return {};
            var raw = NEWSBLUR.Preferences ? NEWSBLUR.Preferences.keyboard_shortcuts : {};
            var parsed = parse_stored_overrides(raw);
            // Strip any redundant override that equals the active preset so diffs stay clean.
            var preset_id = this.get_preset_id();
            var pruned = {};
            var self = this;
            _.each(parsed, function (list, action_id) {
                var base = self.get_preset_bindings(action_id, preset_id);
                if (!arrays_equal(list, base)) {
                    pruned[action_id] = list;
                }
            });
            return pruned;
        },

        get_effective_bindings: function (action_id) {
            var overrides = this.get_overrides();
            if (_.has(overrides, action_id)) {
                return overrides[action_id].slice(0);
            }
            return this.get_preset_bindings(action_id);
        },

        get_all_effective_bindings: function () {
            var result = {};
            var overrides = this.get_overrides();
            var preset_id = this.get_preset_id();
            var self = this;
            _.each(ACTIONS, function (action) {
                if (_.has(overrides, action.id)) {
                    result[action.id] = overrides[action.id].slice(0);
                } else {
                    result[action.id] = self.get_preset_bindings(action.id, preset_id);
                }
            });
            return result;
        },

        is_action_modified: function (action_id) {
            var overrides = this.get_overrides();
            return _.has(overrides, action_id);
        },

        get_modified_action_ids: function () {
            return _.keys(this.get_overrides());
        },

        get_preset_diff: function (target_preset_id) {
            var current_map = this.get_all_effective_bindings();
            var changes = [];
            var self = this;
            _.each(ACTIONS, function (action) {
                var target_keys = self.get_preset_bindings(action.id, target_preset_id);
                var current_keys = current_map[action.id] || [];
                if (!arrays_equal(current_keys, target_keys)) {
                    changes.push({
                        action_id: action.id,
                        from: current_keys,
                        to: target_keys
                    });
                }
            });
            return changes;
        },

        // ======================
        // = Conflict detection =
        // ======================

        find_conflicts: function (action_id, candidate_spec, exclude_index, custom_map) {
            var norm = normalize_spec(candidate_spec);
            if (!norm) return [];
            var target_action = ACTIONS_BY_ID[action_id];
            if (!target_action) return [];
            var target_scope = target_action.scope || 'global';
            var cand_steps = norm.split(' ');
            var cand_prefix = cand_steps[0];
            var cand_is_chord = cand_steps.length === 2;

            var effective = custom_map || this.get_all_effective_bindings();
            var conflicts = [];

            _.each(ACTIONS, function (other) {
                var other_scope = other.scope || 'global';
                if (other_scope !== target_scope) return;
                var list = effective[other.id] || [];
                _.each(list, function (existing, idx) {
                    if (other.id === action_id && idx === exclude_index) return;
                    var existing_steps = existing.split(' ');
                    var existing_prefix = existing_steps[0];
                    var existing_is_chord = existing_steps.length === 2;

                    if (existing === norm) {
                        conflicts.push({
                            action_id: other.id,
                            spec: existing,
                            index: idx,
                            reason: other.id === action_id ? 'duplicate_same' : 'exact'
                        });
                    } else if (target_scope === 'global') {
                        if (!cand_is_chord && existing_is_chord && existing_prefix === cand_prefix) {
                            conflicts.push({
                                action_id: other.id,
                                spec: existing,
                                index: idx,
                                reason: 'prefix_blocks_chord'
                            });
                        } else if (cand_is_chord && !existing_is_chord && existing_prefix === cand_prefix) {
                            conflicts.push({
                                action_id: other.id,
                                spec: existing,
                                index: idx,
                                reason: 'single_blocks_chord'
                            });
                        }
                    }
                });
            });

            return conflicts;
        },

        // =====================
        // = Mutations & Save  =
        // =====================

        create_snapshot: function () {
            return {
                preset: this.get_preset_id(),
                overrides: clone_overrides(this.get_overrides())
            };
        },

        restore_snapshot: function (snapshot, callback) {
            if (!this.can_customize()) return;
            if (!snapshot || !PRESETS[snapshot.preset]) return;
            this._commit_state(snapshot.preset, clone_overrides(snapshot.overrides || {}), callback);
        },

        _commit_state: function (preset_id, overrides, callback) {
            var self = this;
            // Remove any override matching the preset itself.
            var cleaned = {};
            _.each(overrides, function (list, action_id) {
                if (!ACTIONS_BY_ID[action_id]) return;
                var base = self.get_preset_bindings(action_id, preset_id);
                if (!arrays_equal(list, base)) {
                    cleaned[action_id] = list.slice(0);
                }
            });

            if (NEWSBLUR.Preferences) {
                NEWSBLUR.Preferences.keyboard_shortcut_preset = preset_id;
                NEWSBLUR.Preferences.keyboard_shortcuts = clone_overrides(cleaned);
            }

            this.rebuild_lookup();
            this._emit_change();

            if (NEWSBLUR.assets && NEWSBLUR.assets.save_keyboard_shortcuts) {
                NEWSBLUR.assets.save_keyboard_shortcuts(preset_id, cleaned, function (data) {
                    if (callback) callback(null, data);
                }, function (err) {
                    if (callback) callback(err || 'save_failed');
                });
            } else if (callback) {
                callback(null, { code: 1 });
            }
        },

        set_action_binding: function (action_id, index, new_spec, options, callback) {
            if (!this.can_customize()) {
                return { ok: false, error: 'premium_required' };
            }
            options = options || {};
            var norm = normalize_spec(new_spec);
            if (!norm || !ACTIONS_BY_ID[action_id]) {
                return { ok: false, error: 'invalid_key' };
            }
            var action = ACTIONS_BY_ID[action_id];
            if (action.scope === 'editor' && !this.has_non_shift_modifier(norm)) {
                return { ok: false, error: 'editor_requires_modifier' };
            }

            var preset_id = this.get_preset_id();
            var overrides = this.get_overrides();
            var effective = this.get_all_effective_bindings();
            var conflicts = this.find_conflicts(action_id, norm, index, effective);

            // Ignore self-duplicate when replacing an existing slot with the same key.
            var real_conflicts = _.filter(conflicts, function (c) {
                return c.reason !== 'duplicate_same';
            });
            var self_dup = _.find(conflicts, function (c) {
                return c.reason === 'duplicate_same';
            });
            if (self_dup) {
                return { ok: false, error: 'duplicate_same', conflicts: [self_dup] };
            }

            if (real_conflicts.length && !options.reassign_conflicts) {
                return { ok: false, error: 'conflict', conflicts: real_conflicts };
            }

            if (real_conflicts.length && options.reassign_conflicts) {
                // Group conflicting specs by action and strip them cleanly.
                var by_action = {};
                _.each(real_conflicts, function (c) {
                    if (!by_action[c.action_id]) by_action[c.action_id] = {};
                    by_action[c.action_id][c.spec] = true;
                });
                _.each(by_action, function (spec_set, other_id) {
                    var current_other = effective[other_id] ? effective[other_id].slice(0) : [];
                    var filtered = _.filter(current_other, function (s) { return !spec_set[s]; });
                    overrides[other_id] = filtered;
                    effective[other_id] = filtered;
                });
            }

            var list = effective[action_id] ? effective[action_id].slice(0) : [];
            if (typeof index === 'number' && index >= 0 && index < list.length) {
                list[index] = norm;
            } else {
                if (list.length >= this.MAX_BINDINGS_PER_ACTION) {
                    return { ok: false, error: 'max_bindings' };
                }
                list.push(norm);
            }
            overrides[action_id] = list;
            this._commit_state(preset_id, overrides, callback);
            return { ok: true, spec: norm, reassigned: real_conflicts };
        },

        remove_action_binding: function (action_id, index, callback) {
            if (!this.can_customize()) return false;
            if (!ACTIONS_BY_ID[action_id]) return false;
            var preset_id = this.get_preset_id();
            var overrides = this.get_overrides();
            var list = this.get_effective_bindings(action_id);
            if (index < 0 || index >= list.length) return false;
            list.splice(index, 1);
            overrides[action_id] = list;
            this._commit_state(preset_id, overrides, callback);
            return true;
        },

        reset_action: function (action_id, callback) {
            if (!this.can_customize()) return false;
            var preset_id = this.get_preset_id();
            var overrides = this.get_overrides();
            if (!_.has(overrides, action_id)) return false;
            delete overrides[action_id];
            this._commit_state(preset_id, overrides, callback);
            return true;
        },

        set_preset: function (target_preset_id, options, callback) {
            if (!this.can_customize()) return { ok: false, error: 'premium_required' };
            options = options || {};
            if (!PRESETS[target_preset_id]) return { ok: false, error: 'invalid_preset' };

            var next_overrides = {};
            var skipped_overrides = [];

            if (options.keep_overrides) {
                var current_overrides = this.get_overrides();
                var self = this;
                // Build a scratch effective map starting from target_preset_id, then try applying each override.
                var scratch = {};
                _.each(ACTIONS, function (a) {
                    scratch[a.id] = self.get_preset_bindings(a.id, target_preset_id);
                });
                _.each(current_overrides, function (list, action_id) {
                    var accepted = [];
                    _.each(list, function (spec) {
                        var conflicts = self.find_conflicts(action_id, spec, -1, scratch);
                        var non_self = _.filter(conflicts, function (c) { return c.action_id !== action_id; });
                        if (non_self.length === 0) {
                            accepted.push(spec);
                        } else {
                            skipped_overrides.push({ action_id: action_id, spec: spec });
                        }
                    });
                    if (list.length === 0 || accepted.length > 0) {
                        next_overrides[action_id] = accepted;
                        scratch[action_id] = accepted;
                    }
                });
            }

            this._commit_state(target_preset_id, next_overrides, callback);
            return { ok: true, skipped_overrides: skipped_overrides };
        },

        reset_all: function (callback) {
            if (!this.can_customize()) return;
            this._commit_state(this.get_preset_id(), {}, callback);
        },

        // ===================
        // = Import / Export =
        // ===================

        export_payload: function () {
            return {
                version: 1,
                preset: this.get_preset_id(),
                overrides: this.get_overrides()
            };
        },

        export_json: function () {
            return JSON.stringify(this.export_payload(), null, 2);
        },

        validate_import_json: function (raw_text) {
            var parsed;
            try {
                parsed = JSON.parse(raw_text);
            } catch (err) {
                return { ok: false, error: gettext('Invalid JSON syntax.') };
            }
            if (!parsed || typeof parsed !== 'object' || _.isArray(parsed)) {
                return { ok: false, error: gettext('Expected a JSON object.') };
            }

            var preset_id = parsed.preset || this.get_preset_id();
            if (!PRESETS[preset_id]) {
                return {
                    ok: false,
                    error: interpolate(gettext('Unknown preset "%(preset)s".'), { preset: String(preset_id) }, true)
                };
            }

            // Support either { preset, overrides } or a full { preset, bindings } export.
            var source_map = parsed.overrides || parsed.bindings || {};
            if (typeof source_map !== 'object' || _.isArray(source_map)) {
                return { ok: false, error: gettext('"overrides" must be an object mapping action names to key arrays.') };
            }

            var clean_overrides = {};
            var unknown_actions = [];
            var invalid_keys = [];
            var self = this;

            _.each(source_map, function (list, action_id) {
                if (!ACTIONS_BY_ID[action_id]) {
                    unknown_actions.push(action_id);
                    return;
                }
                if (!_.isArray(list)) {
                    invalid_keys.push(action_id);
                    return;
                }
                var action = ACTIONS_BY_ID[action_id];
                var seen = {};
                var clean_list = [];
                _.each(list.slice(0, self.MAX_BINDINGS_PER_ACTION), function (raw_spec) {
                    var norm = normalize_spec(raw_spec);
                    if (!norm || (action.scope === 'editor' && !self.has_non_shift_modifier(norm))) {
                        invalid_keys.push(String(raw_spec));
                        return;
                    }
                    if (!seen[norm]) {
                        seen[norm] = true;
                        clean_list.push(norm);
                    }
                });
                var base = self.get_preset_bindings(action_id, preset_id);
                if (!arrays_equal(clean_list, base)) {
                    clean_overrides[action_id] = clean_list;
                }
            });

            if (invalid_keys.length) {
                return {
                    ok: false,
                    error: interpolate(gettext('Invalid shortcut entries: %(keys)s'), {
                        keys: invalid_keys.slice(0, 4).join(', ')
                    }, true)
                };
            }

            // Verify no internal conflicts in the resulting full keymap.
            var scratch = {};
            _.each(ACTIONS, function (a) {
                scratch[a.id] = _.has(clean_overrides, a.id)
                    ? clean_overrides[a.id].slice(0)
                    : self.get_preset_bindings(a.id, preset_id);
            });
            var internal_conflicts = [];
            _.each(ACTIONS, function (a) {
                _.each(scratch[a.id], function (spec, idx) {
                    var cs = self.find_conflicts(a.id, spec, idx, scratch);
                    _.each(cs, function (c) {
                        if (c.action_id !== a.id) {
                            internal_conflicts.push({ a: a.id, b: c.action_id, spec: spec });
                        }
                    });
                });
            });
            if (internal_conflicts.length) {
                var first = internal_conflicts[0];
                return {
                    ok: false,
                    error: interpolate(gettext('Conflicting binding "%(key)s" between %(first)s and %(second)s.'), {
                        key: format_spec_text(first.spec),
                        first: ACTIONS_BY_ID[first.a].label(),
                        second: ACTIONS_BY_ID[first.b].label()
                    }, true)
                };
            }

            return {
                ok: true,
                preset: preset_id,
                overrides: clean_overrides,
                override_count: _.keys(clean_overrides).length,
                unknown_actions: unknown_actions
            };
        },

        apply_import: function (validated, callback) {
            if (!this.can_customize()) return false;
            if (!validated || !validated.ok) return false;
            this._commit_state(validated.preset, validated.overrides, callback);
            return true;
        },

        on_change: function (fn) {
            this.listeners.push(fn);
        },

        off_change: function (fn) {
            this.listeners = _.without(this.listeners, fn);
        },

        _emit_change: function () {
            _.each(this.listeners, function (fn) {
                try { fn(); } catch (err) { /* keep remaining listeners running */ }
            });
        },

        // ====================
        // = Runtime Dispatch =
        // ====================

        rebuild_lookup: function () {
            var single = {};
            var chord = {};
            var prefixes = {};
            var effective = this.get_all_effective_bindings();

            _.each(ACTIONS, function (action) {
                if ((action.scope || 'global') !== 'global') return;
                var list = effective[action.id] || [];
                _.each(list, function (spec) {
                    var steps = spec.split(' ');
                    if (steps.length === 1) {
                        if (!single[steps[0]]) single[steps[0]] = action.id;
                    } else if (steps.length === 2) {
                        if (!chord[spec]) chord[spec] = action.id;
                        if (!prefixes[steps[0]]) prefixes[steps[0]] = [];
                        prefixes[steps[0]].push({
                            second_key: steps[1],
                            spec: spec,
                            action_id: action.id
                        });
                    }
                });
            });

            this.lookup_single = single;
            this.lookup_chord = chord;
            this.lookup_prefixes = prefixes;
        },

        attach: function (reader, handlers) {
            this.reader = reader;
            this.handlers = handlers || {};
            this.rebuild_lookup();

            if (!this.attached) {
                document.addEventListener('keydown', this.bound_keydown, false);
                this.attached = true;
            }
        },

        set_recording: function (is_recording) {
            this.recording = !!is_recording;
            if (this.recording) {
                this.clear_pending_chord();
            }
        },

        matches_editor_shortcut: function (e, action_id) {
            var key = event_to_key(e);
            if (!key) return false;
            var bindings = this.get_effective_bindings(action_id);
            return _.contains(bindings, key);
        },

        is_any_modal_open: function () {
            if ($.modal && $.modal.impl && $.modal.impl.d && _.keys($.modal.impl.d).length) {
                return true;
            }
            if ($('#simplemodal-container:visible').length) {
                return true;
            }
            if ($('dialog[open]').length) {
                return true;
            }
            return false;
        },

        is_keyboard_modal_open: function () {
            return !!($('.NB-modal-keyboard:visible').length);
        },

        handle_keydown: function (e) {
            if (this.recording) return;
            if (e.defaultPrevented) return;
            if (is_editable_target(e.target)) return;

            var key = event_to_key(e);
            if (!key) return;

            // Allow the bound keyboard-shortcuts shortcut (e.g. '?') to toggle-close the customizer modal.
            if (this.is_keyboard_modal_open()) {
                var toggle_keys = this.get_effective_bindings('open_keyboard_shortcuts');
                if (_.contains(toggle_keys, key) && key !== 'esc') {
                    e.preventDefault();
                    if ($.modal) $.modal.close();
                }
                return;
            }

            // Do not fire reader shortcuts behind other open modals (except esc handled by modal/reader).
            if (this.is_any_modal_open()) {
                this.clear_pending_chord();
                return;
            }

            // Do not intercept keys while the quick feed selector or mark-read confirm is open.
            if (NEWSBLUR.app && NEWSBLUR.app.feed_selector && NEWSBLUR.app.feed_selector.flags &&
                NEWSBLUR.app.feed_selector.flags.open) {
                this.clear_pending_chord();
                return;
            }
            if (this.reader && this.reader._mark_read_confirm_active) {
                this.clear_pending_chord();
                return;
            }

            // Step 2 of an active 2-key chord.
            if (this.pending_prefix) {
                var prefix = this.pending_prefix;
                this.clear_pending_chord();

                if (key === 'esc') {
                    e.preventDefault();
                    return;
                }

                var chord_spec = prefix + ' ' + key;
                var chord_action_id = this.lookup_chord[chord_spec];
                if (chord_action_id) {
                    e.preventDefault();
                    this.trigger_action(chord_action_id, e, chord_spec);
                }
                return;
            }

            // Step 1 of a 2-key chord.
            if (this.lookup_prefixes[key]) {
                e.preventDefault();
                this.start_pending_chord(key);
                return;
            }

            // Direct single-key shortcut.
            var action_id = this.lookup_single[key];
            if (action_id) {
                // Keep Escape safe when popovers/manage menu are open.
                if (key === 'esc' && action_id === 'open_dashboard') {
                    this.trigger_action(action_id, e, key);
                    return;
                }
                e.preventDefault();
                this.trigger_action(action_id, e, key);
            }
        },

        trigger_action: function (action_id, e, matched_spec) {
            var handler = this.handlers[action_id];
            if (typeof handler === 'function') {
                handler.call(this.reader, e, matched_spec);
            }
        },

        // =============
        // = Chord HUD =
        // =============

        start_pending_chord: function (prefix_key) {
            var self = this;
            this.clear_pending_chord();
            this.pending_prefix = prefix_key;
            this.show_chord_hud(prefix_key);
            this.pending_timer = setTimeout(function () {
                self.clear_pending_chord();
            }, 2200);
        },

        clear_pending_chord: function () {
            this.pending_prefix = null;
            if (this.pending_timer) {
                clearTimeout(this.pending_timer);
                this.pending_timer = null;
            }
            this.hide_chord_hud();
        },

        make_keycap_el: function (spec, extra_class) {
            var steps = format_spec_steps(spec);
            var cls = 'NB-ks-keycap' + (extra_class ? ' ' + extra_class : '');
            var children = [];
            _.each(steps, function (parts, step_idx) {
                if (step_idx > 0) {
                    children.push($.make('span', { className: 'NB-ks-keycap-then' }, gettext('then')));
                }
                var stroke_children = [];
                _.each(parts, function (part, part_idx) {
                    if (part_idx > 0) {
                        stroke_children.push($.make('span', { className: 'NB-ks-keycap-plus' }, '+'));
                    }
                    stroke_children.push($.make('kbd', { className: 'NB-ks-kbd' }, part));
                });
                children.push($.make('span', { className: 'NB-ks-keycap-stroke' }, stroke_children));
            });
            return $.make('span', { className: cls }, children);
        },

        show_chord_hud: function (prefix_key) {
            var self = this;
            var entries = this.lookup_prefixes[prefix_key];
            if (!entries || !entries.length) return;

            if (this.$chord_hud) {
                this.$chord_hud.remove();
                this.$chord_hud = null;
            }

            var items = _.map(entries, function (entry) {
                var action = ACTIONS_BY_ID[entry.action_id];
                var $item = $.make('button', {
                    type: 'button',
                    className: 'NB-ks-chord-item',
                    'data-action': entry.action_id
                }, [
                    self.make_keycap_el(entry.second_key, 'NB-ks-keycap-compact'),
                    $.make('span', { className: 'NB-ks-chord-label' }, action ? action.label() : entry.action_id)
                ]);
                $item.on('click', function (ev) {
                    ev.preventDefault();
                    self.clear_pending_chord();
                    self.trigger_action(entry.action_id, ev, entry.spec);
                });
                return $item;
            });

            this.$chord_hud = $.make('div', {
                className: 'NB-ks-chord-hud',
                role: 'status',
                'aria-live': 'polite'
            }, [
                $.make('div', { className: 'NB-ks-chord-header' }, [
                    $.make('div', { className: 'NB-ks-chord-prefix' }, [
                        this.make_keycap_el(prefix_key, 'NB-ks-keycap-accent'),
                        $.make('span', { className: 'NB-ks-chord-ellipsis' }, '\u2026')
                    ]),
                    $.make('span', { className: 'NB-ks-chord-hint' }, gettext('Esc to cancel'))
                ]),
                $.make('div', { className: 'NB-ks-chord-grid' }, items)
            ]);

            $('body').append(this.$chord_hud);
            requestAnimationFrame(function () {
                if (self.$chord_hud) self.$chord_hud.addClass('NB-visible');
            });
        },

        hide_chord_hud: function () {
            if (!this.$chord_hud) return;
            var $hud = this.$chord_hud;
            this.$chord_hud = null;
            $hud.removeClass('NB-visible');
            setTimeout(function () {
                $hud.remove();
            }, 180);
        },

        // ================
        // = Action Toast =
        // ================

        show_action_toast: function (message, options) {
            options = options || {};
            // keyboard_shortcuts.js routes action toasts into the unified 6F Top Band-Strip card (common/reader_toast.js).
            if (NEWSBLUR.ReaderToast) {
                var active_story = NEWSBLUR.reader && NEWSBLUR.reader.active_story;
                var accent = options.accent_color ||
                    NEWSBLUR.ReaderToast.feed_accent_color(active_story || (NEWSBLUR.reader && NEWSBLUR.reader.active_feed));
                NEWSBLUR.ReaderToast.show({
                    title: message,
                    subtitle: options.subtitle || null,
                    style: options.style || 'info',
                    accent_color: accent,
                    auto_dismiss_ms: options.auto_dismiss_ms || 1700
                });
                return;
            }
            var self = this;
            if (this.toast_timer) {
                clearTimeout(this.toast_timer);
                this.toast_timer = null;
            }
            if (!this.$toast || !this.$toast.length) {
                this.$toast = $.make('div', {
                    className: 'NB-ks-toast',
                    role: 'status',
                    'aria-live': 'polite'
                });
                $('body').append(this.$toast);
            }
            this.$toast.text(message);
            requestAnimationFrame(function () {
                if (self.$toast) self.$toast.addClass('NB-visible');
            });
            this.toast_timer = setTimeout(function () {
                if (self.$toast) {
                    self.$toast.removeClass('NB-visible');
                }
            }, 1700);
        }

    };

    NEWSBLUR.KeyboardShortcuts = new KeyboardShortcutsManager();

})(jQuery);
