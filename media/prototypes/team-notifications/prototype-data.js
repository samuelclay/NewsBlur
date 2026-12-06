// prototype-data.js: the demo content of the team notifications prototype (media/prototypes/team-notifications).
// The fictional port city of Bayport and its newsroom team, Harbor Dispatch, as in the team-core and relevance
// prototypes, so no real outlet is credited with made up headlines. Nothing here is read from or sent to a server.

window.NEWSBLUR = window.NEWSBLUR || {};

window.NB_NOTIFY_DATA = (function () {

    // prototype-data.js: the same hue the team dialog gives each username (reader_team.js make_face).
    var hue = function (username) {
        return _.reduce(username.split(''), function (sum, letter) {
            return (sum * 31 + letter.charCodeAt(0)) % 360;
        }, 0);
    };

    var TEAM = { name: 'Harbor Dispatch' };

    var PEOPLE = _.map([
        { id: 'maya', role: 'owner', email: 'maya@harbordispatch.example' },
        { id: 'devon', role: 'manager', email: 'devon@harbordispatch.example' },
        { id: 'priya', role: 'member', email: 'priya@harbordispatch.example' },
        { id: 'jordan', role: 'member', email: 'jordan@harbordispatch.example' },
        { id: 'noor', role: 'member', email: 'noor@harbordispatch.example' }
    ], function (p) { return _.extend(p, { name: p.id, hue: hue(p.id) }); });

    // prototype-data.js: who the top bar can view the prototype as. casey has Premium Pro and no team.
    var VIEWERS = {
        maya: { id: 'maya', label: 'maya, owner', role: 'owner', team: true },
        devon: { id: 'devon', label: 'devon, manager', role: 'manager', team: true },
        priya: { id: 'priya', label: 'priya, member', role: 'member', team: true },
        casey: { id: 'casey', label: 'casey, no team', role: null, team: false, hue: hue('casey') }
    };

    var SITES = {
        council: { title: 'Bayport City Council', letter: 'C', color: '#356A9C', per_day: 3 },
        mayor: { title: 'Mayor\'s Office Newsroom', letter: 'M', color: '#6B4C93', per_day: 2 },
        ledger: { title: 'The Bayport Ledger: Politics', letter: 'L', color: '#A63A2F', per_day: 7 },
        budget: { title: 'Bayport Budget Watch', letter: 'B', color: '#2F7D55', per_day: 1 },
        superior: { title: 'Bayport County Superior Court', letter: 'S', color: '#4E5964', per_day: 5 },
        appeals: { title: 'State Court of Appeals Opinions', letter: 'A', color: '#7A5B2E', per_day: 3 },
        courthouse: { title: 'Courthouse Wire West', letter: 'W', color: '#2E6F7A', per_day: 8 },
        defender: { title: 'Public Defender Notes', letter: 'P', color: '#8A4A6B', per_day: 1 },
        port: { title: 'Port of Bayport News', letter: 'P', color: '#1F6E8C', per_day: 1 },
        freight: { title: 'Gulfline Freight Report', letter: 'G', color: '#4B6B2E', per_day: 4 },
        tidewater: { title: 'Tidewater Shipping Journal', letter: 'T', color: '#24557A', per_day: 6 },
        dock: { title: 'Dockworkers Local 52', letter: 'D', color: '#9C4A23', per_day: 1 },
        laborcouncil: { title: 'Bayport Labor Council', letter: 'L', color: '#6E3B3B', per_day: 1 },
        metro: { title: 'Bayport Metro Service Alerts', letter: 'M', color: '#C0392B', per_day: 9, liked: true },
        riders: { title: 'Transit Riders Union', letter: 'T', color: '#2D7A4B', per_day: 1 },
        rail: { title: 'Regional Rail Authority', letter: 'R', color: '#5B4C9A', per_day: 1 },
        usd: { title: 'Bayport Unified School District', letter: 'U', color: '#2F5D8A', per_day: 2 },
        chalk: { title: 'Chalkboard Bayport', letter: 'C', color: '#3E7C59', per_day: 2 },
        parents: { title: 'Parents for Bayport Schools', letter: 'P', color: '#A0612C', per_day: 1 },
        herald: { title: 'The Bayport Herald', letter: 'H', color: '#1D1D1F', per_day: 17 },
        kbpt: { title: 'KBPT News 7', letter: '7', color: '#1B4F9C', per_day: 12 },
        current: { title: 'The Coastal Current', letter: 'C', color: '#16807A', per_day: 4 },
        poynter: { title: 'Poynter', letter: 'P', color: '#D4572A', per_day: 4 },
        nieman: { title: 'Nieman Lab', letter: 'N', color: '#A51C30', per_day: 3 }
    };

    // prototype-data.js: the team's folders in tree order, as in team-core. Competitors goes to three teammates.
    var FOLDERS = [
        { id: 'cityhall', name: 'City Hall', sites: ['council', 'mayor', 'ledger', 'budget'], gets: 'everyone', assigned: ['maya', 'devon'], unread: 23 },
        { id: 'courts', name: 'Courts', sites: ['superior', 'appeals', 'courthouse', 'defender'], gets: 'everyone', assigned: ['priya'], unread: 41 },
        { id: 'port', name: 'Port and Shipping', sites: ['port', 'freight', 'tidewater'], gets: 'everyone', assigned: ['jordan'], unread: 17 },
        { id: 'labor', parent: 'port', name: 'Labor', sites: ['dock', 'laborcouncil'], gets: 'everyone', assigned: [], unread: 9 },
        { id: 'transit', name: 'Transit', sites: ['metro', 'riders', 'rail'], gets: 'everyone', assigned: ['noor'], unread: 38 },
        { id: 'schools', name: 'Schools', sites: ['usd', 'chalk', 'parents'], gets: 'everyone', assigned: ['noor'], unread: 14 },
        { id: 'competitors', name: 'Competitors', sites: ['herald', 'kbpt', 'current', 'courthouse'], gets: ['maya', 'devon', 'jordan'], assigned: ['devon'], unread: 20 }
    ];

    var PRIVATE_FOLDERS = [
        { id: 'reading', name: 'Reading', feeds: [['poynter', 6], ['nieman', 3]] }
    ];

    // prototype-data.js: the team's rules. trigger is off, every or focus (the design's 3.1: "matches team
    // training" is Focus under the team's training). channels are what the rule names; posts are outside channels.
    var RULES = [
        { id: 'r-cityhall', place: 'cityhall', trigger: 'every', audience: 'everyone', chosen: [],
            phone: true, browser: true, email: false, required: false, frequency: '', posts: ['slack-cityhall'],
            set_by: 'maya', set_when: 'November 28', changed_by: null },
        { id: 'r-courts', place: 'courts', trigger: 'focus', audience: 'everyone', chosen: [],
            phone: true, browser: true, email: true, required: true, frequency: 'hour_1', posts: ['slack-courts'],
            set_by: 'devon', set_when: 'November 28', required_by: 'devon', required_when: 'November 28',
            changed_by: 'priya', changed_when: 'today at 9:14 AM', changed_what: 'set How often to Every hour' },
        { id: 'r-wire', place: 'site:courthouse', in_folder: 'courts', trigger: 'off', audience: 'everyone', chosen: [],
            phone: true, browser: true, email: true, required: false, frequency: '', posts: [],
            set_by: 'noor', set_when: 'November 29', changed_by: null },
        { id: 'r-port', place: 'port', trigger: 'every', audience: 'assigned', chosen: [],
            phone: true, browser: false, email: true, required: false, frequency: '', posts: ['slack-port'],
            set_by: 'jordan', set_when: 'November 28', changed_by: null },
        { id: 'r-transit', place: 'transit', trigger: 'focus', audience: 'chosen', chosen: ['noor', 'priya'],
            phone: true, browser: false, email: false, required: false, frequency: 'hour_1', posts: ['webhook-desk'],
            set_by: 'noor', set_when: 'November 29', changed_by: null },
        // prototype-data.js: a rule that only posts to a channel, as "Which folders post here?" makes one for a folder
        // with no rule. Removing #cityhall-alerts takes it too (design 6.0).
        { id: 'r-competitors', place: 'competitors', trigger: 'every', audience: 'everyone', chosen: [],
            phone: false, browser: false, email: false, required: false, frequency: '', posts: ['slack-cityhall'],
            set_by: 'devon', set_when: 'November 29', changed_by: null }
    ];

    // prototype-data.js: what each teammate chose on optional rules (TeamNotificationChoice): the whole rule off, or
    // channels dropped.
    var CHOICES = {
        'priya:r-cityhall': { off: false, browser: true },
        'jordan:r-cityhall': { off: true }
    };

    // prototype-data.js: "How often" (decision 13), the product's own words and sentences
    // (media/js/newsblur/views/feed_notification_view.js frequency_options and frequency_note). '' is Immediately.
    var FREQUENCIES = [
        ['', 'Immediately'],
        ['hour_1', 'Every hour'],
        ['hour_6', 'Every 6 hours'],
        ['hour_12', 'Every 12 hours'],
        ['hour_24', 'Every day']
    ];
    var FREQUENCY_NOTES = {
        hour_1: 'The first new story arrives at once, then one summary an hour.',
        hour_6: 'The first new story arrives at once, then one summary every 6 hours.',
        hour_12: 'The first new story arrives at once, then one summary every 12 hours.',
        hour_24: 'The first new story arrives at once, then one summary a day.'
    };

    // prototype-data.js: each teammate's devices and email, and how the checkup judges them (decisions 23 to 25). A
    // device works when its push service took the last notification sent to it, or a test was confirmed on it; a
    // report older than 14 days reads as unknown; email bounces aren't read, so email is working unless the address is
    // missing or the day's emails are used up. state: good (working), wait (set up, nothing sent or confirmed lately),
    // bad (won't arrive), never (never turned on in a browser), none (nothing at all). platform, reported and received
    // are for the owner and managers (decision 20).
    var DEVICES = {
        maya: {
            phone: [{ name: 'iPhone', platform: 'iOS', detail: 'NewsBlur 17.3', state: 'good', reason: 'Apple took the last notification for maya\'s iPhone 2 days ago.', short: 'Sent 2 days ago', reported: 'today at 7:58 AM', received: '2 days ago' }],
            browser: [{ name: 'Chrome on Mac', platform: 'Web', state: 'good', reason: 'Chrome took the last notification for maya\'s Mac today at 8:02 AM.', short: 'Sent today', reported: 'today at 8:02 AM', received: 'today at 8:02 AM' }],
            email: { state: 'good', reason: 'Notification emails go to maya@harbordispatch.example.', short: 'Working' }
        },
        devon: {
            phone: [{ name: 'Pixel 8', platform: 'Android', detail: 'NewsBlur 14.2', state: 'good', reason: 'A test was confirmed on devon\'s Pixel 8 yesterday.', short: 'Test confirmed yesterday', reported: 'yesterday at 6:10 PM', received: 'yesterday at 6:09 PM' }],
            browser: [{ name: 'Firefox on Windows', platform: 'Web', state: 'never', reason: 'devon hasn\'t turned on notifications in a browser yet. NewsBlur asks only after a click, so Firefox on Windows has never been asked.', short: 'Never asked', reported: 'today at 9:30 AM', received: 'never' }],
            email: { state: 'good', reason: 'Notification emails go to devon@harbordispatch.example.', short: 'Working' }
        },
        priya: {
            phone: [{ name: 'iPhone', platform: 'iOS', detail: 'NewsBlur 17.3', state: 'bad', reason: 'Notifications are off for NewsBlur in this iPhone\'s settings.', short: 'Off in iPhone settings', reported: 'today at 9:12 AM', received: 'November 27' }],
            browser: [{ name: 'Chrome on Mac', platform: 'Web', state: 'good', reason: 'Chrome took the last notification for priya\'s Mac 3 hours ago.', short: 'Sent 3 hours ago', dropped: ['r-cityhall'], reported: 'today at 9:14 AM', received: 'today at 7:40 AM' }],
            email: { state: 'good', reason: 'Notification emails go to priya@harbordispatch.example.', short: 'Working' }
        },
        jordan: {
            phone: [{ name: 'Galaxy S22', platform: 'Android', detail: 'NewsBlur 14.2', state: 'bad', reason: 'Notifications are off for NewsBlur in this Galaxy S22\'s Android settings.', short: 'Off in Android settings', reported: 'yesterday at 5:20 PM', received: 'November 25' }],
            browser: [{ name: 'Safari on Mac', platform: 'Web', state: 'bad', reason: 'Blocked in Safari on jordan\'s Mac.', short: 'Blocked in Safari', reported: 'today at 8:45 AM', received: 'never' }],
            email: { state: 'bad', reason: 'jordan has had today\'s 20 notification emails. More come tomorrow.', short: 'Today\'s 20 used' }
        },
        noor: {
            phone: [{ name: 'iPad', platform: 'iPadOS', detail: 'NewsBlur 16.9', state: 'wait', reason: 'Set up on noor\'s iPad. Nothing was sent to it in the last 7 days, and this app version can\'t confirm a test.', short: 'Nothing sent lately', reported: 'today at 7:15 AM', received: 'November 21' },
                { name: 'Moto G', platform: 'Android', detail: 'NewsBlur 14.0', state: 'wait', reason: 'noor\'s Android phone last reported 5 days ago.', short: 'Last reported 5 days ago', reported: 'November 25', received: 'November 24' }],
            browser: [{ name: 'Edge on Windows', platform: 'Web', state: 'wait', reason: 'On in Edge on Windows. Nothing sent there in the last 7 days.', short: 'Nothing sent lately', reported: 'yesterday at 4:02 PM', received: 'never' }],
            email: { state: 'good', reason: 'Notification emails go to noor@harbordispatch.example.', short: 'Working' }
        }
    };

    // prototype-data.js: what members see in place of a device's name (decision 19: states and reasons only).
    var PLAIN_REASONS = {
        'maya:phone': 'The phone\'s push service took the last notification 2 days ago.',
        'maya:browser': 'The browser took the last notification today.',
        'devon:phone': 'A test was confirmed on the phone yesterday.',
        'priya:phone': 'Notifications are off for NewsBlur in this phone\'s settings.',
        'priya:browser': 'The browser took the last notification 3 hours ago.',
        'jordan:phone': 'Notifications are off for NewsBlur in this phone\'s settings.',
        'jordan:browser': 'Blocked in this browser.',
        'jordan:email': 'Today\'s 20 notification emails are used. More come tomorrow.',
        'devon:browser': 'Never turned on in a browser. NewsBlur asks only after a click.',
        'noor:phone': 'Set up, with nothing sent in the last 7 days. A second phone last reported 5 days ago.',
        'noor:browser': 'On in a browser. Nothing sent there in the last 7 days.'
    };
    // prototype-data.js: a member's email line names no address.
    _.each(['maya', 'devon', 'priya', 'noor'], function (id) { PLAIN_REASONS[id + ':email'] = 'Notification emails can be sent.'; });

    // prototype-data.js: the team's outside channels: Slack through NewsBlur's Slack app, and webhooks (decisions 30
    // and 31; Microsoft Teams waits for its own app). A channel that keeps failing is paused: at once on a permanent
    // refusal, or after 3 days of failures, with one email to the owner and managers (decision 36).
    var CHANNELS = [
        { id: 'slack-cityhall', kind: 'slack', name: '#cityhall-alerts', where: 'Harbor Dispatch Slack', state: 'good',
            status: 'Working. Last post 4 minutes ago.', by: 'maya', by_when: 'November 28' },
        { id: 'slack-courts', kind: 'slack', name: '#courts-alerts', where: 'Harbor Dispatch Slack', state: 'bad',
            status: 'Paused. Slack says #courts-alerts was archived at 8:40 AM. Unarchive it in Slack, then press Try again. The owner and managers got an email.',
            callout: 'Paused: Slack says it was archived at 8:40 AM. Unarchive it in Slack, then press Try again.', by: 'priya', by_when: 'November 28' },
        { id: 'slack-port', kind: 'slack', name: '#port-and-shipping', where: 'Harbor Dispatch Slack', state: 'good',
            status: 'Working. Last post 20 minutes ago.', by: 'jordan', by_when: 'November 29' },
        { id: 'webhook-desk', kind: 'webhook', name: 'Desk dashboard', where: 'hooks.harbordispatch.example/…/9XkQ', state: 'wait',
            status: 'Failing since 9:12 AM. NewsBlur keeps trying, and pauses it if it still fails after 3 days.', by: 'noor', by_when: 'November 29' }
    ];

    // prototype-data.js: the connected Slack workspace and who connected it (design 6.0: anyone on the team).
    var WORKSPACE = { name: 'Harbor Dispatch Slack', by: 'priya', when: 'November 28' };

    // prototype-data.js: what Slack's picker lists (design 6.3). Every public channel can be picked at once; a private
    // channel is listed only after someone invites @NewsBlur to it, and #legal-desk appears after "Refresh the list".
    var SLACK_CHANNELS = [
        { name: '#breaking', members: 41 },
        { name: '#cityhall-alerts', members: 8, connected: true },
        { name: '#courts-alerts', members: 12, connected: true },
        { name: '#general', members: 64 },
        { name: '#port-and-shipping', members: 9, connected: true },
        { name: '#transit-desk', members: 6 },
        { name: '#editors', members: 4, private: true }
    ];
    var SLACK_INVITED = { name: '#legal-desk', members: 3, private: true, fresh: true };

    // prototype-data.js: the team's limits (decisions 14 and 15): default, floor and most, which is twice the
    // default. The owner sets them in the Notifications tab; everyone else sees them.
    var LIMITS = [
        { key: 'notify_hourly', title: 'Team notifications for each teammate, an hour', hint: 'On phone and browser.', def: 20, min: 5, max: 40 },
        { key: 'notify_fetch', title: 'Stories from one site each time it\'s checked, for each teammate', def: 3, min: 1, max: 6 },
        { key: 'source_hourly', title: 'Stories an hour from each team site or rule, sent at once', hint: 'The rest of that hour come as one summary.', def: 12, min: 3, max: 24 },
        { key: 'channel_hourly', title: 'Posts to each channel, an hour', def: 60, min: 10, max: 120 },
        { key: 'channel_fetch', title: 'Posts to each channel each time a site is checked', def: 10, min: 1, max: 20 }
    ];

    // prototype-data.js: the story a Slack post or a browser notification shows in the drawings.
    var STORY = {
        site: 'superior', title: 'Judge halts port expansion vote pending environmental review', author: 'Ana Ruiz',
        folder: 'Courts', time: '3:12 PM',
        text: 'A Bayport County Superior Court judge on Monday ordered the Port Commission to delay Thursday\'s vote on the terminal expansion until an environmental review of the dredging plan is complete, siding with three neighborhood groups.',
        liked: 'the title "port expansion"'
    };

    // prototype-data.js: what each device answers to a test (design 7.4), in the order the answers arrive, with the
    // second after sending each one comes in.
    // A test email is sent outside the email limits and isn't confirmed (decisions 17 and 25).
    var TEST_RESULTS = {
        maya: [
            { device: 'iPhone', plain: 'Phone', at: 2, stage: 'good', text: 'Shown on iPhone, just now.' },
            { device: 'Chrome on Mac', plain: 'Browser', at: 1, stage: 'good', text: 'Shown in Chrome on Mac, just now.' },
            { device: 'Email', plain: 'Email', at: 3, stage: 'good', text: 'Email sent.' }
        ],
        devon: [
            { device: 'Pixel 8', plain: 'Phone', at: 3, stage: 'good', text: 'Shown on Pixel 8, 3 seconds ago.' },
            { device: 'Browser', plain: 'Browser', at: 0, stage: 'never', text: 'No browser turned on yet. Nothing to send to.' },
            { device: 'Email', plain: 'Email', at: 3, stage: 'good', text: 'Email sent.' }
        ],
        priya: [
            { device: 'iPhone', plain: 'Phone', at: 2, stage: 'bad', text: 'Notifications are off for NewsBlur on this iPhone.', plain_text: 'Notifications are off for NewsBlur on this phone.' },
            { device: 'Chrome on Mac', plain: 'Browser', at: 4, stage: 'good', text: 'Opened in Chrome on Mac.' },
            { device: 'Email', plain: 'Email', at: 3, stage: 'good', text: 'Email sent.' }
        ],
        jordan: [
            { device: 'Galaxy S22', plain: 'Phone', at: 3, stage: 'bad', text: 'Arrived on Galaxy S22, but notifications are off for NewsBlur in Android\'s settings.', plain_text: 'Arrived, but notifications are off for NewsBlur in this phone\'s settings.' },
            { device: 'Safari on Mac', plain: 'Browser', at: 1, stage: 'bad', text: 'Blocked in Safari on this Mac.', plain_text: 'Blocked in this browser.' },
            { device: 'Email', plain: 'Email', at: 2, stage: 'good', text: 'Email sent. Tests don\'t count toward the 20 a day.' }
        ],
        noor: [
            { device: 'iPad', plain: 'Phone', at: 2, stage: 'wait', text: 'Sent to iPad. This version of the app can\'t confirm it.', plain_text: 'Sent. This version of the app can\'t confirm it.' },
            { device: 'Moto G', plain: 'Phone', at: 9, stage: 'pending', text: 'Waiting for Moto G. It last reported 5 days ago.', plain_text: 'Waiting for a phone that last reported 5 days ago.' },
            { device: 'Edge on Windows', plain: 'Browser', at: 5, stage: 'good', text: 'Shown in Edge on Windows, 5 seconds ago.' },
            { device: 'Email', plain: 'Email', at: 3, stage: 'good', text: 'Email sent.' }
        ]
    };

    return {
        TEAM: TEAM, PEOPLE: PEOPLE, VIEWERS: VIEWERS, SITES: SITES, FOLDERS: FOLDERS, PRIVATE_FOLDERS: PRIVATE_FOLDERS,
        RULES: RULES, CHOICES: CHOICES, FREQUENCIES: FREQUENCIES, FREQUENCY_NOTES: FREQUENCY_NOTES, DEVICES: DEVICES, PLAIN_REASONS: PLAIN_REASONS,
        CHANNELS: CHANNELS, WORKSPACE: WORKSPACE, SLACK_CHANNELS: SLACK_CHANNELS, SLACK_INVITED: SLACK_INVITED, LIMITS: LIMITS,
        STORY: STORY, TEST_RESULTS: TEST_RESULTS, hue: hue
    };

})();
