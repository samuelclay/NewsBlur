// prototype.js: a clickable prototype of the Premium Team core screens (media/prototypes/team-core). It draws
// the reader's own markup, copied from the running reader into reference/, so css/reader/*.css styles it,
// and prototype.css adds what is new. Nothing here talks to a server or persists.
//
// State lives in the URL: the screen in the hash (#feeds, #stories, #markread, #folders, #folder,
// #coverage) and everything else in the query (?theme=dark&as=member&mark=badge&coverage=list&many=1
// &folder=courts&menu=site&move=folder&step=undo&view=person).

(function () {

    // ==========
    // = Data   =
    // ==========

    var TEAM = { name: 'Harbor Dispatch', seat_limit: 10 };

    // prototype.js: the same hue the team dialog gives each username (reader_team.js make_avatar).
    var avatar_hue = function (username) {
        return _.reduce(username.split(''), function (sum, letter) {
            return (sum * 31 + letter.charCodeAt(0)) % 360;
        }, 0);
    };

    var PEOPLE = _.map([
        { id: 'maya', name: 'maya', role: 'owner', joined: 'November 27, 2026', last_read: '12 min ago' },
        { id: 'devon', name: 'devon', role: 'manager', joined: 'November 27, 2026', last_read: '14 min ago' },
        { id: 'priya', name: 'priya', role: 'member', joined: 'November 27, 2026', last_read: '25 min ago' },
        { id: 'jordan', name: 'jordan', role: 'member', joined: 'November 27, 2026', last_read: '2 hours ago' },
        { id: 'noor', name: 'noor', role: 'member', joined: 'November 28, 2026', last_read: '1 hour ago' }
    ], function (person) { return _.extend(person, { hue: avatar_hue(person.id) }); });

    var person = function (id) { return _.find(PEOPLE, function (p) { return p.id == id; }); };

    var SITES = {
        council: { title: 'Bayport City Council', letter: 'C', color: '#356A9C', per_week: 18 },
        mayor: { title: 'Mayor\'s Office Newsroom', letter: 'M', color: '#6B4C93', per_week: 11 },
        ledger: { title: 'The Bayport Ledger: Politics', letter: 'L', color: '#A63A2F', per_week: 46 },
        budget: { title: 'Bayport Budget Watch', letter: 'B', color: '#2F7D55', per_week: 5 },
        superior: { title: 'Bayport County Superior Court', letter: 'S', color: '#4E5964', per_week: 34 },
        appeals: { title: 'State Court of Appeals Opinions', letter: 'A', color: '#7A5B2E', per_week: 22 },
        courthouse: { title: 'Courthouse Wire West', letter: 'W', color: '#2E6F7A', per_week: 58 },
        defender: { title: 'Public Defender Notes', letter: 'P', color: '#8A4A6B', per_week: 3 },
        port: { title: 'Port of Bayport News', letter: 'P', color: '#1F6E8C', per_week: 9 },
        freight: { title: 'Gulfline Freight Report', letter: 'G', color: '#4B6B2E', per_week: 27 },
        tidewater: { title: 'Tidewater Shipping Journal', letter: 'T', color: '#24557A', per_week: 40, muted_by: 'devon' },
        dock: { title: 'Dockworkers Local 52', letter: 'D', color: '#9C4A23', per_week: 2 },
        laborcouncil: { title: 'Bayport Labor Council', letter: 'L', color: '#6E3B3B', per_week: 4 },
        metro: { title: 'Bayport Metro Service Alerts', letter: 'M', color: '#C0392B', per_week: 64 },
        riders: { title: 'Transit Riders Union', letter: 'T', color: '#2D7A4B', per_week: 6 },
        rail: { title: 'Regional Rail Authority', letter: 'R', color: '#5B4C9A', per_week: 8 },
        usd: { title: 'Bayport Unified School District', letter: 'U', color: '#2F5D8A', per_week: 12 },
        chalk: { title: 'Chalkboard Bayport', letter: 'C', color: '#3E7C59', per_week: 15 },
        parents: { title: 'Parents for Bayport Schools', letter: 'P', color: '#A0612C', per_week: 4 },
        herald: { title: 'The Bayport Herald', letter: 'H', color: '#1D1D1F', per_week: 120 },
        kbpt: { title: 'KBPT News 7', letter: '7', color: '#1B4F9C', per_week: 85 },
        current: { title: 'The Coastal Current', letter: 'C', color: '#16807A', per_week: 30 },
        nieman: { title: 'Nieman Lab', letter: 'N', color: '#A51C30', per_week: 20 },
        poynter: { title: 'Poynter', letter: 'P', color: '#D4572A', per_week: 25 },
        longform: { title: 'The Local Newsroom Letter', letter: 'L', color: '#555B63', per_week: 3 },
        newsletter: { title: 'Bayport Morning Newsletter', letter: 'B', color: '#B5651D', per_week: 5, newsletter: true },
        tenants: { title: 'Bayport Tenants Union', letter: 'T', color: '#7B3F61', per_week: 6 },
        permits: { title: 'Building Permits Feed', letter: 'B', color: '#5D6B2F', per_week: 70 },
        baykeeper: { title: 'Bay Keepers', letter: 'K', color: '#1E7A6B', per_week: 4 },
        airquality: { title: 'Air Quality Alerts', letter: 'A', color: '#8C6D1F', per_week: 9 },
        chamber: { title: 'Bayport Chamber of Commerce', letter: 'C', color: '#3D4F7C', per_week: 5 },
        bizjournal: { title: 'Harbor Business Journal', letter: 'H', color: '#2B2F36', per_week: 32 },
        nws: { title: 'Bayport Weather Service', letter: 'W', color: '#2D6FA8', per_week: 21 },
        dockers: { title: 'Bayport Dockers Baseball', letter: 'D', color: '#A3322B', per_week: 12 },
        prep: { title: 'Prep Sports Weekly', letter: 'P', color: '#4A6B8A', per_week: 18 },
        tribune: { title: 'Bayport Tribune', letter: 'T', color: '#2A3F5F', per_week: 95 },
        harbordaily: { title: 'Harbor Daily News', letter: 'H', color: '#7A2E2E', per_week: 70 },
        kbay: { title: 'KBAY Radio News', letter: 'K', color: '#C25B12', per_week: 44 },
        eastside: { title: 'Eastside Gazette', letter: 'E', color: '#4D6B3A', per_week: 12 },
        neighbors: { title: 'Bayport Neighbors', letter: 'N', color: '#5E4B8B', per_week: 30 },
        coastline: { title: 'Coastline Public Media', letter: 'C', color: '#1F6F8B', per_week: 38 },
        capitolwire: { title: 'State Capitol Wire', letter: 'S', color: '#3B3B3B', per_week: 60 },
        bayweekly: { title: 'Bay Weekly', letter: 'B', color: '#8B5E1F', per_week: 8 },
        investigates: { title: 'Bayport Investigates', letter: 'I', color: '#6B1F3A', per_week: 2 }
    };

    // prototype.js: team folders in tree order. Shared is the default mode, so most folders are shared, with
    // one on read receipts (Courts) and one personal (Schools). unread is the count in the viewer's feed list,
    // which in a shared folder is the team's and the same for everyone. nobody is how many stories no one on
    // the team has read. last is who last read in it.
    var FOLDERS = [
        { id: 'cityhall', name: 'City Hall', icon: 'bank', mode: 'shared', gets: 'everyone', assigned: ['maya', 'devon'],
            sites: ['council', 'mayor', 'ledger', 'budget'], unread: 23, nobody: 23, last: { who: 'devon', when: '14 min ago', days: 0 } },
        { id: 'courts', name: 'Courts', icon: 'folder', mode: 'receipts', gets: 'everyone', assigned: ['priya'],
            sites: ['superior', 'appeals', 'courthouse', 'defender'], unread: 41, nobody: 12, last: { who: 'priya', when: '25 min ago', days: 0 }, collapsed: true },
        { id: 'port', name: 'Port and Shipping', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: ['jordan'],
            sites: ['port', 'freight', 'tidewater'], unread: 17, nobody: 17, last: { who: 'jordan', when: '2 hours ago', days: 0 } },
        { id: 'labor', parent: 'port', name: 'Labor', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: [],
            sites: ['dock', 'laborcouncil'], unread: 9, nobody: 9, last: { who: 'jordan', when: 'Yesterday', days: 1 }, collapsed: true },
        { id: 'transit', name: 'Transit', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: ['noor'],
            sites: ['metro', 'riders', 'rail'], unread: 38, nobody: 38, last: { who: 'noor', when: '9 days ago', days: 9 }, collapsed: true },
        { id: 'schools', name: 'Schools', icon: 'folder', mode: 'personal', gets: 'everyone', assigned: ['noor'],
            sites: ['usd', 'chalk', 'parents'], unread: 14, nobody: 9, last: { who: 'noor', when: '1 hour ago', days: 0 }, collapsed: true },
        { id: 'competitors', name: 'Competitors', icon: 'folder', mode: 'shared', gets: ['maya', 'devon', 'jordan'], assigned: ['devon'],
            sites: ['herald', 'tribune', 'harbordaily', 'kbpt', 'kbay', 'current', 'coastline', 'ledger', 'courthouse', 'capitolwire', 'eastside', 'neighbors', 'bayweekly', 'investigates'], unread: 20, nobody: 20, last: { who: 'maya', when: '3 hours ago', days: 0 }, collapsed: true }
    ];
    // prototype.js: five more team folders for ?many=1, to show what Coverage's grid does with more folders than
    // fit across the dialog. Sports, at the far end, needs someone.
    var EXTRA_FOLDERS = [
        { id: 'housing', name: 'Housing', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: ['jordan'],
            sites: ['tenants', 'permits'], unread: 15, nobody: 15, last: { who: 'jordan', when: '40 min ago', days: 0 }, collapsed: true, extra: true },
        { id: 'environment', name: 'Environment', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: ['priya'],
            sites: ['baykeeper', 'airquality'], unread: 7, nobody: 7, last: { who: 'priya', when: '3 hours ago', days: 0 }, collapsed: true, extra: true },
        { id: 'business', name: 'Business', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: ['devon'],
            sites: ['chamber', 'bizjournal'], unread: 26, nobody: 26, last: { who: 'devon', when: '50 min ago', days: 0 }, collapsed: true, extra: true },
        { id: 'weather', name: 'Weather', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: ['noor'],
            sites: ['nws'], unread: 4, nobody: 4, last: { who: 'noor', when: 'Yesterday', days: 1 }, collapsed: true, extra: true },
        { id: 'sports', name: 'Sports', icon: 'folder', mode: 'shared', gets: 'everyone', assigned: [],
            sites: ['dockers', 'prep'], unread: 19, nobody: 19, last: { who: 'maya', when: '5 days ago', days: 5 }, collapsed: true, extra: true }
    ];

    var sync_extra_folders = function () {
        var has = _.any(FOLDERS, function (f) { return f.extra; });
        if (S.many == '1' && !has) {
            _.each(EXTRA_FOLDERS, function (f) { FOLDERS.push(JSON.parse(JSON.stringify(f))); });
        } else if (S.many != '1' && has) {
            for (var i = FOLDERS.length - 1; i >= 0; i--) {
                if (FOLDERS[i].extra) FOLDERS.splice(i, 1);
            }
        }
    };
    var ORIGINAL_FOLDERS = JSON.parse(JSON.stringify(FOLDERS));

    var folder = function (id) { return _.find(FOLDERS, function (f) { return f.id == id; }); };

    var PRIVATE_FOLDERS = [
        { id: 'reading', name: 'Reading', feeds: [['nieman', 14], ['poynter', 9], ['ledger', 0], ['newsletter', 1]] },
        { id: 'weekend', name: 'Weekend', collapsed: true, unread: 31 }
    ];

    var MODES = {
        personal: { name: 'Personal', banner: 'Personal read status.', icon: 'personal' },
        receipts: { name: 'Read receipts', banner: 'Read receipts are on.', icon: 'receipts' },
        shared: { name: 'Shared', banner: 'Shared read status.', icon: 'shared' }
    };
    var MODE_RANK = { personal: 0, receipts: 1, shared: 2 };

    var ICONS = [
        { id: 'folder', name: 'Folder' }, { id: 'bank', name: 'City hall' }, { id: 'scales', name: 'Courts' },
        { id: 'anchor', name: 'Port' }, { id: 'train', name: 'Transit' }, { id: 'school', name: 'Schools' },
        { id: 'binoculars', name: 'Watching' }, { id: 'megaphone', name: 'Announcements' }
    ];

    // prototype.js: stories. In a shared folder read_by is who read it first. In a read receipts folder
    // readers is everyone who has read it.
    var STORIES = {
        cityhall: [
            { site: 'ledger', title: 'Council delays waterfront rezoning vote after a four hour hearing', author: 'Ana Whitfield', time: '10:14am',
                preview: 'More than 120 residents signed up to speak, most of them against the plan to allow towers of up to 14 stories along the old cannery piers.' },
            { site: 'mayor', title: 'Mayor names interim parks director as national search drags on', author: 'Press Office', time: '9:30am', read_by: { who: 'devon', at: '9:58am' },
                preview: 'Rosa Delgado, deputy director since 2019, will lead the department while the city finishes interviews with three finalists.', open: true },
            { site: 'council', title: 'Agenda: Finance Committee, Tuesday 2pm, includes $14 million stormwater bond', author: 'City Clerk', time: '8:55am', saved_by: 'priya',
                preview: 'Item 6 asks the committee to send the bond to the full council without a recommendation. Public comment opens at 1:30pm.' },
            { site: 'budget', title: 'Fire department overtime is up 31 percent this year, records show', author: 'Luis Ortega', time: '8:02am', read_by: { who: 'maya', at: '8:40am' },
                preview: 'Overtime topped $9.2 million through October, driven by 41 vacant firefighter positions and a busy wildfire season.' },
            { site: 'ledger', title: 'Councilmember Ortiz files ethics complaint over towing contract award', author: 'Ana Whitfield', time: 'Yesterday 6:12pm',
                preview: 'The complaint says the procurement office scored a bid from a donor\'s company higher after the deadline had passed.' },
            { site: 'mayor', title: 'City launches 311 text line in Spanish and Vietnamese', author: 'Press Office', time: 'Yesterday 4:30pm', read_by: { who: 'priya', at: '5:02pm' },
                preview: 'Residents can now text 311 for potholes, missed trash pickups and streetlight outages in three languages.' },
            { site: 'council', title: 'Minutes posted: Land Use Committee, November 24', author: 'City Clerk', time: 'Yesterday 3:05pm',
                preview: 'The committee voted 4 to 1 to advance the accessory dwelling unit ordinance with amendments on parking.' }
        ],
        courts: [
            { site: 'superior', title: 'Judge denies bail for man charged in Harbor Street shooting', author: 'Court Information Office', time: '9:20am',
                readers: [['priya', '8:12am'], ['maya', '9:03am'], ['devon', '9:20am']], open: true,
                preview: 'Judge Helen Park cited two prior failures to appear. The preliminary hearing is set for December 15.' },
            { site: 'appeals', title: 'Appeals court revives neighbors\' lawsuit over port expansion noise', author: 'Opinions Desk', time: '8:41am',
                readers: [['priya', '8:50am']],
                preview: 'The panel ruled 2 to 1 that the trial court should have let residents amend their nuisance claims.' },
            { site: 'superior', title: 'Calendar: Arraignments for Monday, December 1', author: 'Court Information Office', time: '7:00am',
                readers: [['priya', '7:10am'], ['maya', '7:32am'], ['devon', '7:40am'], ['jordan', '8:05am'], ['noor', '8:20am']],
                preview: 'Department 12 will hear 38 arraignments. Department 9 is closed for training.' },
            { site: 'defender', title: 'Public defender caseloads reach a record, office says', author: 'Mara Chen', time: 'Yesterday 5:45pm', readers: [],
                preview: 'Attorneys in the felony unit carry an average of 142 open cases, nearly double the state guideline.' },
            { site: 'courthouse', title: 'Jury selection begins in former harbor commissioner\'s fraud trial', author: 'Dan Ruiz', time: 'Yesterday 2:10pm',
                readers: [['devon', '2:30pm'], ['priya', '3:15pm']],
                preview: 'Prosecutors expect to call 30 witnesses over four weeks. The defense has not said whether he will testify.' }
        ],
        schools: [
            { site: 'usd', title: 'School board weighs closing two elementary schools next fall', author: 'District Communications', time: '9:05am', open: true,
                preview: 'Enrollment at Marsh Creek and Elm Avenue has fallen by a third since 2019. The board takes public comment December 9.' },
            { site: 'chalk', title: 'Teachers union and district reach a tentative contract', author: 'Kim Alvarez', time: '8:15am',
                preview: 'The three year deal includes raises of 4, 3 and 3 percent and caps on middle school class sizes.' },
            { site: 'parents', title: 'Parents push for later start times at high schools', author: 'Parents for Bayport Schools', time: 'Yesterday 7:30pm', read: true,
                preview: 'A petition with 2,400 signatures asks for an 8:45am start, citing research on teen sleep.' },
            { site: 'usd', title: 'Free meal program expands to 11 more campuses', author: 'District Communications', time: 'Yesterday 1:00pm',
                preview: 'Every student at the added schools can eat breakfast and lunch at no cost starting in January.' }
        ],
        transit: [
            { site: 'metro', title: 'Route 22 detours around Harbor Street water main break', author: 'Service Alerts', time: '9:12am', open: true,
                preview: 'Buses skip four stops between 5th and 9th Streets until crews reopen the eastbound lanes, expected Tuesday morning.' },
            { site: 'rail', title: 'Rail authority board delays vote on 25 cent fare increase', author: 'Board Clerk', time: '8:30am',
                preview: 'Directors asked staff for a low income discount plan before they vote again in January.' },
            { site: 'riders', title: 'Riders union asks for overnight service on the 9 line', author: 'Transit Riders Union', time: 'Yesterday 6:00pm',
                preview: 'Night shift workers at the port and the hospital say the last bus at 11:40pm leaves them stranded.' },
            { site: 'metro', title: 'Civic Center station elevator out for two weeks', author: 'Service Alerts', time: 'Yesterday 2:40pm',
                preview: 'Riders who need the elevator can use the shuttle from Harbor Plaza station, which runs every 15 minutes.' }
        ]
    };

    var OPEN_STORY_BODY = {
        cityhall: [
            'Mayor Teresa Vance on Monday named Rosa Delgado, a deputy director of the Parks and Recreation Department since 2019, to lead the department while the city finishes a national search that began in July.',
            'Delgado takes over from Marcus Hill, who left in October to run the state parks system. She oversaw the reopening of the Tidewater Promenade and the department\'s youth summer jobs program, which placed 640 teenagers this year.',
            'The search committee has interviewed three finalists, according to the mayor\'s office, and expects to send a recommendation to the mayor in January. Delgado has said she will not apply for the permanent job.',
            'The appointment does not need council approval. Councilmember Ortiz, who chairs the parks committee, said he would invite Delgado to the committee\'s December 10 meeting to talk about the department\'s maintenance backlog.'
        ],
        courts: [
            'A Superior Court judge on Monday denied bail for a 27 year old man charged with attempted murder in the November 14 shooting outside a convenience store on Harbor Street.',
            'Judge Helen Park said the defendant had failed to appear in court twice in the past three years and posed a risk to the two witnesses who identified him. His attorney had asked for bail of $250,000 with electronic monitoring.',
            'The preliminary hearing is scheduled for December 15 in Department 12.'
        ],
        transit: [
            'Bayport Metro detoured Route 22 around a water main break on Harbor Street early Monday. Buses skip the four stops between 5th and 9th Streets and pick up riders on Front Street instead.',
            'Water department crews expect to reopen the eastbound lanes by Tuesday morning. The agency said riders should allow ten extra minutes.'
        ],
        schools: [
            'The Bayport Unified school board will consider closing Marsh Creek and Elm Avenue elementary schools at the end of this school year, according to a staff report released Monday.',
            'Enrollment at the two schools has fallen by about a third since 2019. Staff estimate the closures would save $3.1 million a year, mostly in building costs.',
            'The board will take public comment at its December 9 meeting and could vote as soon as January.'
        ]
    };

    // ==========
    // = State  =
    // ==========

    var SCREENS = [
        { id: 'feeds', title: 'Feed list' },
        { id: 'stories', title: 'Story list' },
        { id: 'markread', title: 'Mark all read' },
        { id: 'folders', title: 'Folders tab' },
        { id: 'folder', title: 'Folder settings' },
        { id: 'coverage', title: 'Coverage' }
    ];
    var DEFAULTS = {
        screen: 'feeds', theme: 'light', as: 'manager', mark: 'band', coverage: 'grid', many: '0',
        folder: 'cityhall', settings: 'cityhall', menu: '0', move: '0', step: 'confirm', view: 'folder',
        tab: '', sharedmark: '0', from: 'folders'
    };
    // prototype.js: where folder settings can be opened from. Closing them goes back there: the Team dialog's tab
    // for folders and coverage, the reader for the feed list and the story banner.
    var FROMS = ['folders', 'coverage', 'feed', 'banner'];
    // prototype.js: the menus the feed list screen can show. menu=1 from the first version opens the team
    // folder's.
    var MENUS = ['folder', 'site', 'private', 'privatesite'];
    var S = _.clone(DEFAULTS);
    // prototype.js: what the page remembers between redraws but does not put in the URL.
    var UI = { status: null, picker: null, person_picker: null, flag_days: 7, marked: false, scrolls: {} };

    var read_url = function () {
        S = _.clone(DEFAULTS);
        var hash = window.location.hash.replace('#', '');
        if (_.find(SCREENS, function (screen) { return screen.id == hash; })) S.screen = hash;
        var query = window.location.search.replace('?', '');
        _.each(query.split('&'), function (pair) {
            var parts = pair.split('=');
            if (parts[0] && _.has(DEFAULTS, parts[0])) S[parts[0]] = decodeURIComponent(parts[1] || '');
            // prototype.js: links from before folder settings moved into the Team dialog named the folder with
            // ?dialog=, and land on the same folder's settings.
            if (parts[0] == 'dialog') S.settings = decodeURIComponent(parts[1] || '');
        });
        if (!folder(S.settings)) S.settings = 'cityhall';
        if (S.screen == 'markread') S.folder = 'cityhall';
        if (S.menu == '1') S.menu = 'folder';
        if (!_.contains(MENUS, S.menu)) S.menu = '0';
        if (S.as == 'member') S.move = '0';
        if (!_.contains(FROMS, S.from)) S.from = 'folders';
    };

    var write_url = function () {
        var query = _.compact(_.map(DEFAULTS, function (value, key) {
            if (key == 'screen' || S[key] == value) return null;
            return key + '=' + encodeURIComponent(S[key]);
        })).join('&');
        var url = window.location.pathname + (query ? '?' + query : '') + '#' + S.screen;
        window.history.replaceState(null, '', url);
    };

    var viewer = function () { return person(S.as == 'member' ? 'priya' : 'maya'); };
    var is_manager = function () { return S.as != 'member'; };

    var folder_visible = function (f) {
        return f.gets == 'everyone' || _.contains(f.gets, viewer().id);
    };

    var gets_people = function (f) {
        return f.gets == 'everyone' ? PEOPLE : _.filter(PEOPLE, function (p) { return _.contains(f.gets, p.id); });
    };

    // prototype.js: a Personal folder shows only who is assigned, so it can be flagged for nobody being
    // assigned but never for going unread.
    var is_stale = function (f) { return f.mode != 'personal' && f.last.days >= UI.flag_days; };
    var shows_reading = function (f) { return f.mode != 'personal'; };
    var is_unowned = function (f) { return !f.assigned.length; };

    // ============
    // = Helpers  =
    // ============

    var esc = function (text) {
        return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    };

    var icon = function (name, extra) {
        return '<span class="NB-team-icon NB-team-icon-' + name + (extra ? ' ' + extra : '') + '" aria-hidden="true"></span>';
    };

    var favicon = function (site_id) {
        var site = SITES[site_id];
        var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" rx="7" fill="' + site.color + '"/>' +
            '<text x="16" y="22.5" font-family="Helvetica, Arial, sans-serif" font-size="19" font-weight="700" fill="#fff" text-anchor="middle">' + site.letter + '</text></svg>';
        return 'data:image/svg+xml,' + encodeURIComponent(svg);
    };

    var shade = function (hex, amount) {
        var n = parseInt(hex.slice(1), 16);
        var mix = function (c) { return Math.round(amount > 0 ? c + (255 - c) * amount : c * (1 + amount)); };
        var r = mix(n >> 16), g = mix((n >> 8) & 255), b = mix(n & 255);
        return 'rgb(' + r + ', ' + g + ', ' + b + ')';
    };

    var display_name = function (id) {
        return id == viewer().id ? 'you' : person(id).name;
    };
    var Display_name = function (id) {
        return id == viewer().id ? 'You' : person(id).name;
    };

    var face = function (id, size) {
        var p = person(id);
        return '<span class="NB-team-face' + (size ? ' NB-team-face-' + size : '') + '" style="--nb-avatar-hue: ' + p.hue + '" aria-hidden="true">' + p.name.charAt(0).toUpperCase() + '</span>';
    };

    var faces = function (ids, size, max) {
        max = max || 3;
        var shown = ids.slice(0, max);
        var more = ids.length - shown.length;
        return '<span class="NB-team-faces">' + _.map(shown, function (id) { return face(id, size); }).join('') +
            (more > 0 ? '<span class="NB-team-faces-more">+' + more + '</span>' : '') + '</span>';
    };

    var avatar = function (id, extra) {
        var p = person(id);
        return '<div class="NB-team-avatar NB-team-avatar-initial ' + (extra || '') + '" style="--nb-avatar-hue: ' + p.hue + '" aria-hidden="true">' + p.name.charAt(0).toUpperCase() + '</div>';
    };

    var and_list = function (names) {
        if (names.length <= 1) return names.join('');
        if (names.length == 2) return names[0] + ' and ' + names[1];
        return names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
    };

    var assigned_names = function (f, bold) {
        return and_list(_.map(f.assigned, function (id) {
            var name = Display_name(id);
            return bold ? '<b>' + name + '</b>' : name;
        }));
    };

    var count_html = function (count) {
        var empty = function (n) { return n ? 'unread_count_full' : 'unread_count_empty'; };
        return '<div class="feed_counts_floater"><div class=" ' + (count ? 'unread_neutral' : '') + '">' +
            '<span class="unread_count unread_count_positive unread_count_empty">0</span>' +
            '<span class="unread_count unread_count_neutral ' + empty(count) + '">' + count + '</span>' +
            '<span class="unread_count unread_count_negative unread_count_empty">0</span>' +
            '</div></div>';
    };

    // prototype.js: the tinted section marks the team's part of the feed list, so its folders need no badge of
    // their own. The badge stays on private copies of team sites, which sit outside the section.
    var team_badge = function () {
        return S.mark == 'badge' ? '<span class="NB-team-badge"></span>' : '';
    };

    var folder_glyph = function (f) {
        return f.icon && f.icon != 'folder' ? icon(f.icon, 'NB-team-folder-glyph') : '';
    };

    // ===============
    // = Feed list   =
    // ===============

    // prototype.js: a site row in the feed list. A muted site is drawn the way feed_title_view.js and
    // unread_count_view.js draw one (NB-feed-inactive, the mute icon in place of the count), and on a team
    // site it says who muted it for the team.
    var render_feed = function (site_id, count, options) {
        options = options || {};
        var site = SITES[site_id];
        var team_mark = '';
        if (options.team_copy) {
            var in_folders = _.filter(FOLDERS, function (f) { return _.contains(f.sites, site_id) && folder_visible(f); });
            var names = and_list(_.pluck(in_folders, 'name'));
            team_mark = '<span class="NB-team-site-mark"><span class="NB-team-badge"></span></span>' +
                '<span class="NB-team-site-mark-hit" data-tip="Also in the team folder ' + esc(names) + '. Reading, saving, training or muting it here counts for the whole team"></span>';
        }
        var muted = options.team && site.muted_by;
        var counts = muted ?
            '<div class="feed_counts_floater"><div class=""><span class="NB-muted-icon" data-tip="Muted for the team by ' + esc(Display_name(site.muted_by)) + '"></span></div></div>' :
            count_html(count);
        return '<li class="feed ' + (count && !muted ? 'unread_neutral' : '') + (muted ? ' NB-feed-inactive' : '') + '"' +
            (options.anchor ? ' data-anchor="' + options.anchor + '"' : '') + '>' +
            '<div class="feed_counts">' + counts + '</div>' +
            '<img src="' + favicon(site_id) + '" class="feed_favicon">' + team_mark +
            '<span class="feed_title" dir="auto">' + esc(site.title) + '</span>' +
            (muted ? '<div class="NB-team-feed-note">Muted for the team by ' + esc(Display_name(site.muted_by)) + '</div>' : '') +
            '<div class="NB-feed-exception-icon"></div><div class="NB-feed-unfetched-icon"></div>' +
            '<div class="NB-feedlist-manage-icon" role="button"' + (options.anchor ? ' data-action="open-menu" data-menu="' + options.anchor + '"' : '') + '></div><div class="NB-feed-highlight"></div>' +
            '</li>';
    };

    // prototype.js: Shared is what a team folder is unless a manager picks otherwise, so the second mark goes on
    // the two exceptions. ?sharedmark=1 puts it on shared folders instead, as the first brief asked.
    var MODE_MARK_TIPS = {
        shared: 'Shared read status. A story read by anyone is read for everyone',
        receipts: 'Read receipts. Everyone keeps their own unread stories and sees who has read each one',
        personal: 'Personal read status. Everyone keeps their own unread stories'
    };

    var mode_mark = function (f) {
        var marked = S.sharedmark == '1' ? f.mode == 'shared' : f.mode != 'shared';
        if (!marked) return '';
        return '<span class="NB-team-mode-mark NB-team-mode-mark-' + f.mode + '" data-tip="' + MODE_MARK_TIPS[f.mode] + '">' + icon(MODES[f.mode].icon) + '</span>';
    };

    var folder_unread = function (f) {
        if (UI.marked && f.id == 'cityhall') return 0;
        var children = _.filter(FOLDERS, function (child) { return child.parent == f.id && folder_visible(child); });
        return f.unread + _.reduce(children, function (sum, child) { return sum + folder_unread(child); }, 0);
    };

    var render_team_folder = function (f) {
        var children = _.filter(FOLDERS, function (child) { return child.parent == f.id && folder_visible(child); });
        var collapsed = f.collapsed;
        var selected = (S.screen == 'stories' || S.screen == 'markread') && S.folder == f.id;
        var count = folder_unread(f);
        var assignees = f.assigned.length ?
            '<div class="NB-team-folder-assignees" data-tip="Assigned to ' + esc(assigned_names(f)) + '">' + faces(f.assigned, 'small') + '</div>' : '';
        var classes = ['folder_title'];
        if (f.assigned.length) classes.push('NB-team-has-assignees');
        if (collapsed && count) classes.push('NB-team-has-count');

        var feeds = '';
        if (!collapsed) {
            var site_counts = { cityhall: [8, 4, 9, 2], port: [6, 0, 11] }[f.id] || _.map(f.sites, function () { return 3; });
            if (UI.marked && f.id == 'cityhall') site_counts = [0, 0, 0, 0];
            feeds = '<ul class="folder ">' + _.map(f.sites, function (site_id, i) {
                return render_feed(site_id, site_counts[i], { team: true, anchor: site_id == 'tidewater' ? 'site' : null });
            }).join('') + _.map(children, render_team_folder).join('') + '<li class="feed NB-empty"></li></ul>';
        }

        return '<li class="folder NB-folder NB-team-folder' + (collapsed ? ' NB-folder-collapsed' : '') + (selected ? ' NB-selected' : '') + '" data-folder="' + f.id + '">' +
            '<div class="' + classes.join(' ') + '" data-action="open-folder" data-folder="' + f.id + '"' + (f.id == 'cityhall' ? ' data-anchor="folder"' : '') + '>' +
                (collapsed && count ? count_html(count) : '') +
                '<div class="NB-folder-icon' + (f.icon != 'folder' ? ' NB-has-custom-icon' : '') + '">' + folder_glyph(f) + team_badge() + '</div>' +
                assignees +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div>' +
                '<div class="NB-feedlist-manage-icon" role="button"' + (f.id == 'cityhall' ? ' data-action="open-menu" data-menu="folder"' : '') + '></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(f.name) + '</span>' + mode_mark(f) + '</span>' +
            '</div>' + feeds + '</li>';
    };

    var render_private_folder = function (pf) {
        var feeds = '';
        if (!pf.collapsed) {
            feeds = '<ul class="folder ">' + _.map(pf.feeds, function (feed) {
                return render_feed(feed[0], feed[1], { team_copy: feed[0] == 'ledger', anchor: feed[0] == 'poynter' ? 'privatesite' : null });
            }).join('') + '<li class="feed NB-empty"></li></ul>';
        }
        var anchor = pf.id == 'reading' ? ' data-anchor="private"' : '';
        return '<li class="folder NB-folder' + (pf.collapsed ? ' NB-folder-collapsed' : '') + '">' +
            '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder"' + anchor + '>' +
                (pf.collapsed ? count_html(pf.unread) : '') +
                '<div class="NB-folder-icon"></div>' +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div>' +
                '<div class="NB-feedlist-manage-icon" role="button"' + (anchor ? ' data-action="open-menu" data-menu="private"' : '') + '></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(pf.name) + '</span></span>' +
            '</div>' + feeds + '</li>';
    };

    var feeds_header = function (class_name, icon_src, title) {
        return '<div class="NB-feeds-header-container NB-feeds-header-river-container ' + class_name + '-container" style="display: block; opacity: 1;">' +
            '<div class="NB-feeds-header ' + class_name + ' NB-empty" role="link">' +
            '<img class="NB-feeds-header-icon" src="' + icon_src + '">' +
            '<div class="NB-feeds-header-title">' + title + '</div></div></div>';
    };

    var render_left_pane = function () {
        var top_folders = _.filter(FOLDERS, function (f) { return !f.parent && folder_visible(f); });
        var team_root = '<li class="folder NB-folder NB-team-root">' +
            '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                '<div class="NB-folder-icon NB-has-custom-icon">' + icon('team') + '</div>' +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div>' +
                '<div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(TEAM.name) + '</span><span class="NB-team-root-count">' + PEOPLE.length + ' teammates</span></span>' +
            '</div>' +
            '<ul class="folder ">' + _.map(top_folders, render_team_folder).join('') + '<li class="feed NB-empty"></li></ul>' +
            '</li>';

        var v = viewer();
        return '<div class="left-pane ui-layout-pane ui-layout-pane-west ui-layout-container NB-narrow-pane-blue" style="position: absolute; margin: 0px; inset: 0px auto 0px 0px; z-index: 2; width: 282px; display: block;">' +
            '<div class="left-north ui-layout-pane ui-layout-pane-north" style="position: absolute; margin: 0px; inset: 0px 0px auto; width: auto; z-index: 0; height: 37px; display: block;">' +
                '<div class="NB-feeds-header-user">' +
                    '<div class="NB-feeds-header-user-image"><img src="/media/img/reader/default_profile_photo.png"></div>' +
                    '<div class="NB-feeds-header-user-name" dir="auto">' + v.id + '</div>' +
                    '<div class="NB-feeds-header-collapse-sidebar" role="button"><img src="/media//img/icons/nouns/nav-left.svg"></div>' +
                    '<div class="NB-feeds-header-user-interactions" role="button"><div class="NB-feeds-header-user-interactions-badge NB-hidden"></div><img src="/media//img/icons/nouns/pulse.svg"></div>' +
                    '<div class="NB-feeds-header-dashboard"><div class="NB-feeds-header-left">' +
                        '<span class="NB-feeds-header-count NB-feeds-header-negative ">0</span>' +
                        '<span class="NB-feeds-header-count NB-feeds-header-neutral ">' + (UI.marked ? 196 : 219) + '</span>' +
                        '<span class="NB-feeds-header-count NB-feeds-header-positive ">4</span>' +
                    '</div></div>' +
                '</div>' +
            '</div>' +
            '<div class="left-center ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 37px 0px 36px; z-index: 0; display: block;">' +
                '<div class="left-center-content NB-sidebar NB-feedlists ui-layout-pane ui-layout-pane-center unread_view_neutral" style="position: absolute; margin: 0px; inset: 0px; z-index: 0; display: block; overflow-y: auto;">' +
                    '<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-dashboard-container NB-sticky-sidebar-primary">' +
                        '<div class="NB-feeds-header NB-feeds-header-river-dashboard NB-empty" role="link"><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/home.svg"><div class="NB-feeds-header-title">NewsBlur Dashboard</div></div>' +
                    '</div>' +
                    '<div class="NB-feeds-header-wrapper">' + feeds_header('NB-feeds-header-add-site', '/media/img/icons/nouns/add.svg', 'Add + Discover Sites') + '</div>' +
                    '<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-sites-container NB-sticky-sidebar-section" style="display: block; opacity: 1;">' +
                        '<div class="NB-feeds-header NB-feeds-header-river-sites NB-empty" role="link"><div class="NB-feeds-header-count unread_count"></div><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/all-stories.svg"><div class="NB-feeds-header-title">All Site Stories</div><div class="NB-feedlist-toggle-all-icon" title="Collapse All Folders"></div></div>' +
                    '</div>' +
                    '<ul class="folder NB-feedlist NB-sort-alphabetical" id="feed_list" style="display: block; opacity: 1;"><li class="folder NB-folder"><ul class="folder NB-root">' +
                        team_root + _.map(PRIVATE_FOLDERS, render_private_folder).join('') +
                    '</ul></li></ul>' +
                    '<div class="NB-feeds-header-container NB-feeds-header-read-container NB-sticky-sidebar-section NB-block" style="display: block;"><div class="NB-feeds-header NB-feeds-header-read" role="link"><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/indicator-unread.svg"><div class="NB-feeds-header-title">Read Stories</div></div></div>' +
                    feeds_header('NB-feeds-header-river-global', '/media/img/icons/nouns/global-shares.svg', 'Global Shared Stories') +
                '</div>' +
            '</div>' +
            '<div class="left-south ui-layout-pane ui-layout-pane-south" style="position: absolute; margin: 0px; inset: auto 0px 0px; width: auto; z-index: 0; height: 36px; display: block;">' +
                '<div class="NB-taskbar-container"><div class="NB-feed-taskbar">' +
                    '<div class="NB-task-button NB-task-add" role="button"><div class="NB-task-image"></div></div>' +
                    '<div class="NB-task-button NB-task-manage" role="button"><div class="NB-task-image"></div></div>' +
                    '<div class="NB-taskbar-intelligence"><div class="NB-intelligence-slider"><ul class="segmented-control">' +
                        '<li class="NB-intelligence-slider-control NB-intelligence-slider-red NB-active" role="button"> All </li>' +
                        '<li class="NB-intelligence-slider-control NB-intelligence-slider-yellow" role="button"><img src="/media/embed/icons/nouns/indicator-unread.svg"><span class="NB-intelligence-label">Unread</span></li>' +
                        '<li class="NB-intelligence-slider-control NB-intelligence-slider-green" role="button"><img src="/media/embed/icons/nouns/indicator-focus.svg"><span class="NB-intelligence-label">Focus</span></li>' +
                        '<li class="NB-intelligence-slider-control NB-intelligence-slider-blue" role="button"><img src="/media/embed/icons/nouns/saved-stories.svg"><span class="NB-intelligence-label">Saved</span></li>' +
                    '</ul></div></div>' +
                '</div></div>' +
            '</div>' +
        '</div>' +
        '<div class="ui-layout-resizer ui-layout-resizer-west ui-layout-resizer-open ui-layout-resizer-west-open" style="position: absolute; padding: 0px; margin: 0px; overflow: visible; z-index: 4; left: 282px; top: 0px; bottom: 0px; width: 1px;"></div>';
    };

    // ================
    // = Menus        =
    // ================

    // prototype.js: one item of a feed list menu, the markup reader.js show_manage_menu builds. A subtitle is
    // the reader's own (as on "Train & filter"); team_icon swaps the item's picture for the team glyph.
    var menu_item = function (class_name, title, options) {
        options = options || {};
        return '<li role="button" class="NB-menu-item ' + class_name + (options.team_icon ? ' NB-team-menu-team' : '') + '"' + (options.attrs || '') + '>' +
            '<div class="NB-menu-manage-image">' + (options.team_icon ? icon('team') : '') + '</div>' +
            '<div class="NB-menu-manage-title">' + title + '</div>' +
            (options.subtitle ? '<div class="NB-menu-manage-subtitle">' + options.subtitle + '</div>' : '') + '</li>';
    };
    var SEPARATOR = '<li class="NB-menu-separator"></li>';

    // prototype.js: a member sees one quiet line where a manager's edits would be.
    var managed_line = function (subtitle, tip) {
        return '<li role="button" class="NB-menu-item NB-team-menu-managed NB-team-menu-team" data-action="open-settings" data-folder="cityhall" data-from="feed" data-tip="' + tip + '">' +
            '<div class="NB-menu-manage-image">' + icon('team') + '</div>' +
            '<div class="NB-menu-manage-title">Managed by your team</div>' +
            '<div class="NB-menu-manage-subtitle">' + subtitle + '</div></li>';
    };

    // prototype.js: a quiet line in a team site's menu saying the actions under it are the team's.
    var team_note = function (text) {
        return '<li class="NB-team-menu-note">' + icon('team') + '<span>' + text + '</span></li>';
    };

    var MOVE_TO_TEAM_ACTION = ' data-action="open-move"';

    var menu_items = function (kind) {
        var manager = is_manager();
        if (kind == 'folder') {
            if (manager) {
                return [
                    menu_item('NB-menu-manage-mark-read NB-menu-manage-folder-mark-read', 'Mark folder as read for the team'),
                    menu_item('NB-menu-manage-folder-subscribe', 'Add a site to this folder'),
                    menu_item('NB-menu-manage-folder-subfolder', 'Create a new subfolder'),
                    SEPARATOR,
                    menu_item('NB-menu-manage-folder-settings', 'Folder settings', { subtitle: 'View settings, for the team' }),
                    menu_item('NB-team-menu-team-settings', 'Team folder settings', { team_icon: true, attrs: ' data-action="open-settings" data-folder="cityhall" data-from="feed"' }),
                    SEPARATOR,
                    menu_item('NB-menu-manage-move NB-menu-manage-folder-move', 'Move to folder'),
                    menu_item('NB-menu-manage-rename NB-menu-manage-folder-rename', 'Rename this folder'),
                    menu_item('NB-menu-manage-delete NB-menu-manage-folder-delete', 'Delete this folder')
                ];
            }
            return [
                menu_item('NB-menu-manage-mark-read NB-menu-manage-folder-mark-read', 'Mark folder as read for the team'),
                SEPARATOR,
                menu_item('NB-menu-manage-folder-settings', 'Folder settings', { subtitle: 'View settings, for the team' }),
                SEPARATOR,
                managed_line('City Hall is looked after by maya and devon', 'Only managers rename, move or delete team folders, or add and remove their sites')
            ];
        }
        if (kind == 'site') {
            var site = SITES.tidewater;
            var items = [
                menu_item('NB-menu-manage-mark-read NB-menu-manage-feed-mark-read', 'Mark as read for the team'),
                menu_item('NB-menu-manage-feed-reload', 'Insta-fetch stories'),
                SEPARATOR,
                menu_item('NB-menu-manage-feed-stats', 'Statistics'),
                menu_item('NB-menu-manage-feed-settings', 'Site settings', { subtitle: 'View settings, for the team' }),
                menu_item('NB-menu-manage-feed-notifications', 'Notifications', { subtitle: 'For the team' }),
                SEPARATOR,
                team_note('Training, muting and renaming act for the whole team'),
                menu_item('NB-menu-manage-feed-train', 'Train &amp; filter', { subtitle: 'What the team likes and dislikes' })
            ];
            items.push(menu_item('NB-menu-manage-unmute NB-menu-manage-feed-unmute', 'Un-mute for the team', { subtitle: 'Muted for the team by ' + Display_name(site.muted_by) }));
            items.push(menu_item('NB-menu-manage-rename NB-menu-manage-feed-rename', 'Rename for the team'));
            items.push(SEPARATOR);
            if (manager) {
                items.push(menu_item('NB-menu-manage-move NB-menu-manage-feed-move', 'Change folders', { subtitle: 'Between team folders' }));
                items.push(menu_item('NB-menu-manage-delete NB-menu-manage-feed-delete', 'Remove from Port and Shipping', { subtitle: 'For everyone' }));
            } else {
                items.push(managed_line('Only managers move or remove team sites', 'Moving and removing a team site is up to maya and devon'));
            }
            return items;
        }
        if (kind == 'private') {
            var private_items = [
                menu_item('NB-menu-manage-mark-read NB-menu-manage-folder-mark-read', 'Mark folder as read'),
                menu_item('NB-menu-manage-folder-subscribe', 'Add a site to this folder'),
                menu_item('NB-menu-manage-folder-subfolder', 'Create a new subfolder'),
                SEPARATOR,
                menu_item('NB-menu-manage-folder-settings', 'Folder settings')
            ];
            if (manager) {
                private_items.push(menu_item('NB-team-menu-move', 'Move to team', { team_icon: true, subtitle: 'Make it a ' + TEAM.name + ' folder', attrs: MOVE_TO_TEAM_ACTION + ' data-move="folder"' }));
            }
            return private_items.concat([
                SEPARATOR,
                menu_item('NB-menu-manage-move NB-menu-manage-folder-move', 'Move to folder'),
                menu_item('NB-menu-manage-rename NB-menu-manage-folder-rename', 'Rename this folder'),
                menu_item('NB-menu-manage-delete NB-menu-manage-folder-delete', 'Delete this folder')
            ]);
        }
        var site_items = [
            menu_item('NB-menu-manage-mark-read NB-menu-manage-feed-mark-read', 'Mark as read'),
            menu_item('NB-menu-manage-feed-reload', 'Insta-fetch stories'),
            SEPARATOR,
            menu_item('NB-menu-manage-feed-stats', 'Statistics'),
            menu_item('NB-menu-manage-feed-settings', 'Site settings'),
            menu_item('NB-menu-manage-feed-notifications', 'Notifications'),
            menu_item('NB-menu-manage-feed-train', 'Train &amp; filter', { subtitle: 'What you like and dislike' }),
            SEPARATOR
        ];
        if (manager) {
            site_items.push(menu_item('NB-team-menu-move', 'Move to team', { team_icon: true, subtitle: 'Put it in a team folder', attrs: MOVE_TO_TEAM_ACTION + ' data-move="site"' }));
        }
        return site_items.concat([
            menu_item('NB-menu-manage-move NB-menu-manage-feed-move', 'Change folders'),
            menu_item('NB-menu-manage-mute NB-menu-manage-feed-mute', 'Mute this site'),
            menu_item('NB-menu-manage-rename NB-menu-manage-feed-rename', 'Rename this site'),
            menu_item('NB-menu-manage-delete NB-menu-manage-feed-delete', 'Delete this site')
        ]);
    };

    // prototype.js: built the right way up here. place_menu turns it over, as reader.js does, when it opens
    // near the bottom of the window.
    var render_menu = function (kind) {
        var type = (kind == 'site' || kind == 'privatesite') ? 'feed' : 'folder';
        return '<div class="NB-menu-manage-container NB-team-proto-menu" data-kind="' + kind + '" style="display: block; opacity: 1; position: absolute;">' +
            '<div class="NB-menu-manage-arrow"><div class="NB-icon"></div></div>' +
            '<ul class="NB-menu-manage NB-menu-manage-' + type + '"><li class="NB-menu-separator-inverse"></li>' + menu_items(kind).join('') + '</ul></div>';
    };

    // ==================
    // = Move to team   =
    // ==================

    // prototype.js: the small sheet a manager's "Move to team" opens on a private folder or site. The folder
    // leaves their own list and becomes a team folder with the same sites; newsletters and briefing feeds stay.
    var render_move_sheet = function (kind) {
        var is_folder = kind == 'folder';
        var target = UI.move_target || (is_folder ? 'new' : 'cityhall');
        var name = is_folder ? 'Reading' : SITES.poynter.title;
        var tree = '<div class="NB-team-move-tree">' + _.map(FOLDERS, function (f) {
            var active = target == f.id;
            return '<div class="NB-team-choice NB-team-choice-small' + (active ? ' NB-active' : '') + (f.parent ? ' NB-team-choice-nested' : '') + '" role="radio" aria-checked="' + active + '" tabindex="0" data-action="move-target" data-target="' + f.id + '">' +
                '<span class="NB-team-choice-radio"></span>' +
                '<span class="NB-team-folder-name-icon">' + icon(f.icon == 'folder' ? 'folder' : f.icon) + '</span>' +
                '<span class="NB-team-choice-title">' + esc(f.name) + '</span>' + mode_pill(f.mode) + '</div>';
        }).join('') + '</div>';
        var new_choice = '<div class="NB-team-choice' + (target == 'new' ? ' NB-active' : '') + '" role="radio" aria-checked="' + (target == 'new') + '" tabindex="0" data-action="move-target" data-target="new">' +
            '<span class="NB-team-choice-radio"></span><div class="NB-team-choice-text"><div class="NB-team-choice-title">A new team folder</div>' +
            '<div class="NB-team-choice-detail">Inside ' + TEAM.name + ', with shared read status, for the whole team</div>' +
            (target == 'new' ? '<input type="text" class="NB-team-input NB-team-move-name" value="' + esc(is_folder ? 'Reading' : 'Industry') + '" aria-label="Folder name">' : '') +
            '</div></div>';
        var existing_choice = target != 'new' ?
            '<div class="NB-team-choice NB-team-choice-group NB-active">' +
                '<span class="NB-team-choice-radio"></span><div class="NB-team-choice-text"><div class="NB-team-choice-title">A team folder you already have</div>' + tree + '</div></div>' :
            '<div class="NB-team-choice" role="radio" aria-checked="false" tabindex="0" data-action="move-target" data-target="cityhall">' +
                '<span class="NB-team-choice-radio"></span><div class="NB-team-choice-text"><div class="NB-team-choice-title">A team folder you already have</div>' +
                '<div class="NB-team-choice-detail">' + FOLDERS.length + ' team folders</div></div></div>';
        var moving = is_folder ? [
            ['nieman', 'moves', 'Moves'],
            ['poynter', 'moves', 'Moves'],
            ['ledger', 'stays', 'Already in City Hall'],
            ['newsletter', 'private', 'Stays private']
        ] : [['poynter', 'moves', 'Moves']];
        var list = '<div class="NB-team-move-list">' + _.map(moving, function (item) {
            return '<div class="NB-team-move-site NB-team-move-' + item[1] + '"><img src="' + favicon(item[0]) + '" alt="">' +
                '<span class="NB-team-site-title">' + esc(SITES[item[0]].title) + '</span><span class="NB-team-move-status">' +
                icon(item[1] == 'moves' ? 'check' : (item[1] == 'private' ? 'lock' : 'team')) + item[2] + '</span></div>';
        }).join('') + '</div>';
        var body = '<div class="NB-team-move-intro">' + (is_folder ?
                '<b>Reading</b> leaves your own feed list and becomes a team folder, with its sites. Everyone it is shared with gets it, and reading, saving, training and muting there are the team\'s.' :
                '<b>' + esc(name) + '</b> leaves your own folders and goes into a team folder. Reading, saving, training and muting it are the team\'s from then on.') + '</div>' +
            '<div class="NB-team-move-label">Move it into</div>' +
            '<div class="NB-team-choices">' + (is_folder ? new_choice + existing_choice : existing_choice + new_choice) + '</div>' +
            '<div class="NB-team-move-label">' + (is_folder ? 'Its sites' : 'The site') + '</div>' + list +
            (is_folder ? '<div class="NB-team-move-note">' + icon('lock') + '<span>Newsletters and briefing feeds stay in your own feed list. They are never team sites.</span></div>' : '') +
            '<div class="NB-team-buttons NB-team-move-buttons">' + button('', 'Move to team', 'green', ' data-action="move-close"') + button('', 'Cancel', 'grey', ' data-action="move-close"') + '</div>';
        var title = '<div class="NB-icon"></div>Move to team<span class="NB-team-modal-subtitle">' + esc(name) + '</span>';
        return modal({ title: title, tabs: [], active: 'move', body: body, class_name: 'NB-team-move-sheet', small: true });
    };

    // ==================
    // = Story list     =
    // ==================

    var story_folder = function () { return folder(S.folder) || folder('cityhall'); };

    var render_banner = function (f) {
        var mode = MODES[f.mode];
        var count = gets_people(f).length;
        var detail = {
            shared: 'Reads, training and saved stories here are the team\'s, so a story read by any of you is read for all ' + count + ' of you.',
            receipts: 'Everyone keeps their own unread stories and sees who has read each one. Training and saved stories here are the team\'s.',
            personal: 'Everyone keeps their own unread stories, and nobody sees which ones you read. Training and saved stories here are the team\'s.'
        }[f.mode];
        var settings = is_manager() ? '<span class="NB-team-folder-banner-settings"><button type="button" class="NB-team-link" data-action="open-settings" data-folder="' + f.id + '" data-from="banner">' + icon('gear') + 'Folder settings</button></span>' : '';
        var assigned = f.assigned.length ?
            '<div class="NB-team-folder-banner-assigned">Assigned to ' + faces(f.assigned) + ' <span>' + assigned_names(f, true) + '.</span>' + settings + '</div>' :
            '<div class="NB-team-folder-banner-assigned"><span class="NB-team-flag-text">' + icon('nobody') + 'No one is assigned.</span>' + settings + '</div>';
        return '<div class="NB-team-folder-banner">' +
            '<div class="NB-team-folder-banner-icon">' + icon('team') + '</div>' +
            '<div class="NB-team-folder-banner-text">' +
                '<span class="NB-team-folder-banner-title">Team folder.</span> ' +
                '<span class="NB-team-folder-banner-mode">' + icon(mode.icon) + mode.banner + '</span>' +
                '<div class="NB-team-folder-banner-detail">' + detail + '</div>' +
                assigned +
            '</div>' +
        '</div>';
    };

    var story_read_for_viewer = function (f, story) {
        if (UI.marked && f.id == 'cityhall') return true;
        if (f.mode == 'shared') return !!story.read_by;
        if (f.mode == 'receipts') return _.any(story.readers, function (r) { return r[0] == viewer().id; });
        return !!story.read;
    };

    var render_read_marker = function (f, story) {
        if (f.mode == 'personal') return '';
        if (f.mode == 'shared' && story.read_by) {
            return ' <span class="NB-middot">·</span> <span class="NB-team-read-pill" data-tip="Read at ' + story.read_by.at + ', so it is read for everyone">' + icon('shared') + 'Read by ' + esc(display_name(story.read_by.who)) + '</span>';
        }
        if (f.mode == 'shared' && UI.marked && f.id == 'cityhall') {
            return ' <span class="NB-middot">·</span> <span class="NB-team-read-pill">' + icon('shared') + 'Read by ' + esc(display_name(viewer().id)) + '</span>';
        }
        if (f.mode == 'receipts' && story.readers && story.readers.length) {
            var total = gets_people(f).length;
            var all = story.readers.length >= total;
            return ' <span class="NB-middot">·</span> <span class="NB-team-read-pill' + (all ? ' NB-team-read-all' : '') + '" data-tip="Read by ' + esc(and_list(_.map(story.readers, function (r) { return display_name(r[0]); }))) + '">' +
                icon('receipts') + (all ? 'Read by everyone' : story.readers.length + ' of ' + total + ' read') + '</span>';
        }
        return '';
    };

    var render_story_row = function (f, story) {
        var site = SITES[story.site];
        var read = story_read_for_viewer(f, story);
        var selected = !!story.open;
        return '<div class="NB-story-title-container' + (selected ? ' NB-selected' : '') + '">' +
            '<div class="NB-story-title NB-story-title-split' + (read ? ' read' : '') + (selected ? ' NB-selected' : '') + (story.saved_by ? ' NB-story-starred' : '') + ' NB-story-neutral">' +
                '<div class="NB-storytitles-feed-border-inner" style="background-color: ' + shade(site.color, 0.55) + ';"></div>' +
                '<div class="NB-storytitles-feed-border-outer" style="background-color: ' + site.color + ';"></div>' +
                '<a href="#" class="story_title NB-hidden-fade" data-action="none">' +
                    '<div class="NB-storytitles-sentiment" role="button"></div>' +
                    '<div class="NB-story-manage-icon" role="button"></div>' +
                    '<div class="NB-story-feed"><img src="' + favicon(story.site) + '" class="feed_favicon"><span class="feed_title" dir="auto">' + esc(site.title) + '</span></div>' +
                    '<div class="NB-storytitles-star"' + (story.saved_by ? ' data-tip="Saved for the team by ' + esc(display_name(story.saved_by)) + '"' : '') + '></div><div class="NB-storytitles-share"></div>' +
                    '<span class="NB-storytitles-title" dir="auto">' + esc(story.title) + '</span>' +
                    '<div class="NB-storytitles-content-preview " dir="auto">' + esc(story.preview) + '</div>' +
                    '<div class="NB-story-title-split-bottom">' +
                        '<span class="story_date NB-hidden-fade" dir="auto">' + story.time + '</span> ' +
                        '<span class="NB-middot">·</span> <span class="NB-storytitles-author" dir="auto">' + esc(story.author) + '</span>' +
                        render_read_marker(f, story) +
                        (story.saved_by ? ' <span class="NB-middot">·</span> <span class="NB-team-saved-by">Saved for the team by ' + esc(display_name(story.saved_by)) + '</span>' : '') +
                    '</div>' +
                '</a>' +
            '</div><div class="NB-story-detail"></div></div>';
    };

    var render_read_by = function (f, story) {
        if (f.mode == 'shared' && story.read_by) {
            return '<div class="NB-team-read-by">' +
                '<span class="NB-team-read-by-label">' + icon('shared') + 'Read by</span>' +
                '<span class="NB-team-read-by-person">' + face(story.read_by.who) + Display_name(story.read_by.who) + ' <span class="NB-team-read-by-time">at ' + story.read_by.at + ', so it is read for everyone</span></span>' +
                '</div>';
        }
        if (f.mode == 'receipts') {
            var read_ids = _.map(story.readers, function (r) { return r[0]; });
            var waiting = _.filter(gets_people(f), function (p) { return !_.contains(read_ids, p.id); });
            return '<div class="NB-team-read-by">' +
                '<span class="NB-team-read-by-label">' + icon('receipts') + 'Read by</span>' +
                _.map(story.readers, function (r) {
                    return '<span class="NB-team-read-by-person">' + face(r[0]) + Display_name(r[0]) + ' <span class="NB-team-read-by-time">' + r[1] + '</span></span>';
                }).join('') +
                (waiting.length ? '<span class="NB-team-read-by-waiting">Not yet: ' + esc(and_list(_.map(waiting, function (p) { return Display_name(p.id); }))) + '</span>' : '') +
                '</div>';
        }
        return '';
    };

    var render_open_story = function (f) {
        var story = _.find(STORIES[f.id] || [], function (s) { return s.open; });
        if (!story) return '';
        var site = SITES[story.site];
        var date = story.time.indexOf('Yesterday') == 0 ? 'Yesterday, November 30th ' + story.time.replace('Yesterday ', '') : 'Today, December 1st ' + story.time;
        return '<li class="NB-feed-story NB-river-story read NB-selected NB-story-neutral">' +
            '<div class="NB-feed-story-header-feed" style="background-color: ' + site.color + '; background-image: linear-gradient(to top, ' + site.color + ', ' + shade(site.color, 0.18) + '); text-shadow: ' + shade(site.color, -0.35) + ' 0px 1px 0px;">' +
                '<div class="NB-feed-story-feed"><div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<img src="' + favicon(story.site) + '" class="feed_favicon NB-small-image NB-small-image-widen">' +
                '<span class="NB-feed-story-header-title" dir="auto">' + esc(site.title) + '</span></div>' +
            '</div>' +
            '<div class="NB-feed-story-header"><div class="NB-feed-story-header-info">' +
                '<div class="NB-feed-story-title-container"><div class="NB-feed-story-sentiment"></div><div class="NB-feed-story-manage-icon"></div>' +
                '<a class="NB-feed-story-title" dir="auto" href="#" data-action="none">' + esc(story.title) + '</a></div>' +
                '<div class="NB-feed-story-date-line"><div class="NB-feed-story-date" dir="auto">' + date + '</div>' +
                '<div class="NB-feed-story-author-wrapper"><span class="NB-middot">·</span><span dir="auto" class="NB-feed-story-author ">' + esc(story.author) + '</span></div></div>' +
                render_read_by(f, story) +
            '</div></div>' +
            '<div class="NB-feed-story-shares-container"></div>' +
            '<div class="NB-story-content-container"><div class="NB-story-content-wrapper "><div class="NB-story-content-positioning-wrapper">' +
                '<div dir="auto" class="NB-feed-story-content ">' + _.map(OPEN_STORY_BODY[f.id] || [], function (p) { return '<p>' + esc(p) + '</p>'; }).join('') + '</div>' +
            '</div></div></div>' +
        '</li>';
    };

    var render_feedbar = function (f) {
        var confirm = '';
        var mark_container;
        if (S.screen == 'markread' && !UI.marked && !UI.undone) {
            var count = f.unread;
            var reach = gets_people(f).length;
            mark_container = '<div class="NB-feedbar-mark-feed-read-container">' +
                '<div class="NB-feedbar-mark-feed-read-confirm NB-team-markread-confirm" style="display: flex;">' +
                    '<span class="NB-confirm-text">' + icon('team') + '<span>Mark <b>' + count + ' stories</b> read for all <b>' + reach + ' teammates</b>? You can undo this.</span></span>' +
                    '<span role="button" class="NB-confirm-yes" data-action="mark-yes">Yes<span class="NB-confirm-shortcut">↩</span></span>' +
                    '<span role="button" class="NB-confirm-no" data-action="mark-no">No<span class="NB-confirm-shortcut">esc</span></span>' +
                '</div></div>';
        } else if (S.screen == 'markread' && UI.marked) {
            mark_container = '<div class="NB-feedbar-mark-feed-read-container">' +
                '<span class="NB-team-markread-done">' + icon('check') + 'Marked 23 stories read for all 5 teammates' +
                '<button type="button" class="NB-team-markread-undo" data-action="mark-undo">' + icon('undo') + 'Undo</button></span></div>';
        } else if (S.screen == 'markread' && UI.undone) {
            mark_container = '<div class="NB-feedbar-mark-feed-read-container">' +
                '<span class="NB-team-markread-done NB-team-undone">' + icon('undo') + 'Undone. The 23 stories are unread again for everyone</span></div>';
        } else {
            mark_container = '<div class="NB-feedbar-mark-feed-read-container">' +
                '<div class="NB-feedbar-mark-feed-read" data-action="mark-ask" data-tip="Mark all as read"><div class="NB-icon"></div></div>' +
                '<div class="NB-feedbar-mark-feed-read-time" data-days="1">1d</div><div class="NB-feedbar-mark-feed-read-time" data-days="3">3d</div>' +
                '<div class="NB-feedbar-mark-feed-read-time" data-days="7">7d</div><div class="NB-feedbar-mark-feed-read-time" data-days="14">14d</div>' +
                '<div class="NB-feedbar-mark-feed-read-expand"></div></div>';
        }
        return '<div class="NB-feedbar content-north ui-layout-pane ui-layout-pane-north" style="position: absolute; margin: 0px; inset: 0px 0px auto; width: auto; z-index: 3; height: 36px; display: block;">' +
            '<ul class="segmented-control NB-taskbar NB-taskbar-nav">' +
                '<li class="NB-taskbar-button NB-task-story-previous" role="button"><div class="NB-task-image"></div></li>' +
                '<li class="NB-taskbar-button NB-task-story-next-unread NB-task-story-next-neutral" role="button"><div class="NB-task-image"></div><span class="NB-task-title">Next unread</span></li>' +
                '<li class="NB-taskbar-button NB-task-story-next" role="button"><div class="NB-task-image"></div></li>' +
            '</ul>' +
            '<div class="NB-story-titles-expand-sidebar"></div>' +
            '<div class="NB-story-titles-header"><div class="folder NB-folder NB-folder-collapsed NB-team-folder">' +
                '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                    mark_container +
                    '<div class="NB-search-container"><div class="NB-story-title-search"><input type="text" name="feed_search" class="NB-story-title-search-input NB-search-input" value=""><div class="NB-search-icon"></div><div class="NB-search-close"></div></div></div>' +
                    '<div class="NB-feedbar-options-container"><span class="NB-feedbar-options"><div class="NB-icon"></div> Unread <span class="NB-feedbar-options-order">· Newest</span></span></div>' +
                    '<div class="NB-story-title-indicator" style="display: none;"></div>' +
                    '<div class="NB-feedbar-discover-container"><div class="NB-feedbar-discover-icon"></div><span class="NB-feedbar-discover-text">Related Sites</span><div class="NB-icon"></div></div>' +
                    '<div class="NB-folder-icon' + (f.icon != 'folder' ? ' NB-has-custom-icon' : '') + '">' + (f.icon != 'folder' ? icon(f.icon, 'NB-team-folder-glyph') : '<img src="/media/img/icons/nouns/folder-open.svg" class="feed_favicon">') + team_badge() + '</div>' +
                    '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div>' +
                    '<div class="NB-feedlist-manage-icon" role="button"></div>' +
                    '<span class="folder_title_text" dir="auto"><span>' + esc(f.name) + '</span></span>' +
                '</div></div></div>' +
        '</div>';
    };

    var render_right_pane = function () {
        var f = story_folder();
        var stories = STORIES[f.id] || STORIES.cityhall;
        return '<div class="right-pane NB-story-pane-west ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 0px 0px 0px 283px; z-index: 2; display: block;">' +
            render_feedbar(f) +
            '<div class="content-pane ui-layout-container ui-layout-pane ui-layout-pane-center" style="overflow: hidden; position: absolute; margin: 0px; inset: 37px 0px 37px; z-index: 0; display: block;">' +
                '<div id="story_titles" class="right-north ui-layout-pane ui-layout-pane-west NB-narrow-content NB-layout-split" style="position: absolute; margin: 0px; inset: 0px auto 0px 0px; z-index: 0; width: 420px; height: 100%; display: block; overflow-y: auto;">' +
                    render_banner(f) +
                    '<div class="NB-story-titles">' + _.map(stories, function (story) { return render_story_row(f, story); }).join('') + '</div>' +
                '</div>' +
                '<div id="story_pane" class="content-center ui-layout-pane ui-layout-pane-center" style="position: absolute; margin: 0px; inset: 0px 0px 0px 421px; height: 100%; z-index: 0; display: block;">' +
                    '<div class="NB-story-pane-container" style="left: -100%;">' +
                        '<div class="NB-feed-story-view NB-narrow-content"><div class="NB-feed-stories-container" style="height: 100%; overflow-y: auto;">' +
                            '<ul class="NB-feed-stories NB-feed-view-feed">' + render_open_story(f) + '</ul>' +
                        '</div></div>' +
                    '</div>' +
                '</div>' +
                '<div class="ui-layout-resizer ui-layout-resizer-west ui-layout-resizer-open ui-layout-resizer-west-open" style="position: absolute; padding: 0px; margin: 0px; z-index: 2; left: 420px; top: 0px; bottom: 0px; width: 1px;"></div>' +
            '</div>' +
            '<div id="story_taskbar" class="NB-taskbar-container content-south ui-layout-pane ui-layout-pane-south" style="display: block; position: absolute; margin: 0px; inset: auto 0px 0px; width: auto; z-index: 0; height: 36px;">' +
                '<div class="NB-taskbar-flex">' +
                    '<ul class="segmented-control NB-taskbar NB-taskbar-view">' +
                        '<li class="NB-taskbar-button task_view_feed NB-first NB-active"><div class="NB-task-image"></div><span class="NB-task-title">Feed</span></li>' +
                        '<li class="NB-taskbar-button task_view_text"><div class="NB-task-image"></div><span class="NB-task-title">Text</span></li>' +
                        '<li class="NB-taskbar-button task_view_story"><div class="NB-task-image"></div><span class="NB-task-title">Story</span></li>' +
                    '</ul><div class="NB-taskbar-info"></div>' +
                    '<div class="NB-taskbar-options-container"><span class="NB-taskbar-options" role="button"><div class="NB-icon"></div> Style </span></div>' +
                    '<ul class="segmented-control NB-taskbar NB-taskbar-layout">' +
                        '<li class="NB-taskbar-button NB-task-layout-full"><div class="NB-task-image"></div><span class="NB-task-title">Full</span></li>' +
                        '<li class="NB-taskbar-button NB-task-layout-split NB-active"><div class="NB-task-image"></div><span class="NB-task-title">Split</span></li>' +
                        '<li class="NB-taskbar-button NB-task-layout-list"><div class="NB-task-image"></div><span class="NB-task-title">List</span></li>' +
                        '<li class="NB-taskbar-button NB-task-layout-magazine"><div class="NB-task-image"></div><span class="NB-task-title">Magazine</span></li>' +
                        '<li class="NB-taskbar-button NB-task-layout-grid"><div class="NB-task-image"></div><span class="NB-task-title">Grid</span></li>' +
                    '</ul>' +
                '</div>' +
            '</div>' +
        '</div>';
    };

    // ==================
    // = Dialog pieces  =
    // ==================

    // prototype.js: the same markup as common/settings_dialog.js make_group and make_row.
    var group = function (title, rows, class_name) {
        return '<div class="NB-preference-group ' + (class_name || '') + '"><div class="NB-preference-group-title">' + title + '</div>' +
            '<div class="NB-preference-group-rows">' + _.compact(rows).join('') + '</div></div>';
    };

    var row = function (class_name, title, hint, controls) {
        return '<div class="NB-preference ' + class_name + '"><div class="NB-preference-label"><div class="NB-preference-title">' + title + '</div>' +
            (hint ? '<div class="NB-preference-sublabel">' + hint + '</div>' : '') + '</div>' +
            '<div class="NB-preference-options">' + controls + '</div></div>';
    };

    var button = function (class_name, label, color, data) {
        return '<button type="button" class="NB-modal-submit-button NB-modal-submit-' + (color || 'grey') + ' ' + class_name + '"' + (data || '') + '>' + label + '</button>';
    };

    var art = function (name) {
        return '<span class="NB-pref-art">' + NEWSBLUR.TeamArt.draw(name) + '</span>';
    };

    // prototype.js: settings_dialog.js make_field_cards.
    var cards = function (options, class_name, active_value, attribute) {
        return '<div class="NB-pref-cards ' + (class_name || '') + '" role="radiogroup">' + _.map(options, function (option) {
            var active = option.value == active_value;
            return '<div class="NB-pref-card NB-pref-field-card' + (active ? ' NB-active' : '') + '" role="radio" tabindex="0" aria-checked="' + active + '" ' +
                attribute + '="' + option.value + '"' + (option.tip ? ' data-tip="' + esc(option.tip) + '"' : '') + '>' +
                art(option.art) + '<span class="NB-pref-caption">' + option.caption + '</span></div>';
        }).join('') + '</div>';
    };

    var person_chips = function (ids, checked_ids, action, extra_data) {
        return '<div class="NB-pref-chips">' + _.map(ids, function (id) {
            var checked = _.contains(checked_ids, id);
            var chip_id = 'NB-team-chip-' + action + '-' + id;
            return '<div class="NB-pref-chip NB-team-person-chip"><input type="checkbox" id="' + chip_id + '"' + (checked ? ' checked' : '') +
                ' data-action="' + action + '" data-person="' + id + '"' + (extra_data || '') + '><label for="' + chip_id + '">' + face(id) + Display_name(id) + '</label></div>';
        }).join('') + '</div>';
    };

    var modal = function (options) {
        var tabs = _.map(options.tabs || [], function (tab) {
            return '<div role="tab" tabindex="0" data-action="tab" data-tab="' + tab[0] + '" class="NB-modal-tab NB-modal-tab-' + tab[0] + (tab[0] == options.active ? ' NB-active' : '') + '">' + tab[1] + '</div>';
        }).join('');
        var status = UI.status ? '<div role="status" class="NB-preferences-status NB-visible ' + (UI.status == 'saved' ? 'NB-saved' : '') + '">' + (UI.status == 'saved' ? 'Saved' : UI.status) + '</div>' : '<div role="status" class="NB-preferences-status"></div>';
        return '<div id="simplemodal-overlay" class="simplemodal-overlay" data-action="close-modal"></div>' +
            '<div id="simplemodal-container" role="dialog" aria-modal="true" class="simplemodal-container' + (options.small ? ' NB-proto-small' : '') + '" data-scroll-key="' + (options.key || '') + '" style="width: 960px; border-radius: 6px;">' +
                '<a class="modalCloseImg simplemodal-close" title="Close" role="button" data-action="close-modal"></a>' +
                '<div tabindex="-1" class="simplemodal-wrap" style="height: 100%; outline: 0px; width: 100%; overflow: visible;">' +
                    '<div class="NB-modal-preferences NB-modal-team ' + (options.class_name || '') + ' NB-modal simplemodal-data" id="simplemodal-data">' +
                        '<div class="NB-modal-tabs">' + status + tabs + '</div>' +
                        '<h2 class="NB-modal-title">' + options.title + '</h2>' +
                        '<div class="NB-team-body"><div class="NB-tab NB-tab-' + options.active + ' NB-active">' + options.body + '</div></div>' +
                    '</div>' +
                '</div>' +
            '</div>';
    };

    // ===================
    // = Team dialog     =
    // ===================

    var team_tabs = function () {
        var tabs = [['members', 'Members'], ['folders', 'Folders'], ['coverage', 'Coverage']];
        if (is_manager()) tabs.push(['activity', 'Activity']);
        tabs.push(['billing', 'Billing']);
        return tabs;
    };

    var render_members_tab = function () {
        var used = PEOPLE.length;
        var seats = _.map(_.range(TEAM.seat_limit), function (i) { return '<span class="NB-team-seat' + (i < used ? ' NB-taken' : '') + '"></span>'; }).join('');
        var role_names = { owner: 'Owner', manager: 'Manager', member: 'Member' };
        var member_rows = _.map(PEOPLE, function (p) {
            var editable = S.as != 'member' && p.role != 'owner';
            var controls = editable ?
                '<div class="NB-team-member-controls">' + cards([
                    { value: 'member', caption: 'Member', art: 'role-member', tip: 'Reads with the team' },
                    { value: 'manager', caption: 'Manager', art: 'role-manager', tip: 'Invites and removes members, sets up team folders and sees the activity log' }
                ], 'NB-team-role-cards', p.role, 'data-role') + button('NB-team-remove', 'Remove') + '</div>' :
                '<div class="NB-team-member-controls"><div class="NB-team-role-text NB-team-role-' + p.role + '">' + role_names[p.role] + '</div></div>';
            return '<div class="NB-preference NB-team-member' + (editable ? ' NB-team-member-editable' : '') + '">' +
                '<div class="NB-preference-label NB-team-member-label">' + avatar(p.id) +
                    '<div class="NB-team-member-names"><div class="NB-preference-title NB-team-member-name"><span dir="auto" class="NB-team-username">' + p.id + '</span>' +
                    (p.id == viewer().id ? '<span class="NB-team-you">You</span>' : '') + '</div>' +
                    '<div class="NB-preference-sublabel">Joined ' + p.joined + '</div></div></div>' +
                '<div class="NB-preference-options">' + controls + '</div></div>';
        }).join('');
        return group('Team', [
            row('NB-team-name', 'Name', is_manager() ? 'Press Enter to save' : null, is_manager() && S.as != 'member' ?
                '<input type="text" class="NB-team-input NB-team-name-input" value="' + TEAM.name + '" aria-label="Team name">' :
                '<div class="NB-team-value"><div class="NB-team-value-main">' + TEAM.name + '</div></div>'),
            row('NB-team-seats', 'Seats', (TEAM.seat_limit - used) + ' seats are open',
                '<div class="NB-team-seats-count">' + used + ' of ' + TEAM.seat_limit + ' seats used</div><div class="NB-team-seats-meter" aria-hidden="true">' + seats + '</div>')
        ]) + '<div class="NB-preference-group"><div class="NB-preference-group-title">Teammates</div><div class="NB-preference-group-rows">' + member_rows + '</div></div>';
    };

    var mode_pill = function (mode) {
        return '<span class="NB-team-mode NB-team-mode-' + mode + '">' + icon(MODES[mode].icon) + MODES[mode].name + '</span>';
    };

    var render_folders_tab = function () {
        var editable = is_manager();
        var visible = _.filter(FOLDERS, folder_visible);
        var head = '<div class="NB-team-folders-head"><div>Folder</div><div>Who gets it</div><div>Read status</div><div>Assigned</div><div></div></div>';
        var rows = _.map(visible, function (f) {
            var gets = f.gets == 'everyone' ?
                '<span class="NB-team-folder-gets-text NB-team-folder-gets-everyone">Everyone</span>' :
                faces(f.gets, 'small', 3) + '<span class="NB-team-folder-gets-text">' + f.gets.length + ' teammates</span>';
            var assigned = f.assigned.length ?
                faces(f.assigned, null, 3) + '<span class="NB-team-folder-gets-text">' + esc(and_list(_.map(f.assigned, Display_name))) + '</span>' :
                '<span class="NB-team-folder-assigned-nobody">' + '<span class="NB-team-face NB-team-face-empty"></span>No one</span>';
            return '<div class="NB-team-folder-row' + (f.parent ? ' NB-team-folder-depth-1' : '') + '" role="button" tabindex="0" aria-label="' + esc(f.name) + ' settings" data-action="open-settings" data-folder="' + f.id + '" data-from="folders" data-row="' + f.id + '">' +
                '<div class="NB-team-folder-name"><div class="NB-team-folder-name-icon">' + icon(f.icon == 'folder' ? 'folder' : f.icon) + '</div>' +
                    '<div class="NB-team-folder-name-text"><div class="NB-team-folder-name-title">' + esc(f.name) + '</div>' +
                    '<div class="NB-team-folder-name-sub">' + f.sites.length + ' sites</div></div></div>' +
                '<div class="NB-team-folder-gets">' + gets + '</div>' +
                '<div>' + mode_pill(f.mode) + '</div>' +
                '<div class="NB-team-folder-assigned">' + assigned + '</div>' +
                '<div><button type="button" tabindex="-1" class="NB-team-folder-open" data-tip="' + (editable ? 'Folder settings' : 'About this folder') + '" aria-label="' + (editable ? 'Folder settings' : 'About this folder') + '">' + icon('caret') + '</button></div>' +
            '</div>';
        }).join('');
        var intro = editable ?
            '<div class="NB-team-list-intro"><div class="NB-team-list-intro-text">Everyone a folder is shared with sees it under ' + TEAM.name + '. Its sites act as one account for the team: reading, saves, training and mutes are shared. To bring in a folder you already follow, use Move to team on it in your feed list.</div>' +
                button('NB-team-new-folder', icon('plus') + 'New folder', 'green') + '</div>' :
            '<div class="NB-team-list-intro"><div class="NB-team-list-intro-text">maya and devon look after the team\'s folders. You can collapse them, change how you view them and train on top of them, and your own folders stay private.</div></div>';
        return '<div class="NB-preference-group"><div class="NB-preference-group-title">Team folders</div>' +
            '<div class="NB-preference-group-rows NB-team-folders-editable">' + intro + head + rows + '</div></div>';
    };

    var render_activity_tab = function () {
        var entries = [
            ['devon', '<b>devon</b> assigned <b>priya</b> to Courts', 'Today at 9:12am'],
            ['maya', '<b>maya</b> marked City Hall read for the team', 'Today at 8:41am'],
            ['devon', '<b>devon</b> muted Tidewater Shipping Journal for the team', 'Yesterday at 5:10pm'],
            ['maya', '<b>maya</b> switched Courts to read receipts', 'Yesterday at 4:02pm'],
            ['devon', '<b>devon</b> made the folder Labor inside Port and Shipping', 'Yesterday at 11:30am'],
            ['maya', '<b>maya</b> moved her folder City Hall to the team, with 4 sites', 'November 28 at 2:15pm'],
            ['maya', '<b>maya</b> shared Competitors with devon and jordan', 'November 28 at 2:02pm']
        ];
        return group('Activity', _.map(entries, function (entry) {
            return '<div class="NB-preference NB-team-member"><div class="NB-preference-label NB-team-member-label">' + avatar(entry[0]) +
                '<div class="NB-team-member-names"><div class="NB-preference-title" style="padding-top: 0">' + entry[1] + '</div>' +
                '<div class="NB-preference-sublabel">' + entry[2] + '</div></div></div><div class="NB-preference-options"></div></div>';
        }));
    };

    var render_billing_tab = function () {
        return group('Plan', [
            row('NB-team-plan', 'Plan', null, '<div class="NB-team-value"><div class="NB-team-value-main">Premium Team</div><div class="NB-team-value-detail">' +
                (is_manager() && S.as != 'member' ? '$79 a month, paid by card, renews on December 27, 2026' : 'Paid for by maya') + '</div></div>')
        ]);
    };

    // ======================
    // = Coverage           =
    // ======================

    var coverage_folders = function () { return _.filter(FOLDERS, function (f) { return true; }); };

    var render_needs = function () {
        var needs = [];
        var manager = is_manager();
        _.each(coverage_folders(), function (f) {
            if (is_unowned(f)) {
                needs.push('<li>' + icon('nobody') + '<span><b>' + esc(f.name) + '</b> has no one assigned.</span>' +
                    (manager ? '<button type="button" class="NB-team-link" data-action="picker" data-folder="' + f.id + '">Assign someone</button>' : '') + '</li>');
            } else if (is_stale(f)) {
                needs.push('<li>' + icon('clock') + '<span>Nobody has opened <b>' + esc(f.name) + '</b> in ' + f.last.days + ' days. ' + esc(assigned_names(f)) + (f.assigned.length > 1 ? ' are' : ' is') + ' assigned.</span>' +
                    (manager ? '<button type="button" class="NB-team-link" data-action="picker" data-folder="' + f.id + '">Change who is assigned</button>' : '') + '</li>');
            }
        });
        if (!needs.length) {
            return '<div class="NB-team-coverage-allclear">' + icon('check') + 'Every folder has someone assigned and has been read in the last ' + UI.flag_days + ' days.</div>';
        }
        return '<div class="NB-team-notice NB-team-notice-warning NB-team-coverage-needs" role="status">' +
            '<div class="NB-team-notice-title">' + (needs.length == 1 ? '1 folder needs someone' : needs.length + ' folders need someone') + '</div>' +
            '<ul class="NB-team-coverage-needs-list">' + needs.join('') + '</ul></div>';
    };

    var max_nobody = function () { return _.max(_.pluck(_.filter(FOLDERS, shows_reading), 'nobody')); };

    // prototype.js: in a shared folder the unread count is the team's, one number for everyone, so it is simply
    // "unread". In a read receipts folder everyone has their own count, so it is the stories nobody has read.
    var UNREAD_KIND = { shared: 'unread', receipts: 'nobody has read' };
    var UNREAD_TIP = { shared: 'Unread, one count for the whole team', receipts: 'Stories nobody on the team has read yet' };

    var render_picker = function (f) {
        var ids = _.pluck(gets_people(f), 'id');
        return '<div class="NB-team-coverage-picker' + (UI.animate ? ' NB-team-appear' : '') + '"><span class="NB-team-coverage-picker-label">Assign to ' + esc(f.name) + '</span>' +
            person_chips(ids, f.assigned, 'assign', ' data-folder="' + f.id + '"') +
            '<button type="button" class="NB-team-link NB-team-coverage-picker-done" data-action="picker-close">Done</button></div>';
    };

    var coverage_legend = function () {
        return '<div class="NB-team-coverage-legend">' +
            '<span>' + icon('shared') + '<b>Shared:</b> one unread count for the team, the same for everyone.</span>' +
            '<span>' + icon('receipts') + '<b>Read receipts:</b> what nobody has read yet.</span>' +
            '<span>' + icon('personal') + '<b>Personal:</b> only who is assigned.</span></div>';
    };

    var render_coverage_by_folder = function () {
        var manager = is_manager();
        var head = '<div class="NB-team-coverage-head"><div>Folder</div><div>Assigned</div>' +
            '<div class="NB-team-coverage-col-unread">Still to read</div><div>Last read</div></div>';
        var max = max_nobody();
        var rows = _.map(coverage_folders(), function (f) {
            var flagged = is_unowned(f) || is_stale(f);
            var assigned = f.assigned.length ?
                _.map(f.assigned, function (id) { return '<span class="NB-team-coverage-person">' + face(id) + Display_name(id) + '</span>'; }).join('') :
                '<span class="NB-team-flag-text">' + icon('nobody') + 'No one assigned</span>';
            var assign_button = manager ? '<button type="button" class="NB-team-coverage-assign" data-action="picker" data-folder="' + f.id + '" data-tip="Assign teammates to ' + esc(f.name) + '" aria-label="Assign">' + icon('plus') + '</button>' : '';
            var unread, last;
            if (!shows_reading(f)) {
                unread = '<div class="NB-team-coverage-private">Not shown</div>';
                last = '<div class="NB-team-coverage-private">Not shown in a personal folder</div>';
            } else {
                var width = Math.max(4, Math.round(f.nobody / max * 100));
                unread = '<div class="NB-team-coverage-unread-cell" data-tip="' + UNREAD_TIP[f.mode] + '"><div class="NB-team-coverage-unread-line"><span class="NB-team-coverage-unread-count">' + f.nobody + '</span> ' + UNREAD_KIND[f.mode] + '</div>' +
                    '<span class="NB-team-coverage-bar"><span class="NB-team-coverage-bar-fill" style="display: block; width: ' + width + '%"></span></span></div>';
                last = is_stale(f) ?
                    '<div class="NB-team-coverage-last-who"><span class="NB-team-flag-text">' + icon('clock') + Display_name(f.last.who) + '</span></div><div class="NB-team-coverage-last-when">' + f.last.when + '. Nobody since</div>' :
                    '<div class="NB-team-coverage-last-who">' + face(f.last.who, 'small') + Display_name(f.last.who) + '</div><div class="NB-team-coverage-last-when">' + f.last.when + '</div>';
            }
            return '<div class="NB-team-coverage-row' + (flagged ? ' NB-team-flagged' : '') + '">' +
                '<button type="button" class="NB-team-folder-name NB-team-folder-name-link" data-action="open-settings" data-folder="' + f.id + '" data-from="coverage" data-tip="' + (is_manager() ? 'Folder settings' : 'About this folder') + '"><div class="NB-team-folder-name-icon">' + icon(f.icon == 'folder' ? 'folder' : f.icon) + '</div>' +
                    '<div class="NB-team-folder-name-text"><div class="NB-team-folder-name-title">' + (f.parent ? '<span style="opacity: 0.55">' + esc(folder(f.parent).name) + ' / </span>' : '') + esc(f.name) + '</div>' +
                    '<div class="NB-team-folder-name-sub">' + MODES[f.mode].name + '</div></div></button>' +
                '<div class="NB-team-coverage-assigned">' + assigned + assign_button + '</div>' +
                unread +
                '<div class="NB-team-coverage-last">' + last + '</div>' +
                (UI.picker == f.id && manager ? render_picker(f) : '') +
            '</div>';
        }).join('');
        return '<div class="NB-preference-group"><div class="NB-preference-group-title">By folder</div><div class="NB-preference-group-rows" style="padding-top: 12px">' + head + rows + '</div>' + coverage_legend() + '</div>';
    };

    var render_coverage_by_person = function () {
        var manager = is_manager();
        var head = '<div class="NB-team-coverage-people-head"><div>Teammate</div><div>Assigned to</div><div data-tip="Unread in their shared folders, and what nobody has read in their read receipt folders. Personal folders are not counted">Still to read</div><div>Last read</div></div>';
        var role_names = { owner: 'Owner', manager: 'Manager', member: 'Member' };
        var rows = _.map(PEOPLE, function (p) {
            var mine = _.filter(FOLDERS, function (f) { return _.contains(f.assigned, p.id); });
            var chips = mine.length ? _.map(mine, function (f) {
                var stale = is_stale(f);
                return '<button type="button" class="NB-team-folder-chip' + (stale ? ' NB-team-flagged' : '') + '" data-action="open-settings" data-folder="' + f.id + '" data-from="coverage" data-tip="' + (stale ? 'Nobody has opened it in ' + f.last.days + ' days. ' : '') + 'Open its settings">' +
                    icon(stale ? 'clock' : MODES[f.mode].icon) + esc(f.name) + (stale ? ', ' + f.last.days + ' days' : '') + '</button>';
            }).join('') : '<span class="NB-team-coverage-none">Not assigned to any folder</span>';
            var counted = _.filter(mine, shows_reading);
            var total = _.reduce(counted, function (sum, f) { return sum + f.nobody; }, 0);
            var add = manager ? '<button type="button" class="NB-team-coverage-assign" data-action="person-picker" data-person="' + p.id + '" data-tip="Assign ' + p.name + ' to folders" aria-label="Assign">' + icon('plus') + '</button>' : '';
            var picker = '';
            if (UI.person_picker == p.id && manager) {
                var available = _.filter(FOLDERS, function (f) { return f.gets == 'everyone' || _.contains(f.gets, p.id); });
                picker = '<div class="NB-team-coverage-picker' + (UI.animate ? ' NB-team-appear' : '') + '" style="grid-column: 1 / -1"><span class="NB-team-coverage-picker-label">Assign ' + p.name + ' to</span><div class="NB-pref-chips">' +
                    _.map(available, function (f) {
                        var chip_id = 'NB-team-pchip-' + p.id + '-' + f.id;
                        return '<div class="NB-pref-chip"><input type="checkbox" id="' + chip_id + '"' + (_.contains(f.assigned, p.id) ? ' checked' : '') + ' data-action="assign" data-person="' + p.id + '" data-folder="' + f.id + '"><label for="' + chip_id + '">' + esc(f.name) + '</label></div>';
                    }).join('') + '</div><button type="button" class="NB-team-link NB-team-coverage-picker-done" data-action="picker-close">Done</button></div>';
            }
            return '<div class="NB-team-coverage-person-row">' +
                '<div class="NB-team-coverage-who">' + avatar(p.id) + '<div><div class="NB-team-coverage-who-name">' + p.id + (p.id == viewer().id ? ' <span class="NB-team-you">You</span>' : '') + '</div><div class="NB-team-coverage-who-role">' + role_names[p.role] + '</div></div></div>' +
                '<div class="NB-team-folder-chips">' + chips + add + '</div>' +
                '<div class="NB-team-coverage-unread"><span class="NB-team-coverage-unread-count">' + (counted.length ? total : '') + '</span></div>' +
                '<div class="NB-team-coverage-last"><div class="NB-team-coverage-last-when" style="opacity: 0.8; font-size: 13px">' + p.last_read + '</div></div>' +
                picker +
            '</div>';
        }).join('');
        return '<div class="NB-preference-group"><div class="NB-preference-group-title">By person</div><div class="NB-preference-group-rows" style="padding-top: 12px">' + head + rows + '</div>' + coverage_legend() + '</div>';
    };

    // prototype.js: the grid, teammates down the side and folders across. Every folder column is the same width,
    // so past about eight folders the grid scrolls sideways under a teammate column that stays put. Arrows by
    // the title page through the folders, the edge fades where more are hidden, and the arrow turns amber
    // when a folder that needs someone is out of view.
    var GRID_WHO_WIDTH = 168;
    var GRID_FOLDER_WIDTH = 96;

    var render_coverage_grid = function () {
        var manager = is_manager();
        var cols = coverage_folders();
        var colgroup = '<colgroup><col style="width: ' + GRID_WHO_WIDTH + 'px">' + _.map(cols, function () {
            return '<col style="width: ' + GRID_FOLDER_WIDTH + 'px">';
        }).join('') + '</colgroup>';
        var head = '<tr><th class="NB-team-matrix-who"></th>' + _.map(cols, function (f) {
            var flagged = is_unowned(f) || is_stale(f);
            var tip = flagged ? (is_unowned(f) ? 'No one is assigned' : 'Nobody has read it in ' + f.last.days + ' days') :
                MODES[f.mode].name + (f.parent ? ', inside ' + folder(f.parent).name : '');
            return '<th class="' + (flagged ? 'NB-team-flagged' : '') + '" data-folder="' + f.id + '"><button type="button" class="NB-team-matrix-folder" data-action="open-settings" data-folder="' + f.id + '" data-from="coverage" data-tip="' + esc(tip) + '. Click for its settings">' +
                icon(flagged ? (is_unowned(f) ? 'nobody' : 'clock') : MODES[f.mode].icon) + '<span>' + esc(f.name) + '</span></button></th>';
        }).join('') + '</tr>';
        var body = _.map(PEOPLE, function (p) {
            return '<tr><th class="NB-team-matrix-who"><div class="NB-team-coverage-who">' + avatar(p.id) + '<span>' + p.id + (p.id == viewer().id ? ' <span class="NB-team-you">You</span>' : '') + '</span></div></th>' + _.map(cols, function (f) {
                var flagged = is_unowned(f) || is_stale(f);
                var has = f.gets == 'everyone' || _.contains(f.gets, p.id);
                var assigned = _.contains(f.assigned, p.id);
                var cell;
                if (!has) {
                    cell = '<span class="NB-team-matrix-cell NB-team-matrix-cell-none" data-tip="' + p.name + ' does not get ' + esc(f.name) + '">&ndash;</span>';
                } else if (!manager) {
                    cell = '<span class="NB-team-matrix-cell NB-team-matrix-cell-static' + (assigned ? '' : ' NB-team-matrix-cell-open') + '"' + (assigned ? ' data-tip="' + p.name + ' is assigned to ' + esc(f.name) + '"' : '') + '>' + (assigned ? face(p.id) : '') + '</span>';
                } else if (assigned) {
                    cell = '<button type="button" class="NB-team-matrix-cell" data-action="toggle-assign" data-person="' + p.id + '" data-folder="' + f.id + '" data-tip="' + p.name + ' is assigned to ' + esc(f.name) + '. Click to unassign">' + face(p.id) + '</button>';
                } else {
                    cell = '<button type="button" class="NB-team-matrix-cell NB-team-matrix-cell-open" data-action="toggle-assign" data-person="' + p.id + '" data-folder="' + f.id + '" data-tip="Assign ' + p.name + ' to ' + esc(f.name) + '"></button>';
                }
                return '<td class="' + (flagged ? 'NB-team-flagged' : '') + '" data-folder="' + f.id + '">' + cell + '</td>';
            }).join('') + '</tr>';
        }).join('');
        var foot = '<tr><th class="NB-team-matrix-who">Still to read</th>' + _.map(cols, function (f) {
            return '<td class="' + (is_unowned(f) || is_stale(f) ? 'NB-team-flagged' : '') + '" data-folder="' + f.id + '"' + (shows_reading(f) ? ' data-tip="' + UNREAD_TIP[f.mode] + '"' : '') + '>' +
                (shows_reading(f) ? '<b>' + f.nobody + '</b> <span class="NB-team-matrix-kind">' + UNREAD_KIND[f.mode] + '</span>' : '<span class="NB-team-coverage-private">Personal</span>') + '</td>';
        }).join('') + '</tr><tr><th class="NB-team-matrix-who">Last read</th>' + _.map(cols, function (f) {
            var stale = is_stale(f);
            return '<td class="' + (is_unowned(f) || stale ? 'NB-team-flagged' : '') + '" data-folder="' + f.id + '">' +
                (shows_reading(f) ? '<span class="' + (stale ? 'NB-team-matrix-flag-cell' : '') + '">' + f.last.when.replace(' ago', '') + '</span>' : '<span class="NB-team-coverage-private">Personal</span>') + '</td>';
        }).join('') + '</tr>';
        var width = GRID_WHO_WIDTH + cols.length * GRID_FOLDER_WIDTH;
        var nav = '<div class="NB-team-matrix-nav">' +
            '<span class="NB-team-matrix-count">' + cols.length + ' folders</span>' +
            '<button type="button" class="NB-team-matrix-nav-button" data-action="grid-page" data-direction="-1" aria-label="Earlier folders">' + icon('caret', 'NB-team-icon-flip') + '</button>' +
            '<button type="button" class="NB-team-matrix-nav-button" data-action="grid-page" data-direction="1" aria-label="Later folders">' + icon('caret') + '<span class="NB-team-matrix-nav-flag"></span></button></div>';
        return '<div class="NB-preference-group NB-team-matrix-group"><div class="NB-team-matrix-heading"><div class="NB-preference-group-title">Who covers what</div>' + nav + '</div>' +
            '<div class="NB-preference-group-rows NB-team-matrix-panel"><div class="NB-team-matrix-scroll">' +
            '<table class="NB-team-matrix" style="width: ' + width + 'px">' + colgroup + '<thead>' + head + '</thead><tbody>' + body + '</tbody><tfoot>' + foot + '</tfoot></table>' +
            '</div></div>' + coverage_legend() + '</div>';
    };

    // prototype.js: after drawing, and on every scroll, the grid says which way more folders are, and whether a
    // folder that needs someone is among the hidden ones.
    var update_grid = function () {
        var scroller = document.querySelector('.NB-team-matrix-scroll');
        if (!scroller) return;
        var panel = scroller.parentNode;
        var max = scroller.scrollWidth - scroller.clientWidth;
        var at_start = scroller.scrollLeft <= 1;
        var at_end = scroller.scrollLeft >= max - 1;
        panel.classList.toggle('NB-team-matrix-overflows', max > 1);
        panel.classList.toggle('NB-more-left', !at_start);
        panel.classList.toggle('NB-more-right', !at_end);
        var view = scroller.getBoundingClientRect();
        var hidden_right = _.filter(scroller.querySelectorAll('thead th.NB-team-flagged'), function (th) {
            return th.getBoundingClientRect().left > view.right - 8;
        });
        var hidden_left = _.filter(scroller.querySelectorAll('thead th.NB-team-flagged'), function (th) {
            return th.getBoundingClientRect().right < view.left + GRID_WHO_WIDTH + 8;
        });
        var buttons = document.querySelectorAll('.NB-team-matrix-nav-button');
        if (buttons.length == 2) {
            buttons[0].disabled = at_start;
            buttons[1].disabled = at_end;
            buttons[0].classList.toggle('NB-team-flagged', hidden_left.length > 0);
            buttons[1].classList.toggle('NB-team-flagged', hidden_right.length > 0);
            buttons[1].setAttribute('data-tip', hidden_right.length ?
                (hidden_right.length == 1 ? 'A folder that needs someone is further along' : hidden_right.length + ' folders that need someone are further along') : 'Later folders');
            buttons[0].setAttribute('data-tip', hidden_left.length ? 'A folder that needs someone is further back' : 'Earlier folders');
        }
        var nav = document.querySelector('.NB-team-matrix-nav');
        if (nav) nav.classList.toggle('NB-hidden-nav', max <= 1);
    };

    var setup_grid = function () {
        var scroller = document.querySelector('.NB-team-matrix-scroll');
        if (!scroller) return;
        scroller.scrollLeft = UI.grid_scroll || 0;
        UI.grid_scroll = scroller.scrollLeft;
        scroller.addEventListener('scroll', function () {
            UI.grid_scroll = scroller.scrollLeft;
            update_grid();
        });
        update_grid();
    };

    var render_coverage_tab = function () {
        var layout = '<div class="NB-team-segmented NB-team-layout-switch" role="tablist" aria-label="Show coverage as">' +
                '<button type="button" role="tab" class="' + (S.coverage == 'grid' ? 'NB-active' : '') + '" data-action="cov-layout" data-layout="grid">' + icon('grid') + 'Grid</button>' +
                '<button type="button" role="tab" class="' + (S.coverage == 'list' ? 'NB-active' : '') + '" data-action="cov-layout" data-layout="list">' + icon('list') + 'List</button>' +
            '</div>';
        var by = S.coverage == 'list' ?
            '<div class="NB-team-segmented" role="tablist" aria-label="List by">' +
                '<button type="button" role="tab" class="' + (S.view == 'folder' ? 'NB-active' : '') + '" data-action="cov-view" data-view="folder">By folder</button>' +
                '<button type="button" role="tab" class="' + (S.view == 'person' ? 'NB-active' : '') + '" data-action="cov-view" data-view="person">By person</button>' +
            '</div>' : '';
        var main = S.coverage == 'grid' ? render_coverage_grid() : (S.view == 'person' ? render_coverage_by_person() : render_coverage_by_folder());
        var days = _.map([3, 7, 14, 30], function (d) { return '<option value="' + d + '"' + (d == UI.flag_days ? ' selected' : '') + '>' + d + ' days</option>'; }).join('');
        var flag_control = is_manager() ?
            '<div class="NB-team-inline-select"><select data-action="flag-days">' + days + '</select></div>' :
            '<div class="NB-team-value"><div class="NB-team-value-main">After ' + UI.flag_days + ' days</div><div class="NB-team-value-detail">Set by maya and devon</div></div>';
        return '<div class="NB-team-coverage-top"><div class="NB-team-coverage-switches">' + layout + by + '</div><div class="NB-team-coverage-asof">' +
                (is_manager() ? '' : 'Only maya and devon change who is assigned. ') + 'Monday, December 1 at 9:40am</div></div>' +
            render_needs() + main +
            group('Flags', [row('NB-team-flag-after', 'Flag a folder', 'When nobody has read in it for this long. Personal folders are flagged only when no one is assigned.', flag_control)]);
    };

    var render_team_dialog = function (active) {
        var tabs = team_tabs();
        if (!_.find(tabs, function (t) { return t[0] == active; })) active = 'folders';
        var drill = S.screen == 'folder';
        var body = drill ? render_folder_drill() : {
            members: render_members_tab, folders: render_folders_tab, coverage: render_coverage_tab,
            activity: render_activity_tab, billing: render_billing_tab
        }[active]();
        var key = drill ? 'drill:' + S.settings : 'team:' + active;
        return modal({ title: '<div class="NB-icon"></div>Team', tabs: tabs, active: active, body: body, key: key });
    };

    // =======================
    // = Folder settings     =
    // =======================

    var MODE_EXPLAIN = {
        personal: '<b>Everyone keeps their own unread stories,</b> and nobody sees which stories anyone reads here. Coverage shows only who is assigned.',
        receipts: '<b>Everyone keeps their own unread stories,</b> and every story shows who has read it and when. This applies wherever these sites appear, private folders included.',
        shared: '<b>Everyone sees one set of unread stories, the team\'s.</b> A story read by anyone is read for everyone, and shows who read it first. This applies wherever these sites appear, private folders included.'
    };

    var overlap_note = function (f) {
        var notes = [];
        _.each(f.sites, function (site_id) {
            var others = _.filter(FOLDERS, function (other) { return other.id != f.id && _.contains(other.sites, site_id); });
            _.each(others, function (other) {
                if (other.mode == f.mode) return;
                var winner = MODE_RANK[other.mode] > MODE_RANK[f.mode] ? other.mode : f.mode;
                var other_mode = { shared: 'is shared', receipts: 'uses read receipts', personal: 'is personal' }[other.mode];
                notes.push('<div class="NB-team-mode-note">' + icon('team') + '<div><b>' + esc(SITES[site_id].title) + '</b> is also in ' + esc(other.name) + ', which ' +
                    other_mode + '. A site in two team folders takes the more shared of their modes, so it is ' +
                    { personal: 'personal', receipts: 'on read receipts', shared: 'shared' }[winner] + ' in both.</div></div>');
            });
        });
        return notes.join('');
    };

    // prototype.js: what is one for the whole team on a team site, whatever the read mode.
    var ALSO_SHARED = ['Saved stories', 'Training', 'Mutes', 'Notifications', 'Site names', 'View settings'];

    var also_shared_row = function (f) {
        var muted = _.find(f.sites, function (site_id) { return SITES[site_id].muted_by; });
        var example = muted ?
            Display_name(SITES[muted].muted_by) + ' muted ' + esc(SITES[muted].title) + ', so it is muted for all of you.' :
            'A story anyone saves here is saved for all of you, and a site anyone renames is renamed for all of you.';
        return row('NB-team-folder-also-row', 'One for the team', 'Whoever does these on a site in this folder does them for everyone, in every read mode.',
            '<div class="NB-team-also-shared">' + _.map(ALSO_SHARED, function (item) {
                return '<span class="NB-team-also-item">' + item + '</span>';
            }).join('') + '</div>' +
            '<div class="NB-team-also-example">' + icon('team') + '<span>' + example + '</span></div>');
    };

    var muted_tag = function (site_id) {
        var by = SITES[site_id].muted_by;
        return by ? '<span class="NB-team-site-muted">Muted for the team by ' + esc(Display_name(by)) + '</span>' : '';
    };

    // prototype.js: the groups of a folder's settings, shown under the breadcrumb in the Team dialog's Folders tab
    // (render_folder_drill).
    var folder_body = function (f) {
        var editable = is_manager();
        var gets_ids = _.pluck(gets_people(f), 'id');
        var body;
        if (editable) {
            var icon_choices = '<div class="NB-team-icon-choices" role="radiogroup">' + _.map(ICONS, function (choice) {
                return '<button type="button" class="NB-team-icon-choice' + (choice.id == f.icon ? ' NB-active' : '') + '" data-action="icon" data-icon="' + choice.id + '" data-tip="' + choice.name + '" aria-label="' + choice.name + '">' + icon(choice.id) + '</button>';
            }).join('') + '</div>';
            var parents = '<select aria-label="Inside"><option>' + TEAM.name + '</option>' + _.map(_.filter(FOLDERS, function (o) { return !o.parent && o.id != f.id; }), function (o) {
                return '<option' + (f.parent == o.id ? ' selected' : '') + '>&nbsp;&nbsp;&nbsp;' + esc(o.name) + '</option>';
            }).join('') + '</select>';
            var gets_controls = cards([
                { value: 'everyone', caption: 'The whole team', art: 'team-gets-everyone', tip: 'Everyone on the team, and everyone who joins later' },
                { value: 'chosen', caption: 'Chosen teammates', art: 'team-gets-chosen', tip: 'Only the teammates you pick' }
            ], 'NB-team-gets-cards', f.gets == 'everyone' ? 'everyone' : 'chosen', 'data-gets') +
                (f.gets != 'everyone' ? '<div class="NB-pref-detail" style="display: block">' + person_chips(_.pluck(PEOPLE, 'id'), f.gets, 'gets') + '</div>' : '');
            var mode_controls = cards([
                { value: 'shared', caption: 'Shared', art: 'team-read-shared', tip: 'A story read by anyone is read for everyone. New team folders start here' },
                { value: 'receipts', caption: 'Read receipts', art: 'team-read-receipts', tip: 'Everyone sees who has read each story' },
                { value: 'personal', caption: 'Personal', art: 'team-read-personal', tip: 'Everyone keeps their own unread stories' }
            ], 'NB-team-mode-cards', f.mode, 'data-mode') +
                '<div class="NB-team-mode-explain">' + MODE_EXPLAIN[f.mode] + '</div>' + overlap_note(f);
            var sites = '<div class="NB-team-sites">' + _.map(f.sites, function (site_id) {
                var also = _.filter(FOLDERS, function (o) { return o.id != f.id && _.contains(o.sites, site_id); });
                return '<div class="NB-team-site"><img src="' + favicon(site_id) + '" alt=""><span class="NB-team-site-title">' + esc(SITES[site_id].title) + '</span>' +
                    muted_tag(site_id) +
                    (also.length ? '<span class="NB-team-site-also" data-tip="This site is in more than one team folder">' + icon('team') + 'Also in ' + esc(also[0].name) + '</span>' : '') +
                    '<span class="NB-team-site-meta">' + SITES[site_id].per_week + ' a week</span>' +
                    '<button type="button" class="NB-team-site-remove" data-tip="Remove from ' + esc(f.name) + ' for everyone" aria-label="Remove">' + icon('x') + '</button></div>';
            }).join('') + '</div>' +
                '<div class="NB-team-site-add"><input type="text" class="NB-team-input" placeholder="Site address, or a name to search for" aria-label="Add a site">' + button('', 'Add site', 'green') + '</div>';

            body = group('Folder', [
                row('NB-team-folder-name-row', 'Name', 'Press Enter to save. It changes for everyone.', '<input type="text" class="NB-team-input" value="' + esc(f.name) + '" aria-label="Folder name">'),
                row('NB-team-folder-icon-row', 'Icon', 'The team\'s mark stays on its corner in the feed list.', icon_choices),
                row('NB-team-folder-parent-row', 'Inside', 'Where it sits in the team\'s folders.', parents)
            ]) + group('Who gets it', [
                row('NB-team-folder-gets-row', 'Who gets it', 'Teammates who get it see it in their feed list. Nobody else does.', gets_controls)
            ]) + group('Reading', [
                row('NB-team-folder-mode-row', 'Read status', 'How reading in this folder is shared. New team folders start shared.', mode_controls),
                also_shared_row(f)
            ]) + group('Assigned', [
                row('NB-team-folder-assigned-row', 'Assigned to', 'Who keeps up with this folder. Their faces show on it in the feed list, and Coverage shows how it is going.',
                    person_chips(gets_ids, f.assigned, 'assign', ' data-folder="' + f.id + '"'))
            ]) + group('Sites', [
                row('NB-team-folder-sites-row', 'Sites', f.sites.length + ' sites. A site added here is followed for everyone who gets the folder.', sites)
            ]) + group('Remove', [
                row('NB-team-folder-delete-row', 'Delete this folder', 'It leaves everyone\'s feed list. Sites anyone also follows in their own folders stay there.', button('', 'Delete folder', 'grey'))
            ]);
        } else {
            var readonly_mode = cards([
                { value: 'shared', caption: 'Shared', art: 'team-read-shared' },
                { value: 'receipts', caption: 'Read receipts', art: 'team-read-receipts' },
                { value: 'personal', caption: 'Personal', art: 'team-read-personal' }
            ], 'NB-team-mode-cards NB-team-readonly-cards', f.mode, 'data-readonly');
            body = '<div class="NB-team-notice NB-team-notice-accent" role="status"><div class="NB-team-notice-text"><b>Managed by your team.</b> maya and devon set this folder up and can change it. You can still collapse it, change how you view it and train on top of it.</div></div>' +
                group('Folder', [
                    row('', 'Name', null, '<div class="NB-team-value"><div class="NB-team-value-main">' + esc(f.name) + '</div><div class="NB-team-value-detail">Inside ' + TEAM.name + '</div></div>'),
                    row('', 'Who gets it', null, '<div class="NB-team-value"><div class="NB-team-value-main">' + (f.gets == 'everyone' ? 'The whole team' : esc(and_list(_.map(f.gets, Display_name)))) + '</div></div>')
                ]) + group('Reading', [
                    row('', 'Read status', null, readonly_mode + '<div class="NB-team-mode-explain">' + MODE_EXPLAIN[f.mode] + '</div>'),
                    also_shared_row(f)
                ]) + group('Assigned', [
                    row('', 'Assigned to', null, '<div class="NB-team-value"><div class="NB-team-value-main" style="display: flex; align-items: center; gap: 8px">' + faces(f.assigned) + esc(assigned_names(f)) + '</div></div>')
                ]) + group('Sites', [
                    row('', 'Sites', f.sites.length + ' sites', '<div class="NB-team-sites">' + _.map(f.sites, function (site_id) {
                        return '<div class="NB-team-site"><img src="' + favicon(site_id) + '" alt=""><span class="NB-team-site-title">' + esc(SITES[site_id].title) + '</span>' + muted_tag(site_id) + '<span class="NB-team-site-meta">' + SITES[site_id].per_week + ' a week</span></div>';
                    }).join('') + '</div>')
                ]);
        }
        return body;
    };

    // prototype.js: the Team dialog tab that folder settings go back to.
    var back_target = function () {
        return S.from == 'coverage' ? 'coverage' : 'folders';
    };
    // prototype.js: folder settings inside the Team dialog, under the Folders tab, with a breadcrumb that stays at
    // the top of the tab while a long folder scrolls. Its first part goes back to the list. Coming from Coverage,
    // a link at its end goes back there too.
    var render_folder_drill = function () {
        var f = folder(S.settings) || folder('cityhall');
        var crumbs = '<div class="NB-team-crumbs">' +
            '<button type="button" class="NB-team-crumb-link" data-action="folder-back" data-to="folders" data-tip="All team folders">' +
                icon('back') + 'Folders</button>' +
            '<span class="NB-team-crumb-sep" aria-hidden="true">\u203a</span>' +
            '<span class="NB-team-crumb-current"><span class="NB-team-folder-name-icon">' + icon(f.icon == 'folder' ? 'folder' : f.icon) + '</span>' + esc(f.name) + '</span>' +
            '<span class="NB-team-crumb-sub">Team folder in ' + esc(f.parent ? folder(f.parent).name : TEAM.name) + '</span>' +
            (S.from == 'coverage' ? '<button type="button" class="NB-team-link NB-team-crumb-return" data-action="folder-back" data-to="coverage">Back to Coverage</button>' : '') +
            '</div>';
        return crumbs + '<div class="NB-team-drill-body">' + folder_body(f) + '</div>';
    };

    // =================
    // = Chrome        =
    // =================

    var proto_group = function (key, options, current) {
        return '<div class="NB-proto-group">' + _.map(options, function (option) {
            return '<button type="button" data-proto="' + key + '" data-value="' + option[0] + '" class="' + (option[0] == current ? 'NB-active' : '') + '">' + option[1] + '</button>';
        }).join('') + '</div>';
    };

    var REC = '<span class="NB-proto-rec" title="Chosen by the owner">★</span>';

    var render_chrome = function () {
        var screens = proto_group('screen', _.map(SCREENS, function (screen, i) {
            return [screen.id, '<span class="NB-proto-num">' + (i + 1) + '</span>' + screen.title];
        }), S.screen);
        var context = [];
        var note = '';
        if (S.screen == 'feeds') {
            context.push('<span class="NB-proto-label">Team folder mark</span>' + proto_group('mark', [['band', 'Tinted section' + REC], ['badge', 'Corner badge']], S.mark));
            context.push('<span class="NB-proto-label">Menu</span>' + proto_group('menu', [['0', 'Closed'], ['folder', 'Team folder'], ['site', 'Team site'], ['private', 'Private folder'], ['privatesite', 'Private site']], S.move != '0' ? '' : S.menu));
            if (is_manager()) context.push('<span class="NB-proto-label">Move to team</span>' + proto_group('move', [['folder', 'Folder'], ['site', 'Site']], S.move));
        } else if (S.screen == 'stories') {
            context.push('<span class="NB-proto-label">Folder</span>' + proto_group('folder', [['cityhall', 'City Hall, shared'], ['courts', 'Courts, read receipts'], ['schools', 'Schools, personal']], S.folder));
        } else if (S.screen == 'markread') {
            context.push('<span class="NB-proto-label">Step</span>' + proto_group('step', [['confirm', 'Asking'], ['undo', 'Marked, with Undo']], UI.marked ? 'undo' : 'confirm'));
            note = 'City Hall is shared, so marking it read marks it for everyone. Click Yes, then Undo.';
        } else if (S.screen == 'folders') {
            note = is_manager() ? 'Click a folder to open its settings.' : 'A member sees the same list read only, and only the folders shared with them.';
        } else if (S.screen == 'folder') {
            context.push('<span class="NB-proto-label">Opened from</span>' + proto_group('from', [['folders', 'Folders tab'], ['coverage', 'Coverage'], ['feed', 'Feed list'], ['banner', 'Story banner']], S.from));
            context.push('<span class="NB-proto-label">Folder</span>' + proto_group('settings', [['cityhall', 'City Hall'], ['courts', 'Courts'], ['port', 'Port'], ['competitors', 'Competitors']], S.settings));
            note = { cityhall: 'Shared.', courts: 'Read receipts, with the note about a site in two folders.', port: 'The muted site is under Sites.', competitors: 'Chosen teammates, and 14 sites.' }[S.settings] || '';
        } else if (S.screen == 'coverage') {
            context.push('<span class="NB-proto-label">Team folders</span>' + proto_group('many', [['0', '7'], ['1', '12, more than fit']], S.many));
            note = is_manager() ? 'Folder names and the callout\'s links open that folder\'s settings, with Back to Coverage.' : 'Members see all of Coverage, read only. Folder names open their settings.';
        }
        return '<div class="NB-proto-row">' +
                '<div class="NB-proto-name">Premium Team core<span>Prototype</span></div>' +
                screens +
                '<div class="NB-proto-spacer"></div>' +
                '<span class="NB-proto-label">Theme</span>' + proto_group('theme', [['light', 'Light'], ['sepia', 'Warm'], ['gray', 'Gray'], ['dark', 'Dark']], S.theme) +
                '<span class="NB-proto-label">Viewing as</span>' + proto_group('as', [['manager', 'maya, owner'], ['member', 'priya, member']], S.as) +
            '</div>' +
            '<div class="NB-proto-row">' + context.join('') + '<span class="NB-proto-note">' + note + '</span></div>';
    };

    // =================
    // = Drawing       =
    // =================

    var apply_theme = function () {
        var body = document.body.classList;
        body.toggle('NB-dark', S.theme == 'dark' || S.theme == 'gray');
        body.toggle('NB-gray', S.theme == 'gray');
        body.toggle('NB-sepia', S.theme == 'sepia');
        body.toggle('NB-team-mark-band', S.mark == 'band');
    };

    var render = function () {
        hide_tip();
        sync_extra_folders();
        apply_theme();
        document.querySelector('.NB-proto-chrome').innerHTML = render_chrome();
        remember_scroll();
        if (_.contains(['feeds', 'stories', 'markread'], S.screen)) UI.reader_screen = S.screen == 'markread' ? 'stories' : S.screen;
        var frame = document.querySelector('.NB-proto-frame');
        var html = '<div class="NB-layout ui-layout-container NB-view-river" style="overflow: hidden;">' + render_left_pane() + render_right_pane() + '</div>';
        if (S.screen == 'feeds' && S.menu != '0' && S.move == '0') html += render_menu(S.menu);
        if (S.screen == 'feeds' && S.move != '0' && is_manager()) html += render_move_sheet(S.move);
        if (S.screen == 'folders') html += render_team_dialog(S.tab || 'folders');
        if (S.screen == 'coverage') html += render_team_dialog(S.tab || 'coverage');
        if (S.screen == 'folder') html += render_team_dialog('folders');
        frame.innerHTML = html;
        UI.animate = false;
        place_menu();
        place_modal();
        bring_into_view();
        setup_grid();
        var picker = frame.querySelector('.NB-team-coverage-picker');
        if (picker && UI.scroll_to_picker) {
            picker.scrollIntoView({ block: 'nearest' });
            UI.scroll_to_picker = false;
        }
        write_url();
    };

    // prototype.js: opens under the row it belongs to with its arrow over the row's menu button, or above the
    // row with its items turned over when there is no room below (reader.js show_manage_menu).
    var place_menu = function () {
        var menu = document.querySelector('.NB-team-proto-menu');
        if (!menu) return;
        var row = document.querySelector('[data-anchor="' + menu.getAttribute('data-kind') + '"]');
        if (!row) { menu.remove(); return; }
        var frame = document.querySelector('.NB-proto-frame').getBoundingClientRect();
        var rect = row.getBoundingClientRect();
        var toplevel = row.classList.contains('NB-toplevel');
        var left = toplevel ? rect.left + 8 : rect.left - 20;
        menu.style.left = Math.max(4, left - frame.left) + 'px';
        var height = menu.offsetHeight;
        if (rect.bottom - frame.top + height > frame.height - 8) {
            menu.classList.add('NB-inverse');
            var list = menu.querySelector('.NB-menu-manage');
            _.each(_.toArray(list.children).reverse(), function (item) { list.appendChild(item); });
            menu.style.top = (rect.top - frame.top - height) + 'px';
            menu.style.borderRadius = '0px 8px 8px 0px';
            menu.querySelector('.NB-menu-manage-arrow').style.borderRadius = '0px 0px 5px 5px';
        } else {
            menu.style.top = (rect.bottom - frame.top) + 'px';
            menu.style.borderRadius = '0px 8px 0px 0px';
            menu.querySelector('.NB-menu-manage-arrow').style.borderRadius = '5px 5px 0px 0px';
        }
        row.classList.add('NB-showing-menu');
    };

    // prototype.js: each view keeps its own scroll position (a Team dialog tab, one folder's settings), so going
    // back lands where the person left it.
    var remember_scroll = function () {
        var container = document.getElementById('simplemodal-container');
        if (!container) return;
        var key = container.getAttribute('data-scroll-key');
        var tab = container.querySelector('.NB-tab.NB-active');
        if (key && tab) UI.scrolls[key] = tab.scrollTop;
    };

    // prototype.js: after going back from a folder opened outside the Team dialog, its row comes into view and
    // lights once. Coverage's links into the drill down land on who is assigned.
    var bring_into_view = function () {
        var tab = document.querySelector('#simplemodal-container .NB-tab.NB-active');
        if (!tab) return;
        if (UI.focus_row) {
            var row = tab.querySelector('[data-row="' + UI.focus_row + '"]');
            if (row) {
                if (UI.focus_row_scroll) tab.scrollTop = Math.max(0, row.offsetTop - tab.clientHeight / 2 + row.offsetHeight / 2);
                row.classList.add('NB-team-row-focus');
            }
            UI.focus_row = null;
            UI.focus_row_scroll = false;
        }
        if (UI.focus_section) {
            var section = tab.querySelector('.' + UI.focus_section);
            var crumbs = tab.querySelector('.NB-team-crumbs');
            if (section) tab.scrollTop = Math.max(0, section.closest('.NB-preference-group').offsetTop - (crumbs ? crumbs.offsetHeight : 0) - 8);
            UI.focus_section = null;
        }
        var wrap = document.querySelector('#simplemodal-container .simplemodal-wrap');
        if (wrap && UI.focus_modal) {
            wrap.focus({ preventScroll: true });
            UI.focus_modal = false;
        }
    };

    var place_modal = function () {
        var container = document.getElementById('simplemodal-container');
        if (!container) return;
        var frame = document.querySelector('.NB-proto-frame');
        var small = container.classList.contains('NB-proto-small');
        var tab = container.querySelector('.NB-tab.NB-active');
        var width = Math.min(small ? 600 : 960, frame.clientWidth - 48);
        var height = Math.min(700, frame.clientHeight - 64);
        container.style.width = width + 'px';
        if (small) {
            container.style.height = 'auto';
            tab.style.height = 'auto';
            height = Math.min(container.offsetHeight, frame.clientHeight - 64);
        }
        container.style.height = height + 'px';
        container.style.left = Math.round((frame.clientWidth - width - 16) / 2) + 'px';
        container.style.top = Math.round((frame.clientHeight - height - 16) / 2) + 'px';
        var top = tab.getBoundingClientRect().top - container.getBoundingClientRect().top;
        tab.style.height = (height - top - 4) + 'px';
        tab.style.overflowY = 'auto';
        tab.scrollTop = UI.scrolls[container.getAttribute('data-scroll-key')] || 0;
    };

    // =================
    // = Tooltips      =
    // =================

    // prototype.js: reader_utils.js show_tip, the one instant tooltip the reader moves between elements.
    var show_tip = function (target) {
        var tip = document.querySelector('.NB-tip');
        if (!tip) {
            tip = document.createElement('div');
            tip.className = 'NB-tip';
            tip.setAttribute('role', 'tooltip');
            tip.innerHTML = '<div class="NB-tip-text"></div><div class="NB-tip-arrow"></div>';
            document.body.appendChild(tip);
        }
        var anchor = target.querySelector('.NB-pref-art') || target;
        var rect = anchor.getBoundingClientRect();
        tip.querySelector('.NB-tip-text').textContent = target.getAttribute('data-tip');
        tip.classList.add('NB-visible');
        var width = tip.offsetWidth, height = tip.offsetHeight;
        var center = rect.left + rect.width / 2;
        var left = Math.max(8, Math.min(window.innerWidth - width - 8, center - width / 2));
        var below = rect.top - height - 10 < 84;
        tip.classList.toggle('NB-below', below);
        tip.style.left = left + 'px';
        tip.style.top = (below ? rect.bottom + 10 : rect.top - height - 10) + 'px';
        tip.querySelector('.NB-tip-arrow').style.left = (center - left) + 'px';
    };

    var hide_tip = function () {
        var tip = document.querySelector('.NB-tip');
        if (tip) tip.classList.remove('NB-visible');
    };

    // =================
    // = Events        =
    // =================

    var saved = function () {
        UI.status = 'saved';
        clearTimeout(UI.status_timer);
        UI.status_timer = setTimeout(function () {
            UI.status = null;
            var pill = document.querySelector('.NB-preferences-status');
            if (pill) pill.classList.remove('NB-visible');
        }, 2400);
    };

    var toggle = function (list, id) {
        return _.contains(list, id) ? _.without(list, id) : list.concat([id]);
    };

    // prototype.js: opening folder settings, from wherever, starts them at the top and remembers where they were
    // opened from.
    var open_settings = function (id, from, section) {
        UI.scrolls['drill:' + id] = 0;
        if (section) UI.focus_section = section;
        UI.focus_modal = true;
        goto_screen('folder', { settings: id, from: from, menu: '0', move: '0' });
    };

    // prototype.js: the breadcrumb's "Folders" goes back to the list, and "Back to Coverage" to Coverage. Esc steps up
    // one level: to the tab the settings were opened from, or to the reader when they were opened from it.
    var leave_settings = function (how, to) {
        var id = S.settings;
        if (how == 'back' || S.from == 'folders' || S.from == 'coverage') {
            var target = to || back_target();
            if (target == 'folders') {
                UI.focus_row = id;
                UI.focus_row_scroll = S.from == 'feed' || S.from == 'banner';
            }
            UI.focus_modal = true;
            goto_screen(target);
            return;
        }
        if (S.from == 'banner' && STORIES[id]) {
            goto_screen('stories', { folder: id });
        } else {
            goto_screen(S.from == 'banner' ? 'stories' : 'feeds');
        }
    };

    // prototype.js: inside the Team dialog, its X and a click outside close the whole dialog, and Esc steps back
    // one level first, to the list it came from.
    var close_modal = function (source) {
        if (S.screen == 'feeds' && S.move != '0') {
            S.move = '0';
            UI.move_target = null;
            render();
        } else if (S.screen == 'folder' && source != 'esc') {
            goto_screen(S.from == 'banner' ? 'stories' : (UI.reader_screen || 'feeds'), S.from == 'banner' && STORIES[S.settings] ? { folder: S.settings } : {});
        } else if (S.screen == 'folder') {
            leave_settings('close');
        } else if (S.screen == 'folders' || S.screen == 'coverage') {
            goto_screen(UI.reader_screen || 'feeds');
        }
    };

    var goto_screen = function (screen, extra) {
        S.screen = screen;
        S.tab = '';
        _.extend(S, extra || {});
        UI.picker = null;
        UI.person_picker = null;
        UI.status = null;
        if (screen != 'markread') { UI.marked = false; UI.undone = false; }
        if (screen == 'markread') S.folder = 'cityhall';
        render();
    };

    document.addEventListener('click', function (e) {
        var proto = e.target.closest('[data-proto]');
        if (proto) {
            var key = proto.getAttribute('data-proto');
            var value = proto.getAttribute('data-value');
            if (key == 'screen') {
                goto_screen(value);
                return;
            }
            if (key == 'step') {
                UI.marked = value == 'undo';
                UI.undone = false;
                render();
                return;
            }
            if (key == 'as') {
                S.tab = '';
                if (value == 'member') S.move = '0';
            }
            if (key == 'menu') S.move = '0';
            if (key == 'move') {
                S.menu = '0';
                UI.move_target = null;
            }
            S[key] = value;
            UI.picker = null;
            UI.person_picker = null;
            render();
            return;
        }

        var el = e.target.closest('[data-action]');
        // prototype.js: a click anywhere outside an open feed list menu closes it, as in the reader.
        if (S.screen == 'feeds' && S.menu != '0' && !e.target.closest('.NB-team-proto-menu') && !(el && el.getAttribute('data-action') == 'open-menu') && !e.target.closest('.NB-proto-chrome')) {
            S.menu = '0';
            render();
            return;
        }
        if (!el) return;
        var action = el.getAttribute('data-action');
        var f;
        if (action == 'none') { e.preventDefault(); return; }
        if (action == 'close-modal') { e.preventDefault(); close_modal(); return; }
        if (action == 'open-settings') {
            e.preventDefault();
            open_settings(el.getAttribute('data-folder'), el.getAttribute('data-from'));
            return;
        }
        if (action == 'folder-back') { leave_settings('back', el.getAttribute('data-to')); return; }
        if (action == 'goto') {
            e.preventDefault();
            goto_screen(el.getAttribute('data-screen'));
            return;
        }
        if (action == 'tab') {
            var tab = el.getAttribute('data-tab');
            UI.picker = null;
            UI.person_picker = null;
            if (S.screen == 'folder') S.screen = 'folders';
            if (tab == 'folders' || tab == 'coverage') {
                S.screen = tab;
                S.tab = '';
            } else {
                S.tab = tab;
            }
            render();
            return;
        }
        if (action == 'open-menu') {
            var kind = el.getAttribute('data-menu');
            S.screen = 'feeds';
            S.move = '0';
            S.menu = S.menu == kind ? '0' : kind;
            render();
            return;
        }
        if (action == 'open-move') {
            S.move = el.getAttribute('data-move');
            S.menu = '0';
            UI.move_target = null;
            render();
            return;
        }
        if (action == 'move-target') {
            UI.move_target = el.getAttribute('data-target');
            render();
            return;
        }
        if (action == 'move-close') {
            S.move = '0';
            UI.move_target = null;
            render();
            return;
        }
        if (action == 'open-folder') {
            var id = el.getAttribute('data-folder');
            if (_.contains(['cityhall', 'courts', 'schools', 'transit'], id)) goto_screen('stories', { folder: id });
            return;
        }
        if (action == 'mark-ask') {
            goto_screen('markread', { step: 'confirm' });
            return;
        }
        if (action == 'mark-yes') { UI.marked = true; UI.undone = false; S.step = 'undo'; render(); return; }
        if (action == 'mark-no') { goto_screen('stories', { folder: 'cityhall' }); return; }
        if (action == 'mark-undo') { UI.marked = false; UI.undone = true; S.step = 'confirm'; render(); return; }
        if (action == 'cov-layout') { S.coverage = el.getAttribute('data-layout'); UI.picker = null; UI.person_picker = null; render(); return; }
        if (action == 'grid-page') {
            var scroller = document.querySelector('.NB-team-matrix-scroll');
            if (scroller) scroller.scrollBy({ left: parseInt(el.getAttribute('data-direction'), 10) * GRID_FOLDER_WIDTH * 4, behavior: 'smooth' });
            return;
        }
        if (action == 'cov-view') { S.view = el.getAttribute('data-view'); UI.picker = null; UI.person_picker = null; render(); return; }
        if (action == 'picker') {
            var picker_id = el.getAttribute('data-folder');
            if (el.closest('.NB-team-coverage-needs')) {
                open_settings(picker_id, 'coverage', 'NB-team-folder-assigned-row');
                return;
            }
            if (S.view != 'folder' || S.coverage != 'list') { S.view = 'folder'; S.coverage = 'list'; }
            UI.picker = UI.picker == picker_id ? null : picker_id;
            UI.person_picker = null;
            UI.scroll_to_picker = true;
            UI.animate = !!UI.picker;
            render();
            return;
        }
        if (action == 'person-picker') {
            var person_id = el.getAttribute('data-person');
            UI.person_picker = UI.person_picker == person_id ? null : person_id;
            UI.animate = !!UI.person_picker;
            render();
            return;
        }
        if (action == 'picker-close') { UI.picker = null; UI.person_picker = null; render(); return; }
        if (action == 'toggle-assign') {
            f = folder(el.getAttribute('data-folder'));
            f.assigned = toggle(f.assigned, el.getAttribute('data-person'));
            render();
            return;
        }
        if (action == 'icon') {
            f = folder(S.settings);
            f.icon = el.getAttribute('data-icon');
            saved();
            render();
            return;
        }
    });

    // prototype.js: cards and chips answer on click, the way settings_dialog.js cards do.
    document.addEventListener('click', function (e) {
        var card = e.target.closest('.NB-pref-card');
        if (!card || !card.closest('#simplemodal-container')) return;
        var f = folder(S.settings);
        if (card.hasAttribute('data-mode')) {
            f.mode = card.getAttribute('data-mode');
            saved();
            render();
        } else if (card.hasAttribute('data-gets')) {
            f.gets = card.getAttribute('data-gets') == 'everyone' ? 'everyone' : (f.gets == 'everyone' ? _.pluck(PEOPLE, 'id').slice(0, 3) : f.gets);
            if (f.gets != 'everyone') f.assigned = _.intersection(f.assigned, f.gets);
            saved();
            render();
        } else if (card.hasAttribute('data-role')) {
            saved();
            var parent = card.parentNode;
            _.each(parent.querySelectorAll('.NB-pref-card'), function (other) { other.classList.toggle('NB-active', other == card); });
            render_status_only();
        }
    });

    var render_status_only = function () {
        var pill = document.querySelector('.NB-preferences-status');
        if (!pill) return;
        pill.textContent = 'Saved';
        pill.classList.add('NB-visible', 'NB-saved');
    };

    document.addEventListener('change', function (e) {
        var input = e.target;
        var action = input.getAttribute('data-action');
        if (action == 'assign') {
            var f = folder(input.getAttribute('data-folder') || S.settings);
            f.assigned = toggle(f.assigned, input.getAttribute('data-person'));
            if (S.screen == 'folder') saved();
            render();
        } else if (action == 'gets') {
            var g = folder(S.settings);
            g.gets = toggle(g.gets, input.getAttribute('data-person'));
            g.assigned = _.intersection(g.assigned, g.gets);
            saved();
            render();
        } else if (action == 'flag-days') {
            UI.flag_days = parseInt(input.value, 10);
            render();
        }
    });

    document.addEventListener('mouseover', function (e) {
        var target = e.target.closest('[data-tip]');
        if (target) show_tip(target); else hide_tip();
    });

    document.addEventListener('keydown', function (e) {
        if (S.screen == 'markread' && !UI.marked && !UI.undone && e.keyCode == 13) { UI.marked = true; S.step = 'undo'; render(); }
        if (S.screen == 'markread' && !UI.marked && !UI.undone && e.keyCode == 27) { goto_screen('stories', { folder: 'cityhall' }); }
        if (e.keyCode != 27) return;
        if (S.screen == 'feeds' && S.menu != '0') {
            S.menu = '0';
            render();
            return;
        }
        // prototype.js: Esc does what the dialog's X does. In folder settings that is one step back toward where
        // they were opened from.
        if (document.getElementById('simplemodal-container')) {
            e.preventDefault();
            close_modal('esc');
        }
    });

    // prototype.js: Enter or Space on a focused row or chip that opens something, as a click would.
    document.addEventListener('keydown', function (e) {
        if (e.keyCode != 13 && e.keyCode != 32) return;
        var el = e.target.closest && e.target.closest('[data-action="open-settings"][tabindex], [data-action="tab"]');
        if (!el || el.tagName == 'BUTTON') return;
        e.preventDefault();
        el.click();
    });

    window.addEventListener('hashchange', function () { read_url(); render(); });
    window.addEventListener('resize', function () { render(); });

    read_url();
    if (S.screen == 'markread' && S.step == 'undo') UI.marked = true;
    render();

    // prototype.js: lets the screenshot script reset the demo between captures.
    window.NB_TEAM_PROTO = {
        reset: function () {
            FOLDERS.length = 0;
            _.each(JSON.parse(JSON.stringify(ORIGINAL_FOLDERS)), function (f) { FOLDERS.push(f); });
            UI = { status: null, picker: null, person_picker: null, flag_days: 7, marked: false, scrolls: {} };
            read_url();
            if (S.screen == 'markread' && S.step == 'undo') UI.marked = true;
            render();
        },
        set_ui: function (values) { _.extend(UI, values); render(); }
    };

})();
