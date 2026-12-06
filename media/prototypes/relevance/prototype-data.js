// prototype-data.js: the demo content for the "Sort by relevance" prototype (media/prototypes/relevance).
// Fictional throughout: the port city of Bayport and the team Harbor Dispatch from the team-core prototype.
// The reader here cares about the port, labor and city hall, and not about sports, so the tiers below are
// what a working ranking should produce for them. Nothing here is saved anywhere.
//
// A story's tier is +2 (Highly relevant) to -2 (Not at all relevant). trained marks story level training
// (score 1 green, -1 red) and puts the story at its floor. vote is the reader's own More (1) or Less (-1).
// kin lists the similar stories a press on this story moves, with the direction they go.

window.NB_RELEVANCE_DATA = (function () {

    var TEAM = { name: 'Harbor Dispatch' };

    var PEOPLE = [
        { id: 'maya', role: 'owner' },
        { id: 'devon', role: 'manager' },
        { id: 'priya', role: 'member' },
        { id: 'jordan', role: 'member' },
        { id: 'noor', role: 'member' }
    ];

    // prototype-data.js: who the prototype can be viewed as. casey has Premium Pro and no team. ellis has Premium,
    // so they see the plan mark on Relevance, which comes with Premium Archive and up.
    var VIEWERS = {
        maya: { id: 'maya', label: 'maya, team owner', plan: 'Premium Team', team: true, has_plan: true },
        priya: { id: 'priya', label: 'priya, teammate', plan: 'Premium Team', team: true, has_plan: true },
        casey: { id: 'casey', label: 'casey, Pro', plan: 'Premium Pro', team: false, has_plan: true },
        ellis: { id: 'ellis', label: 'ellis, Premium', plan: 'Premium', team: false, has_plan: false }
    };

    var SITES = {
        council: { title: 'Bayport City Council', letter: 'C', color: '#356A9C' },
        mayor: { title: 'Mayor\'s Office Newsroom', letter: 'M', color: '#6B4C93' },
        ledger: { title: 'The Bayport Ledger: Politics', letter: 'L', color: '#A63A2F' },
        budget: { title: 'Bayport Budget Watch', letter: 'B', color: '#2F7D55' },
        superior: { title: 'Bayport County Superior Court', letter: 'S', color: '#4E5964' },
        appeals: { title: 'State Court of Appeals Opinions', letter: 'A', color: '#7A5B2E' },
        port: { title: 'Port of Bayport News', letter: 'P', color: '#1F6E8C' },
        freight: { title: 'Gulfline Freight Report', letter: 'G', color: '#4B6B2E' },
        tidewater: { title: 'Tidewater Shipping Journal', letter: 'T', color: '#24557A' },
        metro: { title: 'Bayport Metro Service Alerts', letter: 'M', color: '#C0392B' },
        herald: { title: 'The Bayport Herald', letter: 'H', color: '#1D1D1F' },
        tribune: { title: 'Bayport Tribune', letter: 'T', color: '#2A3F5F' },
        harbordaily: { title: 'Harbor Daily News', letter: 'H', color: '#7A2E2E' },
        kbpt: { title: 'KBPT News 7', letter: '7', color: '#1B4F9C' },
        kbay: { title: 'KBAY Radio News', letter: 'K', color: '#C25B12' },
        current: { title: 'The Coastal Current', letter: 'C', color: '#16807A' },
        neighbors: { title: 'Bayport Neighbors', letter: 'N', color: '#5E4B8B' },
        eastside: { title: 'Eastside Gazette', letter: 'E', color: '#4D6B3A' },
        bayweekly: { title: 'Bay Weekly', letter: 'B', color: '#8B5E1F' },
        dockers: { title: 'Bayport Dockers Baseball', letter: 'D', color: '#A3322B' },
        prep: { title: 'Prep Sports Weekly', letter: 'P', color: '#4A6B8A' },
        nieman: { title: 'Nieman Lab', letter: 'N', color: '#A51C30' },
        poynter: { title: 'Poynter', letter: 'P', color: '#D4572A' },
        newsletter: { title: 'Bayport Morning Newsletter', letter: 'B', color: '#B5651D' }
    };

    var TIERS = [
        { value: 2, key: 'p2', label: 'Highly relevant', scale: '+2' },
        { value: 1, key: 'p1', label: 'Likely relevant', scale: '+1' },
        { value: 0, key: 'z0', label: 'Neutral', scale: '0' },
        { value: -1, key: 'n1', label: 'Less relevant', scale: '−1' },
        { value: -2, key: 'n2', label: 'Not at all relevant', scale: '−2' }
    ];

    // prototype-data.js: the reader's private folder "Local news", ranked by their own taste. ts orders stories
    // newest first inside a tier. The first story is the one open in the story pane.
    var LOCAL = [
        { id: 'h1', site: 'harbordaily', tier: 2, ts: 1142, time: '11:42am', author: 'Dana Whitlock', open: true,
            title: 'Port commission approves $48 million crane upgrade at Pier 7',
            preview: 'The four new ship to shore cranes are electric and can reach across the widest container ships now calling at Bayport. Work starts in March.',
            why: ['interest:port', 'saved:port', 'site:harbordaily'], kin: [['l5', 1], ['n7', 1]] },
        { id: 'h2', site: 'herald', tier: 2, ts: 1058, time: '10:58am', author: 'Marcus Bell',
            trained: { type: 'author', value: 'Marcus Bell', score: 1 },
            title: 'Dockworkers Local 52 sets a strike authorization vote for Thursday',
            preview: 'The union says talks over automation at the container terminal have stalled. A yes vote would let leaders call a strike with 72 hours of notice.',
            why: ['trained:tag', 'interest:labor'] },
        { id: 'h3', site: 'tribune', tier: 2, ts: 1020, time: '10:20am', author: 'Ana Whitfield',
            title: 'Council budget hearing: harbor police overtime cut by 6 percent',
            preview: 'The finance chair said the cut would be made up by moving two officers from the marine unit to day shifts. The full council votes December 9.',
            why: ['interest:cityhall', 'site:tribune'] },
        { id: 'h4', site: 'current', tier: 2, ts: 905, time: '9:05am', author: 'Priscilla Okafor', read: true,
            title: 'Inside the night shift at Bayport\'s container terminal',
            preview: 'From 11pm to 7am, about 300 people move 4,000 boxes off three ships. We spent a night with the crane operators, lashers and truck dispatchers.',
            why: ['saved:port', 'interest:labor'] },
        { id: 'h5', site: 'kbpt', tier: 2, ts: 831, time: '8:31am', author: 'KBPT Newsroom', vote: 1,
            title: 'Mayor\'s housing plan clears its first committee vote',
            preview: 'The plan would let duplexes and small apartment buildings go up on any lot within half a mile of a rail station.',
            why: ['vote:more', 'interest:cityhall'] },
        { id: 'h6', site: 'harbordaily', tier: 2, ts: -460, time: 'Yesterday 6:40pm', author: 'Dana Whitlock',
            title: 'Tidewater shipping line adds a weekly route to Busan',
            preview: 'The new service starts in February and brings Bayport its first direct call from South Korea since 2019.',
            why: ['interest:port', 'site:harbordaily'] },

        { id: 'l1', site: 'tribune', tier: 1, ts: 1115, time: '11:15am', author: 'Leo Marsh',
            title: 'Rail authority picks a contractor for the freight bypass around downtown',
            preview: 'The $310 million bypass would take most freight trains off the Front Street tracks by 2029. The board votes on the contract next week.',
            why: ['interest:port', 'similar:h6'], kin: [['l2', 1], ['n7', 1], ['l6', 1], ['l6', -1]] },
        { id: 'l2', site: 'neighbors', tier: 1, ts: 1002, time: '10:02am', author: 'Bayport Neighbors',
            title: 'Eastside residents push back on a new truck route near Pier 9',
            preview: 'About 80 people came to a meeting at the Eastside library. Most asked for the route to use Industrial Way instead of Harbor Avenue.',
            why: ['interest:port'] },
        { id: 'l3', site: 'kbay', tier: 1, ts: 940, time: '9:40am', author: 'Keisha Grant', read: true,
            title: 'Labor council endorses two candidates for the port commission',
            preview: 'Both candidates have pledged to require a labor agreement on any new terminal project.',
            why: ['interest:labor'] },
        { id: 'l4', site: 'herald', tier: 1, ts: 812, time: '8:12am', author: 'Marcus Bell',
            title: 'Water rates would rise 9 percent under the utility\'s proposal',
            preview: 'The increase would pay for replacing 40 miles of pipe laid before 1950. Hearings start in January.',
            why: ['interest:cityhall', 'site:herald'] },
        { id: 'l5', site: 'current', tier: 1, ts: -520, time: 'Yesterday 5:20pm', author: 'Priscilla Okafor',
            title: 'Who owns the cannery piers? A short history of the waterfront',
            preview: 'Three families, a railroad and the port authority have traded the old cannery piers for 120 years. Here is how the land got to the rezoning fight.',
            why: ['saved:port', 'site:current'] },
        { id: 'l6', site: 'eastside', tier: 1, ts: -310, time: 'Yesterday 3:10pm', author: 'Eastside Gazette',
            title: 'Planning board hears a plan for 300 homes on the old rail yard',
            preview: 'The developer would set aside 60 of the homes for families earning less than the area median.',
            why: ['interest:cityhall'] },
        { id: 'l7', site: 'kbpt', tier: 1, ts: -145, time: 'Yesterday 1:45pm', author: 'KBPT Newsroom',
            title: 'Bus drivers and the city reach a tentative contract',
            preview: 'Drivers would get raises of 5 percent in the first year and a new rule limiting split shifts.',
            why: ['interest:labor'] },

        { id: 'n1', site: 'kbpt', tier: 0, ts: 1130, time: '11:30am', author: 'KBPT Weather',
            title: 'Rain returns Wednesday after the driest November in a decade',
            preview: 'Up to an inch is possible in the hills. The weekend looks dry again.',
            why: ['neutral'] },
        { id: 'n2', site: 'neighbors', tier: 0, ts: 1045, time: '10:45am', author: 'Bayport Neighbors',
            title: 'Library extends weekend hours at three branches',
            preview: 'Eastside, Harbor Plaza and Marsh Creek branches will stay open until 8pm on Saturdays starting in January.',
            why: ['neutral'] },
        { id: 'n3', site: 'herald', tier: 0, ts: 955, time: '9:55am', author: 'Ruth Calder', read: true,
            title: 'Police identify a suspect in the Harbor Street break ins',
            preview: 'Detectives say the same person broke into six shops between November 10 and November 26.',
            why: ['neutral'] },
        { id: 'n4', site: 'eastside', tier: 0, ts: 910, time: '9:10am', author: 'Eastside Gazette',
            title: 'Holiday tree lighting moves to Civic Plaza this year',
            preview: 'The ceremony is December 6 at 5pm. Harbor Street will close between 4th and 7th from 3pm.',
            why: ['neutral'] },
        { id: 'n5', site: 'kbay', tier: 0, ts: -430, time: 'Yesterday 4:30pm', author: 'Keisha Grant',
            title: 'Marathon closes Bayshore Drive on Sunday morning: what to know',
            preview: 'The drive closes from 6am to 1pm. Buses on the 4 and 12 lines will detour.',
            why: ['neutral'] },
        { id: 'n6', site: 'bayweekly', tier: 0, ts: -215, time: 'Yesterday 2:15pm', author: 'Bay Weekly',
            title: 'A new ramen shop opens on Front Street',
            preview: 'The owners ran a food truck at the farmers market for six years before signing the lease.',
            why: ['neutral'] },
        { id: 'n7', site: 'harbordaily', tier: 0, ts: -105, time: 'Yesterday 11:05am', author: 'Harbor Daily News',
            title: 'Ferry to Gull Island adds a winter schedule',
            preview: 'Boats will leave every 90 minutes on weekdays from December 15 through March.',
            why: ['neutral'] },

        { id: 's1', site: 'bayweekly', tier: -1, ts: 1100, time: '11:00am', author: 'Bay Weekly',
            title: 'Ten gift ideas from Bayport makers',
            preview: 'Hand thrown mugs, a hot sauce from the Eastside and a calendar of the harbor\'s lighthouses.',
            why: ['similar_less:s9'], kin: [['s5', -1], ['n6', -1]] },
        { id: 's2', site: 'herald', tier: -1, ts: 1010, time: '10:10am', author: 'Ines Duarte',
            title: 'Restaurant week returns with 40 places taking part',
            preview: 'Three course dinners are $45 from January 12 to 25. New this year: a lunch menu for $25.',
            why: ['similar_less:s9'] },
        { id: 's3', site: 'kbpt', tier: -1, ts: 850, time: '8:50am', author: 'KBPT Newsroom',
            title: 'Celebrity chef will open a steakhouse at the old ferry building',
            preview: 'The restaurant would take the second floor of the building, which has been empty since 2021.',
            why: ['site_low:kbpt'] },
        { id: 's4', site: 'neighbors', tier: -1, ts: -730, time: 'Yesterday 7:30pm', author: 'Bayport Neighbors',
            title: 'Five homes for sale under $600,000 this week',
            preview: 'A two bedroom bungalow in Marsh Creek and a condo with a view of the harbor lead the list.',
            why: ['similar_less:s9'] },
        { id: 's5', site: 'bayweekly', tier: -1, ts: -20, time: 'Yesterday 12:20pm', author: 'Bay Weekly',
            title: 'Weekend picks: a cider festival and a choir in the old church',
            preview: 'Plus a night market at Harbor Plaza and the last outdoor movie of the year.',
            why: ['similar_less:s9'] },

        { id: 'x1', site: 'dockers', tier: -2, ts: 1120, time: '11:20am', author: 'Dockers Media',
            trained: { type: 'tag', value: 'Baseball', score: -1 },
            title: 'Dockers sign closer Rafael Ortiz to a two year deal',
            preview: 'Ortiz saved 31 games last season and will make $9 million a year.',
            why: ['trained:tag'] },
        { id: 'x2', site: 'prep', tier: -2, ts: 1030, time: '10:30am', author: 'Prep Sports Weekly',
            trained: { type: 'site', value: 'Prep Sports Weekly', score: -1 },
            title: 'Top 25 preseason poll: Bayport High starts at No. 4',
            preview: 'The Mariners return four starters from last year\'s semifinal team.',
            why: ['trained:site'] },
        { id: 'x3', site: 'herald', tier: -2, ts: 915, time: '9:15am', author: 'Mike Torres',
            trained: { type: 'author', value: 'Mike Torres', score: -1 },
            title: 'Dockers fall to Sacramento in 11 innings',
            preview: 'A two out double in the 11th ended a game that lasted four hours and twelve minutes.',
            why: ['trained:author'] },
        { id: 'x4', site: 'kbay', tier: -2, ts: -800, time: 'Yesterday 8:00pm', author: 'KBAY Sports', vote: -1,
            title: 'Fantasy football: week 13 waiver wire',
            preview: 'Three running backs worth a pickup before Sunday, and one to drop now.',
            why: ['vote:less'] },
        { id: 'x5', site: 'bayweekly', tier: -2, ts: -900, time: 'Yesterday 9:00am', author: 'Bay Weekly',
            title: 'Your horoscope for the week of December 1',
            preview: 'Sagittarius: a long trip comes into focus. Capricorn: say yes to the invitation.',
            why: ['site_low:bayweekly', 'similar_less:x4'] }
    ];

    // prototype-data.js: City Hall, the team folder from the team-core prototype, ranked by the team's taste.
    var CITYHALL = [
        { id: 'c1', site: 'ledger', tier: 2, ts: 1014, time: '10:14am', author: 'Ana Whitfield',
            title: 'Council delays waterfront rezoning vote after a four hour hearing',
            preview: 'More than 120 residents signed up to speak, most of them against the plan to allow towers of up to 14 stories along the old cannery piers.',
            why: ['team_vote:devon', 'team_interest:waterfront'] },
        { id: 'c2', site: 'council', tier: 2, ts: 855, time: '8:55am', author: 'City Clerk', saved_by: 'priya',
            title: 'Agenda: Finance Committee, Tuesday 2pm, includes $14 million stormwater bond',
            preview: 'Item 6 asks the committee to send the bond to the full council without a recommendation. Public comment opens at 1:30pm.',
            why: ['team_saved:priya', 'team_interest:budget'] },
        { id: 'c3', site: 'ledger', tier: 2, ts: -612, time: 'Yesterday 6:12pm', author: 'Ana Whitfield',
            trained: { type: 'title', value: 'ethics', score: 1, by: 'maya' },
            title: 'Councilmember Ortiz files ethics complaint over towing contract award',
            preview: 'The complaint says the procurement office scored a bid from a donor\'s company higher after the deadline had passed.',
            why: ['team_trained:maya'] },
        { id: 'c4', site: 'budget', tier: 1, ts: 802, time: '8:02am', author: 'Luis Ortega', read_by: 'maya',
            title: 'Fire department overtime is up 31 percent this year, records show',
            preview: 'Overtime topped $9.2 million through October, driven by 41 vacant firefighter positions and a busy wildfire season.',
            why: ['team_interest:budget'] },
        { id: 'c5', site: 'mayor', tier: 1, ts: 930, time: '9:30am', author: 'Press Office', read_by: 'devon', open: true,
            title: 'Mayor names interim parks director as national search drags on',
            preview: 'Rosa Delgado, deputy director since 2019, will lead the department while the city finishes interviews with three finalists.',
            why: ['team_site:mayor'] },
        { id: 'c6', site: 'budget', tier: 1, ts: 745, time: '7:45am', author: 'Luis Ortega',
            title: 'Budget office projects a $22 million shortfall for next year',
            preview: 'Pension costs and slower sales tax growth account for most of the gap, according to the five year forecast.',
            why: ['team_interest:budget'] },
        { id: 'c7', site: 'mayor', tier: 0, ts: -430, time: 'Yesterday 4:30pm', author: 'Press Office', read_by: 'priya',
            title: 'City launches 311 text line in Spanish and Vietnamese',
            preview: 'Residents can now text 311 for potholes, missed trash pickups and streetlight outages in three languages.',
            why: ['neutral'] },
        { id: 'c8', site: 'council', tier: 0, ts: -305, time: 'Yesterday 3:05pm', author: 'City Clerk',
            title: 'Minutes posted: Land Use Committee, November 24',
            preview: 'The committee voted 4 to 1 to advance the accessory dwelling unit ordinance with amendments on parking.',
            why: ['neutral'] },
        { id: 'c9', site: 'council', tier: 0, ts: -110, time: 'Yesterday 11:10am', author: 'City Clerk',
            title: 'Clerk posts the 2027 council meeting calendar',
            preview: 'The council will skip its second meeting in August and both meetings the week of Thanksgiving.',
            why: ['neutral'] },
        { id: 'c10', site: 'mayor', tier: -1, ts: 720, time: '7:20am', author: 'Press Office',
            title: 'Council proclamation honors Bayport High robotics team',
            preview: 'The team won the state championship with a robot that sorts recycling.',
            why: ['team_less:noor'] },
        { id: 'c11', site: 'council', tier: -1, ts: -820, time: 'Yesterday 8:20pm', author: 'City Clerk',
            title: 'City hall elevator repairs close the east entrance until Friday',
            preview: 'Visitors should use the Civic Plaza entrance. The council chamber is not affected.',
            why: ['team_less:noor'] },
        { id: 'c12', site: 'mayor', tier: -2, ts: 650, time: '6:50am', author: 'Press Office',
            trained: { type: 'tag', value: 'Sports', score: -1, by: 'jordan' },
            title: 'Mayor throws the first pitch at the Dockers home opener',
            preview: 'Vance, a lifelong fan, said she has been practicing in the City Hall courtyard.',
            why: ['team_trained:jordan'] }
    ];

    // prototype-data.js: All Site Stories mixes the reader's own sites, ranked by their taste, with team sites,
    // ranked by the team's. team marks a story on a team site.
    var RIVER = [
        { ref: 'h1' }, { ref: 'c1', team: true }, { ref: 'h2' }, { ref: 'c2', team: true }, { ref: 'h3' },
        { ref: 'l1' }, { ref: 'c4', team: true }, { ref: 'r1', team: true }, { ref: 'l2' }, { ref: 'l4' },
        { ref: 'n1' }, { ref: 'c7', team: true }, { ref: 'n2' }, { ref: 'n4' },
        { ref: 's1' }, { ref: 'c10', team: true }, { ref: 's2' },
        { ref: 'x1' }, { ref: 'c12', team: true }, { ref: 'x3' }
    ];
    var RIVER_EXTRA = [
        { id: 'r1', site: 'appeals', tier: 1, ts: 841, time: '8:41am', author: 'Opinions Desk', team: true, folder: 'Courts',
            title: 'Appeals court revives neighbors\' lawsuit over port expansion noise',
            preview: 'The panel ruled 2 to 1 that the trial court should have let residents amend their nuisance claims.',
            why: ['team_interest:waterfront'] }
    ];

    // prototype-data.js: the open story's text in the story pane.
    var BODY = {
        h1: [
            'The Port of Bayport\'s commission voted 4 to 1 on Monday to spend $48 million on four electric ship to shore cranes for Pier 7, the port\'s busiest container berth.',
            'The new cranes can reach across ships 24 containers wide, the size now calling at Bayport two or three times a month. The current cranes, installed in 1998, top out at 18.',
            'Commissioner Ruth Abara cast the only no vote. She said the port should first settle its contract talks with Dockworkers Local 52, whose members operate the cranes.'
        ],
        c5: [
            'Mayor Teresa Vance on Monday named Rosa Delgado, a deputy director of the Parks and Recreation Department since 2019, to lead the department while the city finishes a national search that began in July.',
            'The search committee has interviewed three finalists, according to the mayor\'s office, and expects to send a recommendation to the mayor in January.'
        ]
    };

    // prototype-data.js: what relevance has learned, for the learned dialog and the Why popover. Interests come
    // from AI reading the reader's saves, shares and presses; manual ones were added or edited by hand.
    var INTERESTS = {
        yours: [
            { id: 'port', label: 'Port and shipping', criterion: 'Stories about the port, shipping lines, cargo terminals and the people who work there',
                direction: 1, strength: 3, evidence: { saves: 4, presses: 3, stories: ['Inside the night shift at Bayport\'s container terminal', 'Port commission approves $48 million crane upgrade at Pier 7', 'Who owns the cannery piers? A short history of the waterfront'] } },
            { id: 'labor', label: 'Labor and unions', criterion: 'Stories about unions, contracts, strikes and working conditions in Bayport',
                direction: 1, strength: 2, evidence: { saves: 2, presses: 2, stories: ['Dockworkers Local 52 sets a strike authorization vote for Thursday', 'Bus drivers and the city reach a tentative contract'] } },
            { id: 'cityhall', label: 'City Hall budget and votes', criterion: 'Stories about the city council, the mayor, budgets and council votes',
                direction: 1, strength: 2, manual: true, evidence: { saves: 3, presses: 1, stories: ['Council budget hearing: harbor police overtime cut by 6 percent'] } },
            { id: 'lifestyle', label: 'Shopping and dining guides', criterion: 'Gift guides, restaurant roundups, weekend picks and real estate listings',
                direction: -1, strength: 2, evidence: { saves: 0, presses: 2, stories: ['Gift guide: 12 stocking stuffers under $20', 'Brunch spots worth the wait'] } },
            { id: 'weather', label: 'Weather alerts', criterion: 'Forecasts and storm warnings for the Bayport area',
                direction: 1, strength: 1, tentative: true, evidence: { saves: 0, presses: 1, stories: ['Storm warning: high surf at the harbor mouth Friday'] } }
        ],
        team: [
            { id: 'waterfront', label: 'Waterfront rezoning', criterion: 'Stories about rezoning, towers and development on the cannery piers and the waterfront',
                direction: 1, strength: 3, added_by: 'devon', manual: true, evidence: { saves: 3, presses: 4, stories: ['Planning commission sends cannery pier towers to council', 'Council delays waterfront rezoning vote after a four hour hearing'] } },
            { id: 'budget', label: 'City budget and spending', criterion: 'Stories about the city budget, overtime, bonds and shortfalls',
                direction: 1, strength: 2, added_by: null, evidence: { saves: 5, presses: 2, stories: ['Agenda: Finance Committee, Tuesday 2pm, includes $14 million stormwater bond'] } },
            { id: 'ceremonial', label: 'Proclamations and ceremonies', criterion: 'Ceremonial council items, proclamations, awards and photo opportunities',
                direction: -1, strength: 2, added_by: 'noor', evidence: { saves: 0, presses: 3, stories: ['Council proclamation honors Bayport High robotics team'] } }
        ]
    };

    // prototype-data.js: every More and Less press, newest first. expired stories are gone from the feeds but
    // can still be switched or cleared (the vote keeps a snapshot of the story).
    var VOTES = {
        yours: [
            { title: 'Mayor\'s housing plan clears its first committee vote', site: 'kbpt', value: 1, when: 'Today 8:40am' },
            { title: 'Fantasy football: week 13 waiver wire', site: 'kbay', value: -1, when: 'Yesterday 8:15pm' },
            { title: 'Port commission delays vote on the Pier 7 lease', site: 'harbordaily', value: 1, when: 'Yesterday 9:02am' },
            { title: 'Gift guide: 12 stocking stuffers under $20', site: 'bayweekly', value: -1, when: 'November 28', expired: true },
            { title: 'Teamsters picket outside the Gulfline warehouse', site: 'herald', value: 1, when: 'November 27' },
            { title: 'Brunch spots worth the wait', site: 'neighbors', value: -1, when: 'November 24', expired: true },
            { title: 'Storm warning: high surf at the harbor mouth Friday', site: 'kbpt', value: 1, when: 'November 21', expired: true }
        ],
        team: [
            { title: 'Planning commission sends cannery pier towers to council', site: 'ledger', value: 1, when: 'Today 9:12am', by: 'devon' },
            { title: 'Council proclamation honors the harbor\'s oldest tugboat captain', site: 'mayor', value: -1, when: 'Yesterday 4:10pm', by: 'noor' },
            { title: 'Stormwater bond: what $14 million buys', site: 'budget', value: 1, when: 'Yesterday 10:30am', by: 'priya' },
            { title: 'Parking garage rates: holiday validation schedule', site: 'council', value: -1, when: 'November 26', by: 'maya', expired: true }
        ]
    };

    // prototype-data.js: sites relevance ranks up or down from reading habits over the last 30 days.
    var SITE_HABITS = {
        yours: {
            up: [
                { site: 'harbordaily', reason: 'You read 82% of its stories and saved 4', weight: 0.9 },
                { site: 'tribune', reason: 'You read 64% of its stories', weight: 0.6 },
                { site: 'current', reason: 'Notifications are on, and you read the long ones to the end', weight: 0.55 }
            ],
            down: [
                { site: 'bayweekly', reason: 'You read 4% of its stories', weight: -0.6 },
                { site: 'kbpt', reason: 'You skip most of its stories', weight: -0.3 },
                { site: 'prep', reason: 'You trained this site as a dislike', weight: -0.6, trained: true }
            ]
        },
        team: {
            up: [
                { site: 'ledger', reason: 'The team reads 77% of its stories', weight: 0.8 },
                { site: 'budget', reason: 'Notifications are on for the team', weight: 0.6 }
            ],
            down: [
                { site: 'mayor', reason: 'The team reads 21% of its stories', weight: -0.35 }
            ]
        }
    };

    // prototype-data.js: "What you taught", each person's own contributions besides presses: saves and shares, and
    // stories they opened with how long they read. On a team, teammates only ever see the team's totals of these.
    var TAUGHT = {
        yours: {
            saves: [
                { id: 't1', title: 'Inside the night shift at Bayport\'s container terminal', site: 'current', kind: 'Saved', when: 'Today 9:20am' },
                { id: 't2', title: 'Teamsters picket outside the Gulfline warehouse', site: 'herald', kind: 'Shared', when: 'November 27' },
                { id: 't3', title: 'Port commission delays vote on the Pier 7 lease', site: 'harbordaily', kind: 'Saved', when: 'November 26' }
            ],
            opened: [
                { id: 't4', title: 'Port commission approves $48 million crane upgrade at Pier 7', site: 'harbordaily', seconds: 194, when: 'Today 11:50am' },
                { id: 't5', title: 'Police identify a suspect in the Harbor Street break ins', site: 'herald', seconds: 6, when: 'Today 9:58am' },
                { id: 't6', title: 'Labor council endorses two candidates for the port commission', site: 'kbay', seconds: 71, when: 'Today 9:44am' },
                { id: 't7', title: 'Mayor\'s housing plan clears its first committee vote', site: 'kbpt', seconds: 48, when: 'Today 8:39am' }
            ],
            opened_total: 86
        },
        team: {
            totals: { read: 412, saves: 38, presses: 21 },
            maya: {
                saves: [{ id: 'u1', title: 'Councilmember Ortiz files ethics complaint over towing contract award', site: 'ledger', kind: 'Saved', when: 'Yesterday 6:30pm' }],
                opened: [
                    { id: 'u2', title: 'Council delays waterfront rezoning vote after a four hour hearing', site: 'ledger', seconds: 142, when: 'Today 10:20am' },
                    { id: 'u3', title: 'Fire department overtime is up 31 percent this year, records show', site: 'budget', seconds: 63, when: 'Today 8:40am' }
                ],
                opened_total: 57
            },
            priya: {
                saves: [{ id: 'u4', title: 'Agenda: Finance Committee, Tuesday 2pm, includes $14 million stormwater bond', site: 'council', kind: 'Saved', when: 'Today 9:01am' }],
                opened: [{ id: 'u5', title: 'City launches 311 text line in Spanish and Vietnamese', site: 'mayor', seconds: 35, when: 'Yesterday 5:02pm' }],
                opened_total: 31
            }
        }
    };

    return {
        TEAM: TEAM, PEOPLE: PEOPLE, VIEWERS: VIEWERS, SITES: SITES, TIERS: TIERS,
        LOCAL: LOCAL, CITYHALL: CITYHALL, RIVER: RIVER, RIVER_EXTRA: RIVER_EXTRA, BODY: BODY,
        INTERESTS: INTERESTS, VOTES: VOTES, SITE_HABITS: SITE_HABITS, TAUGHT: TAUGHT
    };
})();
