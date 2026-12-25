# Premium Team

The plan and build checklist for a team tier on NewsBlur. Market research is in `PREMIUM_TEAM_RESEARCH.md`.

## How to use this file

- Every line with a box is something to decide, build, test or capture.
- `[ ]` is not done. `[x]` is done: built, tested and committed on this branch.
- Each feature section ends with a **Screenshots** list. Those are the pictures the feature page needs, one per distinct feature.
- Work happens in the order of the "Build order" section. A box is ticked in the same commit that finishes it.
- Decisions made while building are recorded under "Decisions" with the date.
- Every step that adds or changes a screen gets its screenshots attached to the pull request, for the web, iOS, macOS and Android.

## What it is

A team is a group of NewsBlur accounts on one bill, at a size its owner chooses. Each teammate keeps a private account with their own feeds. On top of that the team owns folders of feeds that appear in every teammate's feed list. A manager decides, folder by folder, whether read status is personal or shared, who is assigned to watch it, and which notifications everyone gets. The manager can then check that those notifications actually reach each teammate.

The pitch in one line: instant news alerts for your team, and proof that somebody read them.

## Decisions

Decided on 2026-11-25:

- [x] The name is Premium Team
- [x] Two tiers: $79/month and $129/month (prices replaced on 2026-12-02, below)
- [x] The $129 tier adds SAML/OIDC single sign-on and SCIM. The $79 tier has neither
- [x] 10 seats on both tiers. More than 10 is "call for more" (replaced on 2026-12-02, below)
- [x] Every teammate's own account gets Premium Pro
- [x] Single sign-on is full SAML and OIDC plus SCIM

Decided on 2026-11-26:

- [x] Build everything in both feature parts below, not only the core
- [x] No onboarding call
- [x] Team dialogs follow the redesigned Preferences dialog: tabs, grouped rows, illustrated option cards, changes saved as they are made
- [x] The feature page lives on the welcome page, with screenshots for every section
- [x] A team is one Premium Pro account that happens to have up to 10 people using it. Everything Pro meters is shared across the team: 10,000 sites in total, 10 hours of Listen a week in total, and the same for any other Pro allowance
- [x] Anyone the team invites can join. No work email or shared domain is required
- [x] Every step is finished on the web, iOS, macOS and Android before the next one starts. macOS is the Mac build of the iOS app, so each iOS screen is also checked there
- [x] The PR is ready for review from the start, and the review bots review every push

- [x] The team is the owner's account. The owner is the one who pays, and everything the team shares falls under the owner's user id: billing, shared read status, team training and metered usage. There are no hidden accounts
- [x] The $129 tier is called Premium Team Enterprise
- [x] When someone who pays for their own plan joins a team, their Stripe or PayPal renewal is cancelled automatically and they keep what they already paid for until it runs out. App Store and Play subscriptions cannot be cancelled by us, so those teammates get a notice with a link
- [x] No grace period. Leaving a team or being removed downgrades the account at once, to the plan the person has on their own or to free, with one email saying so. This replaces an earlier 14 day grace, dropped on 2026-11-26 because it let people rotate through a team's seats and keep Premium Pro for two weeks each
- [x] No free trial
- [x] The shared site limit counts distinct sites: every different site in team folders or in any teammate's private feeds counts once, however many teammates follow it
- [x] An owner can hand the team to another teammate without contacting support. The new owner accepts and enters a card, the team's shared read status and training move to their account, and the old owner's team plan ends
- [x] Monthly billing only. No annual price
- [x] Dropped from the extensions: the onboarding call, priority support with a response time, security and privacy documents, the nonprofit, school and newsroom discount, SMS alerts, Apple Watch alerts, the lock screen Live Activity, and critical alerts through Do Not Disturb. Everything else in part 2 is built
- [x] White label branding is only available on Premium Team Enterprise
- [x] Also only on Premium Team Enterprise: audit log export and SIEM streaming, the IP allow list, session length limits and sign in history, groups synced from the identity provider, and the data retention setting with full export. The activity log itself is on both tiers
- [x] Read status follows the site. Once a site is in a team folder with shared read status or read receipts, it is a team site wherever it appears in a teammate's feed list. A private copy of it shows the team badge and says reads are shared, and the join screen says so. Reading on sites that are in no team folder is never shown to anyone
- [x] An account is in one team at a time, as owner or member. Agencies separate clients inside one team with folders shared to chosen teammates. No team switcher
- [x] "More than 10 teammates? Get in touch" opens a short form (team name, seats wanted, a note) that emails Sam with the account attached (replaced on 2026-12-02, below)
- [x] A team whose payment lapses goes inactive the day its paid period ends, with one email to everyone and no grace. A payment that later succeeds brings the team straight back
- [x] When a site a teammate follows privately becomes a team site, the private copy shows the team badge and nothing else is said
- [x] With single sign-on required, what happens to a removed teammate's account depends on how it was created. An account that existed before joining stays the person's. An account that single sign-on created is locked, with an export of its private feeds on request
- [x] One push per build step, so the review bots review each finished step once
- [x] The team screens on iOS and Android are native: SwiftUI on iOS and Compose on Android, each in that app's own settings style. The web dialog follows the redesigned Preferences, with no Done button and changes saved as made
- [x] Everything is feature complete on the web, iOS, macOS and Android: every team dialog, every option, every read status indicator. Nothing is web only
- [x] Both team plans are for sale on every platform: Stripe and PayPal on the web, the App Store on iOS and macOS, and Google Play on Android, the way Premium, Archive and Pro are sold today (replaced on 2026-12-02, below)
- [x] Store prices are $79.99 and $129.99 a month. Web prices stay $79 and $129 (replaced on 2026-12-02, below)
- [x] The App Store and Play products are created when billing reaches the apps, with their names, prices and descriptions shown to Sam before they are saved (replaced on 2026-12-02, below)
- [x] The team's name is asked for after purchase, on every platform. The team starts with a default name and the first thing shown afterwards is the team dialog asking for the real one
- [x] An owner who switches down from a team plan keeps the team until the month already paid for runs out, then the lower plan starts
- [x] On an ownership transfer, the old owner is refunded the unused part of their month when they paid by Stripe or PayPal. App Store and Play purchases cannot be refunded by us
- [x] When a team lapses, the owner's own account is treated like any lapsed plan: it keeps Premium Pro features through the usual expiry window, with the usual emails, while the team itself is off
- [x] Verifying payment notices and app purchases for every plan is part of step 3, on this PR
- [x] If a provider's webhook signing secret is not configured in production, its notices are still handled, and each one reports an error so the missing secret cannot go unnoticed
- [x] App Store sandbox purchases (App Review, TestFlight, sandbox testers) start and renew a plan like any other, for anyone, and a sandbox team behaves exactly like a paid one. Sandbox payments are kept out of revenue totals
- [x] Purchases reported by app versions already released are handled as they are today. Only the signed form, used for team plans and by app versions from this release on, is verified with Apple
- [x] A team that is active must be paid for or comped. One that is neither, with no paid through date, is lapsed by the hourly task, and only the owner of a team that is paid for or comped is spared the nightly expiry
- [x] Only staff can comp a team, and a comped team stays comped: a later payment for it changes nothing and staff are emailed
- [x] A new team is named after its owner ("samuel's team") until the owner renames it
- [x] When a team's coverage ends, an owner who still has a valid plan of their own goes back to exactly that plan: a lifetime plan, or one bought elsewhere that is still paid for. An owner with no other plan goes through the normal expiry window. The owner's own plan is remembered the same way a teammate's is
- [x] A payment notice that arrives late or twice cannot undo a newer one, and a payment for a period that has already lapsed starts and revives nothing
- [x] On Stripe a payment counts as confirmed when the subscription is active and its latest invoice is paid. A full refund, a dispute or a staff refund of the latest payment's unused share ends the team at once. Any other partial refund does not
- [x] A switch down from a team plan on Stripe is a subscription schedule: the paid plan until the period ends, then the lower one. `Team.pending_plan` shows the owner what is coming
- [x] Voice previews and transcription are shared across the team like Listen and Ask AI. Days and weeks follow the owner's timezone, and a staff Listen reset for any teammate resets the team's hours
- [x] The message at a shared limit names the team. Only the site limit message names the owner, since making room for sites is something the owner can do
- [x] If one owner ends up paying for a team plan in two places, the newest purchase wins, the older web renewal is cancelled, and staff are emailed. The stores take the money before the server hears of a purchase, so this cannot be refused up front
- [x] Invite links are a path, `/team/join/<token>`, because the apps can claim a path but not a query string. The invite is carried through login or signup the way gift codes are, and the welcome page names the team before signup
- [x] AI filters are pay per use. A teammate can use them once the owner turns usage billing on, and the cost goes on the owner's card with each teammate's share recorded
- [x] Someone whose private feeds push the team past 10,000 sites can still join. Their sites beyond what fits are muted, newest first, and they choose which to keep
- [x] The core is built on the server and the web first: team folders, read status, assignments and the coverage view. The iOS, macOS and Android screens, and buying a plan from each client, follow for everything at once (2026-11-28)
- [x] The settings menu and the dashboard's Manage NewsBlur list mirror each other. The dashboard uses shorter names and no subtitles. An item added to one is added to the other, so Team is in both (2026-11-28)
- [x] Team sites act as one account. In a team folder a read, an unread, a mark as read and a mute by any teammate apply to everyone, and so do training, saved stories, notifications, site names and view settings (2026-11-28; notifications replaced on 2026-12-06, below)
- [x] It is built the way it reads: team sites are held on the owner's account, and a teammate reads them straight through it. Nothing of a team site is copied into a teammate's account (2026-11-28)
- [x] Shared read status is the default for a team folder. A manager can switch a folder to read receipts or personal, where each teammate keeps their own read state and everything else stays the team's. Shared is built first (2026-11-28)
- [x] When a folder goes from read receipts or personal back to shared, a story read by any teammate who gets the folder is read for the team, so nobody finds stories they already read unread again. From personal, nobody is named as the reader (2026-11-30)
- [x] A teammate who joins later sees the team's read state as it is (2026-11-28)
- [x] A manager fills team folders with "Move to team" on a private folder or site: it leaves their private list and becomes a team folder with the same sites. Newsletters and briefing feeds stay private (2026-11-28)
- [x] Every teammate sees the coverage view in full: who is assigned to each folder, how much is unread, who last read it and when. Personal folders show assignees only. Only the owner and managers change assignments (2026-11-28)
- [x] A teammate who already has a private folder with the team's name sees the team's folder as "<team name> (Team)". Their own folder is never renamed (2026-11-28)
- [x] Team folders sort the way every folder does, alphabetically. There is no manual order (2026-11-28)
- [x] A team has one setting for whether members can edit team folders, on until the owner or a manager turns it off. With it on a member does everything a manager does with folders: makes, renames, moves and deletes folders, adds, moves and removes sites, uses "Move to team", fixes a team site, chooses who gets a folder, assigns teammates in Coverage and sets a folder's read mode. A member reaches only the folders they see. Members, invites, roles, billing and transfer stay with the owner and managers (2026-11-30)
- [x] In the feed list the team's folder is pinned above a person's own folders, and its whole tree sits on a tinted band so it cannot be mistaken for their own. A private copy of a team site carries a small team badge (2026-11-28)
- [x] Story rows say who read a story in words: "Read by devon", or "3 of 5 read" in a read receipts folder (2026-11-28)
- [x] The coverage view opens as a grid of teammates against folders, and can be shown as a list by folder or by person (2026-11-28)
- [x] People are named by their usernames as they are, as the Members tab does (2026-11-28)
- [x] No dead ends between the team's screens. A team folder's settings open inside the team dialog, under the Folders tab, with a breadcrumb back to the folder list, and to Coverage when the person came from there. Esc steps back one level. There is no separate folder dialog (2026-11-28)
- [x] The owner sees every team folder. A folder's audience never leaves the owner out (2026-11-28)
- [x] A teammate sees coverage for the folders they can see, and the owner for all of them (2026-11-28)
- [x] Nobody's global training applies to team sites (2026-11-28)
- [x] The feed chooser never mutes a team site. A team site is muted from its own menu, for everyone (2026-11-28)
- [x] A bulk mark as read on team sites from an app version that cannot ask is shared like any other, and can be undone from the Activity tab for 7 days. "Mark unread for the last N days" on team sites applies to the team the same way (2026-11-28)
- [x] The owner cannot delete their account while the team has other members (2026-11-28)
- [x] A team story that is marked unread again still lists who read it, as a history of who has seen it. A story also keeps when anyone last read it, so undoing a mark as read never unmarks one read again since (2026-11-29)
- [x] On the web a private site or folder moves to the team from its menu, which opens the Move to team sheet. The team's band takes no drops and team rows do not drag in the first version (2026-11-29)
- [x] A team folder's menu keeps the reader's own Folder settings beside Team folder settings, for its auto mark read, mark unread for the last days and RSS feed, with the icon tab left out, since a team folder's icon is set in the team dialog (2026-11-29)
- [x] Teammates are trusted the way the owner is when it comes to reading. Any teammate can undo any teammate's bulk mark as read for 7 days, and a member can open the team's Activity tab to find the marks. Members can take over for each other (2026-11-29)
- [x] Sort by relevance is a third story order beside newest and oldest, for Premium Archive, Premium Pro, Premium Team and Premium Team Enterprise. It sorts a reader's own sites and folders into five groups, Highly relevant, Likely relevant, Neutral, Less relevant and Not at all relevant (+2 to -2), shown as collapsible groups in the story titles list, newest first inside each (2026-11-29)
- [x] Relevance learns from what a reader already does: training, saves and shares, the stories they open and how long they read, and "More like this" and "Less like this" on any story (2026-11-29)
- [x] On a team folder the ranking is the team's, taught by any teammate, and a person's private folders rank by their own taste. Any teammate can edit what the team's relevance has learned and clear any press, and each press shows who made it (2026-11-29)
- [x] Relevance is offered wherever newest and oldest are: every site, every folder and All Site Stories (2026-11-29)
- [x] In relevance order nothing is hidden by training: a story training hides sits in Not at all relevant, where "More like this" can rescue it (2026-11-29)
- [x] All five groups are open when a list opens in relevance order. What a reader collapses is remembered per folder (2026-11-29)
- [x] Not at all relevant starts open like the other groups. Group headers show four small bars filled by rank, in one neutral color. "More like this" and "Less like this" are two arrow buttons at the end of a row's date line, beside Train, Save and Share in the open story, and in the story menu. After a press, similar unread stories below the reader move to their new group at once, with Undo (2026-11-29, from the prototype)
- [x] An account without the plan sees Relevance in the order control with a plan mark. Choosing it explains the feature in a sentence and offers Premium Archive, and nothing is ranked for that account (2026-11-29)
- [x] Relevance's AI matching uses a plan's included AI credits only, rests at 80% used so AI filters keep the rest, and never adds to a usage bill. Ranking carries on without it (2026-11-29)
- [x] AI matching has a flat price now that a credit is a cent: 1 credit for every 20 stories matched, in place of what each request cost. Learning a reader's interests and rewriting an interest they type are free, and no longer rest when the month's credits run low (2026-12-10)
- [x] On the Usage credits screen the rows for it are called "Sort by relevance". Its help line reads "Sort by relevance uses only the credits your plan includes and is never billed. It pauses for the month once 80% of them are used.", with "your team's plan" on a team. While those rows show, the month's sublabel reads "Natural language classifiers, X feeds and Sort by relevance spend the same credits." (2026-12-10)
- [x] The apps copy a new SCIM token as plain text, the same as the web's Copy, with no time limit (2026-12-10)
- [x] The order of a team folder is the team's, like its other view settings: one teammate choosing Relevance chooses it for all. Which groups a person has collapsed stays their own (2026-11-29)
- [x] Reading on team sites teaches the team's ranking, with no personal switch to turn that off. A teammate can see and remove anything they taught, and nobody else sees their reading, only team totals (2026-11-29)
- [x] A story that matches liked training on a title, author, tag, text or a Focus AI filter is always Highly relevant. Liking a whole site only nudges its stories up (2026-11-29)
- [x] The team's web screens are built before relevance in the one build queue (2026-11-29)
- [x] In relevance order the intelligence slider never fades a row. Each group header can mark its group as read. Relevance can be the default order in Preferences. In a list that mixes private and team sites, team stories carry the small team mark (2026-11-29, from the prototype)
- [x] Relevance is built on the AI credits work once that is on main. The ranking that needs no AI call is built first. The personalized Discovery work stays parked, and its vote store and interest learning are rebuilt for relevance (2026-11-29)

Decided on 2026-11-30:

- [x] "Stories matching team training" means Focus under the team's training, so a rule notifies about every new story or about Focus stories, and liking a whole site makes every story of it Focus
- [x] A rule names its channels. On an optional rule each teammate can drop any of them or turn the whole rule off for themselves, and a new optional rule starts on for everyone it reaches
- [x] Anyone on the team can make a required rule optional again or delete it. The rule shows who made it required and who changed it, and the Activity log keeps both
- [x] A team folder or site has at most one rule. The nearest rule wins: a site's own rule, or else the nearest folder's, and a rule set to Off quiets the ones above it
- [x] Everyone on the team sees the checkup for the folders they see, like Coverage, and members see each teammate's states and reasons but not their devices
- [x] Anyone on the team sends a test to any teammate or to everyone, at most one every 5 minutes from each sender, 5 an hour to any one person and 20 a day for the team
- [x] Web Push is for every account with Browser on, and a browser's permission is asked only in a click that says what it is for
- [x] NewsBlur's Slack app posts as a bot and may post to any public channel without an invite. A private channel needs /invite @NewsBlur
- [x] A rule's emails count against each teammate's 20 notification emails a day
- [x] The owner sets the team's notification limits in the Notifications tab, each up to twice NewsBlur's default
- [x] A webhook is https only, to a public host that is not NewsBlur's own, and redirects are never followed
- [x] An app released before rules shows what rules send in its notification settings and cannot turn a rule off
- [x] A channel that keeps failing is paused at once on a permanent refusal, or after 3 days of failures

Decided on 2026-12-02:

- [x] Team plans are billed by use, for every team: a monthly base plus an amount for each other teammate who was active that month. Premium Team is $29 a month plus $6 for each other active teammate. Premium Team Enterprise is $49 a month plus $9. This replaces the two flat prices for 10 seats (the two bases were replaced on 2026-12-03, below)
- [x] A teammate is active in a month when they read at least one story in it, on the web, iOS, macOS or Android. A teammate who reads nothing that month costs nothing
- [x] The base is charged at the start of each month and the active teammates at its end
- [x] No limit of 10 teammates and no ceiling on a team's size. The owner sets a maximum team size, the dialog shows the most a month can cost at that size, and an invite past it is refused until the owner raises it. Nobody already on the team is ever stopped from reading. This replaces "call for more" and the "Get in touch" form
- [x] The owner agrees to the rate once, in the dialog, when starting the team
- [x] The team's credits are 100 a month for each active teammate, and never less than Premium Pro's 1,000 (2026-12-10, once a credit became a cent; before that 10,000 and 100,000 of the old credits)
- [x] Team plans are bought and managed on the web only. The apps do everything else a team needs, and where their purchase screens were they say "Team plans are managed on the web" with a link. No team products in the App Store or Google Play
- [x] Premium Team launches as one release, once every feature its plan card lists is built
- [x] Reorganize with AI: the owner and managers can run it on the team's folders, as a run of its own beside the one for their own folders. A team run can do everything a personal run can, for every teammate at once. It is listed in Activity, where the owner or any manager can undo it for 7 days. A reader on a team sees the room the team has left for sites. This replaces the rule under "Team folders: merged in at read time" that a reorganization leaves team folders out
- [x] iOS and Android get the team folder icon chooser and the "One for the team" group. A role change shows in an open app at its next refresh
- [x] The Apple association file lists `/team/join/*` in this pull request, so an invite link opens the join screen of the iOS and Mac apps
- [x] Describe keeps its daily ceiling for each teammate
- [x] Team plans are paid by card through Stripe only
- [x] An active teammate who was on the team for part of a month is billed for that share of the month
- [x] Switching between the two team plans prorates the base on the day, and bills active teammates at the rate of the plan the team is on when the month ends
- [x] The shared 10,000 sites and 10 hours of Listen a week stay the same at any team size
- [x] Any story a teammate reads while on the team makes them active for the month, on the team's sites or their own. Marking a whole site, folder or everything read does not
- [x] A team's month is the calendar month in UTC. Every team is charged on the 1st, and the first month's base is prorated from the day the team started
- [x] When a team is handed over, the old owner pays for the teammates who read before the hand over, on one charge beside the refund of their unused base
- [x] The month's amount for teammates is rounded down to whole dollars. The receipt shows each teammate's share
- [x] If the rates change, existing teams move to the new rates at the first month that starts at least 30 days after an email to the owner
- [x] The maximum team size starts empty: the owner chooses it before buying
- [x] The two team plans in Stripe become the base prices. They were never sold at $79 and $129
- [x] iOS lists in relevance order: the list starts at its top after Refresh, a placed story is scrolled to in the card and grid layouts, and the iPad does not open the first story by itself

Decided on 2026-12-03:

- [x] The bases are $49 a month for Premium Team and $79 a month for Premium Team Enterprise. The amounts for each other active teammate stay $6 and $9
- [x] The agreement to the rates is a line under the button that goes on to payment. Pressing the button is the agreement
- [x] The iOS and Mac apps show the button that opens team plans on the web only in storefronts that allow a link to a purchase outside the app. Elsewhere they say that team plans are managed on the web, with no button
- [x] A staff refund of a team's latest payment gives back the unused share of that charge, from the day of the refund to the month's end. The team ends that day and the month it cuts short is waived
- [x] At a hand over, unused base that account credit paid goes back onto the old owner's Stripe balance by itself. A refund Stripe could not give a page of an invoice for is tried again each hour, and staff are told when it still fails after a day
- [x] Reorganize with AI for a team: a run covers the folders the whole team gets that share read status. The team has one proposal at a time, which the owner or any manager can open, revise and apply. Only the team's newest reorganization can be undone, and undoing it puts back everything it changed, also over changes teammates made since. People assigned to a folder that is merged follow it, and an undo moves them back. The apps' Activity names a team reorganization and offers its Undo
- [x] A bulk "mark visible stories read" in the iOS app counts as reading, like the stories it marks
- [x] The join screen keeps its own words for an invite that cannot be used

Decided on 2026-12-05:

- [x] Undoing a team reorganization puts back only what the run changed, over what teammates did to those same things since. What the run did not change stays as teammates left it
- [x] A reorganization applied before a hand over can no longer be undone once the team has a new owner
- [x] Once the team's newest reorganization is undone, the one before it can be undone again while it is within its 7 days and the team has the same owner
- [x] In Reorganize with AI the choice between "My folders" and "Team folders" is a switch that stays above every screen, and on Team folders the sentences speak of the team's folders

Decided on 2026-12-06:

- [x] Web Push is sent with the pywebpush package and signed with a key pair the owner adds to the secrets, with a role address as its contact
- [x] The web app manifest is served, so Safari on an iPhone or iPad can add NewsBlur to the Home Screen, where its notifications work
- [x] A notification's "How often" is Immediately, Every hour, Every 6 hours, Every 12 hours or Every day. Past Immediately, the first new story arrives at once and the rest of each window arrives as one summary
- [x] A team's notification source sends 12 stories an hour as they come, and the rest of that hour as a summary
- [x] A test email is sent outside the team's email limit
- [x] Email bounces are left out for now
- [x] A device reads as working when a push service accepted a send to it or a test was confirmed on it
- [x] Team notification rules replace the one shared notification setting of a team site. That setting becomes an optional site rule for everyone who sees the site, and each teammate's own setting on a team site works again beside the team's rules
- [x] Anyone who sees a team folder may make, change and remove its notification rules, required ones included
- [x] A rule on a team folder covers the folders inside it, each person for the folders they see
- [x] In a rule, "phone" is one switch for iPhone, iPad, Mac and Android
- [x] In the checkup a manager sees of a teammate's devices the platform, the name, the state with its reason, and when it last reported and last received something
- [x] The checkup shows a rule a teammate turned off for themselves as a grey "Turned off by them" cell
- [x] When an optional rule is made required, teammates' turn offs stop counting and are kept, and count again if it is made optional again
- [x] Each teammate sees their own row of the checkup in their notifications dialog
- [x] A Slack channel is connected with "Add to Slack", through a NewsBlur Slack app the owner registers. A Slack address is not pasted
- [x] Microsoft Teams waits for the Teams app of section 19. Step 12 has Slack and webhooks
- [x] Channel addresses and credentials are encrypted with a key of their own that the owner adds to the secrets, and channels are unavailable until it is there
- [x] Posts to a channel follow their rule's "How often": every story for Immediately, and a summary for each window otherwise
- [x] A post to a channel holds the story's title, its site, the first 200 characters of its text, its image, and links to the story and to NewsBlur
- [x] A paused channel is told with an entry in Activity, a notice on the channel list and an email to the owner and managers
- [x] Anyone on the team may connect, change and remove channels
- [x] A team rule's emails are bounded only by each teammate's own 20 notification emails a day. There is no pool for the team
- [x] A rule is edited in rows of cards, chips and selects, like the rest of a folder's settings
- [x] The checkup opens by folder. A segmented control switches it to by channel, and the choice is remembered for each person
- [x] "Set by your team" in a teammate's notifications dialog is a block for each rule, with its channels as chips and its switch or lock
- [x] A Slack post says why a story is in Focus for the team
- [x] The Focus trigger is one card, "Only Focus stories". There is no separate "Matches team training" card
- [x] Every team site's menu has "Notifications for the team" above the person's own, which reads "Your notifications"
- [x] A team folder's banner has a line saying what its rule sends, how often and to whom, with a link to the checkup

Decided on 2026-12-08:

- [x] The iOS and Android apps manage a team's channels in full, as the web does: connecting a webhook with its secret shown once, "Add to Slack", picking a channel, renaming, test posts, trying a paused one again, and removing
- [x] The NewsBlur Slack app launches on public distribution without a listing, and is submitted to the Slack Marketplace alongside
- [x] Past Immediately, a channel gets what a teammate gets: the first story of a quiet window at once, then one summary when the window ends
- [x] Who last set each rule of a team's training is recorded and shown: in the web's Manage Training list, and in the iOS and Android trainers when a rule is pressed and held. Rules set before this show no name
- [x] The trainer says nothing about a teammate's own older rules on a site that became the team's. They rest, and come back if the site leaves the team
- [x] In the trainer on a team site "All sites" stays, with the caption "Your own sites, not the team's"
- [x] Where a team rule notifies about Focus stories, the trainer on a team site says so in one line at the top, and marks each liked rule
- [x] Under the "Only Focus stories" card the rule editor names up to 5 liked rules of the team's training and "and N more", with a link to change the team's training
- [x] A person's own bell on an "All sites" rule fires for stories on team sites too, for everyone
- [x] On a team the team pays for X feeds, as it does for natural language classifiers: they spend the team's usage credits, and what goes past them is charged to the owner once the owner has usage billing on. A team is charged once for a feed however many teammates follow it, each teammate's share is recorded, and a teammate's own feed is never named to the owner
- [x] SAML is checked by pysaml2, with xmlsec1 added to the web image. OpenID Connect uses PyJWT, which is already installed, and SCIM is our own endpoints
- [x] An account that single sign-on makes gets its username from the work email (maya@acme.com becomes maya, with digits added if that is taken), and the person can change it in Account
- [x] Require single sign-on covers every teammate but the owner, whatever their email address. The owner keeps signing in with a password and can turn the requirement off from there
- [x] When Require single sign-on is turned on, sessions that were not made with single sign-on end at once on every device. Connected apps such as the MCP server, the CLI and third party readers keep working
- [x] A teammate whose account email is a work address is asked for a personal email once Require single sign-on is on, with a card on the web and a line in Account, which they can dismiss
- [x] An account's sessions are listed from this release on, as each is made. No one time task lists the ones made before it
- [x] The owner gets no email when someone joins by signing in. Joins show in Members, Activity and Billing
- [x] A team's OpenID Connect client secret is sealed with the channel key, `TEAM_CHANNEL_KEYS`
- [x] SAML sign in accepts encrypted assertions: NewsBlur keeps a private key in the secrets and publishes its certificate in each team's metadata

Decided on 2026-12-09:

- [x] Require single sign-on is about signing in. The addresses made with an account's secret token (its newsletter address, its feed addresses, the share extension and the widget) keep working for a covered teammate, as connected apps do
- [x] When someone else removes a teammate from a Premium Team Enterprise team with a provider saved, the person's sessions end on every device and their connected apps are disconnected. Their secret token stays, since it is also their newsletter address and feed addresses. Leaving on one's own ends nothing
- [x] The session length limit is any whole number of days from 1 to 365 that the owner types, or none. It covers every session of everyone with a seat, the owner included, counted from sign in
- [x] Leaving a team on one's own closes an account that the team's single sign-on made, the same as a removal does. The Leave confirmation says so, with "Leave and close it" and Cancel
- [x] A closed account opens again only with a seat on the team that closed it. Its person signs in through the team's provider and is asked to join first: by an email invite sent to the address the provider vouches for, or, for someone who left, by the rule a sign in follows for any seat

Decided on 2026-12-16:

- [x] Reading together: anyone on the team can assign a story with a due date or send one to a teammate from the share menu
- [x] Reading together: setting a team story's triage status to Done or Ignored also marks it read (for the team in shared folders, and for that person in read-receipts and personal folders)
- [x] Reading together: teammates acknowledge a must read story by pressing "Got it" on the story (the flagger counts as having got it), and flagging a story as must read notifies everyone who sees the site through their mention/assignment notification choices
- [x] Reading together: reactions support any emoji via an emoji picker
- [x] Reading together: Slack mentions post a line in the site's notification Slack channel naming the teammate's NewsBlur username
- [x] Reading together: mentions and stories sent or assigned start with phone, browser and email all on, each customizable by the teammate
- [x] Reading together: a team saved story has one shared note anyone can edit, showing who edited it last, with discussion in the story's team comments
- [x] Reading together: "Saved by the team" offers both Kanban board columns and a list view via a toggle in the feed bar, opening in Board columns first
- [x] Reading together: a teammate can add a story from one of their private sites to the team's board or send it to a teammate; everyone on the team sees it with who added it
- [x] Reading together: the team blurblog ("Shared by the team") is a private in-app list for teammates only of the team-site stories teammates shared (with each sharer's blurblog comment when public); nothing of the team becomes public
- [x] Reading together: folder presence is on for everyone by default (a green dot on the folder icon and a line in the banner), and each person can hide their own from the Members tab
- [x] Reading together: story rows show team state as one quiet line of words under the date line with counts at the end; a story's team comment thread appears right under the team bar, above the story body; each teammate can choose their own away threshold for "While you were out" (defaulting to 8 hours)
- [x] Coverage and schedules: each folder timetable has one time zone (defaulting to its maker's, showing each teammate's local time beside it when different), repeats weekly plus date-specific override shifts on chosen dates, and uses the Days grid layout
- [x] Coverage and schedules: when a story arrives for an "on duty" notification rule and nobody is on duty, it falls back to the folder's assigned teammates as if there were no timetable
- [x] Coverage and schedules: escalation checks whether nobody on the team has read the story yet ("If nobody reads it"; not offered on personal folders), waits a per-rule choice of 5, 15, 30 or 60 minutes (defaulting to 15), and notifies the owner and every manager who sees the folder
- [x] Coverage and schedules: vacation mode is called "Time off"; anyone who can edit team folders can set Time off and covers for anyone (and teammates can set their own); while on Time off all team rules (required ones included) and team notices pause while personal notifications keep working
- [x] Coverage and schedules: handing a rotation turn on early ("Hand it on") lasts until the next regular rotation change, then turns continue from whoever took it so the change day never drifts
- [x] Coverage and schedules: a handoff note notifies the next person on duty immediately (per their choices) and stays pinned at the top of the folder until their shift ends
- [x] Coverage and schedules: the weekly coverage report email defaults to on for the owner and managers (members can opt in), arrives Friday afternoon covering the past 7 days, and carries its own dark mode styles and dark-friendly logo for dark mail clients
- [x] Coverage and schedules: the unread-folder alert notifies assigned teammates plus the owner and managers who see the folder, once until read, using Coverage's stale-days setting; schedule notices (covering, rotation turn, handoff note, escalation, unread folder) live in their own "Schedules and alerts" notification block beside Mentions with phone, browser and email all on by default and each customizable
- [x] Flat-team principle: teams have only Owner and Member roles (no Manager role and no "members can edit folders" toggle); every active teammate has full team and billing permissions across every tab (rename, invite/remove non-owner teammates, folders/sites/schedules/coverage/rules/channels/SSO/SCIM/AI reorganize/activity, Billing tab, seat limit, Team <-> Team Enterprise switches, Stripe Billing Portal, and AI credit usage billing); only physical Owner-account rules remain owner-only (initiating ownership transfer, owner cannot leave before transferring, nobody can remove the owner without transferring first)
- [x] Alerts and delivery: 15-minute batching (`min_15`), per-teammate and team-wide quiet hours plus rule active-hours schedules (held stories flush as one summary; only escalations and PagerDuty/Opsgenie critical alerts bypass quiet hours), duplicate story clustering across a 6-hour window (ON by default, team toggle), dedicated keyword & sliding-window spike alerts across team feeds or chosen folders, broken feed alerts (>=24h fetch/page exceptions or >=max(7d, 3x interval) silence for >=4/mo feeds, auto-resolving), Discord/Telegram/Google Chat/PagerDuty/Opsgenie/Email list channels with a 50-row/14-day delivery log + manual Replay, and Slack interactive buttons (`Mark read`, `Claim`, `Save`, `Open in NewsBlur`)

Still open. Each has a recommendation further down under "Open decisions":

None.

## The upgrade dialog

The upgrade dialog (`media/js/newsblur/reader/reader_premium_upgrade.js`) has three cards on top (Premium, Premium Archive, Premium Pro) and a bottom row (Free, Self-Hosted).

- [ ] A "For teams" row between them with two cards side by side
- [x] Each team card shows its base a month and, under it, the amount for each other teammate who reads a story that month, both from the rates the server sells now (`team_rates`), so the page holds no price
- [x] "Start a team" on each card opens a step on the card before Stripe Checkout: a maximum team size, empty until the owner types one, the most a month can cost at that size, updated as they type, and a line under Continue to payment that states the rates. Continue to payment stays off until a whole number of at least 1 is typed, and pressing it is the agreement to the rates. Renewing a lapsed team and taking one over go through the same step, a take over with the team's own size fixed
- [x] The start step takes any maximum size from 1 to the largest the server takes, with no limit of 10, and says why a larger one can't be used
- [x] Team plans are bought through Stripe Checkout alone, whoever bills the account's own plan. PayPal stays on the personal cards
- [x] In the half hour before a 1st, when every team's month turns over, the buy button is off with the server's sentence saying when to try again, and no team checkout opens on the server
- [x] The owner of a team Stripe bills switches between the two plans from the cards, at once, at the team's rates in force this month, and is told when newer rates start
- [ ] A line at the bottom of the Premium Pro card: "Reading with coworkers? See Premium Team"
- [ ] A callout in the notifications dialog: "Set these up for your whole team"
- [ ] A callout in the folder menu: "Share this folder with a team"
- [ ] A callout in the account dialog for anyone not on a team
- [x] The "For teams" row in the iOS and macOS premium screen shows both plans at the server's rates and sells nothing: for anyone with something to buy, "Team plans are managed on the web" with a button that opens the web page where they are bought (`team_plans_url`)
- [x] The same "For teams" row in the Android premium screen, which sells nothing through Google Play

**Premium Team, $49 a month plus $6 for each other teammate who reads a story that month.** A team of any size, up to the maximum its owner sets. Everything in Premium Pro, shared by the whole team, plus:

- [ ] Team folders that appear in every teammate's feed list
- [ ] Add a site once and the whole team is following it
- [ ] Shared read status, chosen folder by folder
- [ ] See which teammates have read a story
- [ ] Assign teammates to folders so every folder has an owner
- [ ] Managers set notifications for the whole team
- [ ] Check that every teammate's notifications are working
- [ ] Send stories to Slack, Microsoft Teams or a webhook
- [ ] Train a folder once for everybody
- [ ] One bill, with invoices

**Premium Team Enterprise, $79 a month plus $9 for each other teammate who reads a story that month.** Everything in Premium Team, plus:

- [ ] Single sign-on with SAML or OIDC
- [ ] Works with Okta, Microsoft Entra ID, Google Workspace and OneLogin
- [ ] SCIM adds and removes teammates automatically
- [ ] Verify your domain and coworkers join on signup
- [ ] Require single sign-on for everyone on your domain
- [ ] Single sign-on in the iOS and Android apps
- [ ] Removing a teammate signs them out everywhere
- [ ] White label reports, digests and public pages with your own branding
- [ ] Audit log export, IP allow list and session limits
- [ ] Data retention and full export

**Screenshots**

- [ ] The upgrade dialog with the "For teams" row
- [ ] The start step with a maximum team size, the most a month can cost and the line under the button that states the rates
- [ ] Stripe Checkout for a team

## Features, part 1: the core

### 1. Seats and accounts

- [x] No limit of 10 and no ceiling: the owner sets the team's maximum size, owner included, and changes it whenever they like, never below the seats in use, so nobody already on the team is removed by a change. Managers and members can't change it
- [x] An email invite past the maximum size, counting the invites still waiting, is refused with how many places are left
- [x] Joining a team at its maximum size is refused, naming the owner who can raise it. Join links are made freely
- [ ] Every teammate gets every Premium Pro feature: feeds fetched every 5 to 15 minutes, archive, Ask AI, regular expressions, MCP and CLI
- [x] The team shares one Premium Pro account's allowances: 10,000 sites across team folders and everyone's private feeds
- [x] The team shares 10 hours of Listen a week
- [x] Every other Pro allowance (Ask AI, AI filters) is shared the same way
- [x] The team's credits for natural language classifiers are 100 a month for each person active on the team, and never fewer than 1,000. They grow the moment another teammate first reads in a month
- [ ] Every teammate keeps private feeds and folders that the team cannot see
- [ ] Join with an existing NewsBlur account and keep everything in it
- [ ] Invite by email
- [ ] Invite with a join link
- [ ] Invite links are `/team/join/<token>`. On the web they open the join screen, and on a phone with the app installed they open the app
- [ ] A logged out visitor who opens an invite sees the team's name on the welcome page, and the invite survives login or signup
- [ ] Three roles: owner, manager, member
- [ ] One bill on the owner's account, with invoices
- [ ] An account is in one team at a time, as owner or member
- [ ] Leave or be removed and the account drops back to its own plan at once. Its private feeds stay, and on the free plan they are muted until the person picks 64 to keep
- [ ] Transfer ownership to another teammate, who accepts, enters a card and takes over the bill
- [ ] On transfer the team's shared read status and training move to the new owner's account

**Screenshots**

- [ ] The Members tab of the team dialog
- [ ] The invite form and a pending invite
- [ ] The join screen a new teammate sees

### 2. Team folders

- [ ] Team folders appear in every teammate's feed list on the web
- [ ] Team folders appear in every teammate's feed list on iOS
- [ ] Team folders appear in every teammate's feed list on Android
- [ ] The team's folder is pinned above a person's own folders, on a tinted band
- [ ] Add a site to a team folder and it shows up for everyone within seconds
- [ ] Rename, move or remove once and it changes for the whole team
- [ ] Share a folder with the whole team or only some teammates. The owner sees every folder
- [ ] New teammates get the right folders the moment they join
- [ ] Move one of your own folders or sites to the team in one step
- [ ] Members edit team folders as managers do while the team's setting allows it. With it off they cannot rename or delete team folders, or add and remove their sites, and see "Managed by your team"
- [ ] A site can be in a team folder and in a private folder at the same time
- [ ] A private copy of a team site shows the team badge and says its reads are shared
- [ ] Newsletters and briefing feeds stay personal and cannot be placed in a team folder

**Screenshots**

- [ ] A feed list with private folders and team folders side by side
- [ ] A manager adding a site to a team folder
- [ ] "Move to team" on a private folder
- [ ] A team folder's settings, inside the team dialog
- [ ] What a member sees on a folder they cannot edit

### 3. Read status

- [ ] A team folder is shared: a story read by one teammate is read for everyone, with one unread count for the team
- [ ] Stories show who read them and when
- [ ] Reads sync live to every teammate's open app
- [ ] A teammate who joins later sees the team's read state as it is
- [ ] Muting a team site mutes it for the team, and the feed list says who muted it
- [ ] Renaming a team site renames it for the team
- [ ] "Mark all as read" on team sites asks first and says how many teammates it affects
- [ ] Undo a team wide mark all as read, for 7 days
- [ ] Read status follows the site: a team site is the team's wherever a teammate reads it, a private copy included
- [ ] When the owner shares a site they already follow, its read state so far becomes the team's
- [ ] Reading on sites that are in no team folder is never shown to anyone
- [ ] The join screen says which reading the team can see
- [ ] A manager can switch a folder to read receipts: everyone keeps their own read state and sees who has read each story
- [ ] A manager can switch a folder to personal: everyone keeps their own read state and nobody sees it
- [ ] A site in two team folders takes the most shared of their read modes, and the folder's settings say so

**Screenshots**

- [ ] A story list with "Read by" pills
- [ ] The "Read by" line on an open story
- [ ] The mark all as read confirmation on a team folder, and the Undo after it
- [ ] A site muted for the team
- [ ] The three read modes as option cards in a folder's settings

### 4. Assignments and coverage

- [ ] Assign one or more teammates to a folder
- [ ] Faces on each folder show who is assigned
- [ ] A banner at the top of each team folder shows the read mode, who is assigned and whether notifications are on
- [ ] A coverage view, open to every teammate, shows each team folder they can see with who is assigned, how much is unread and who last read it and when
- [ ] Coverage opens as a grid of teammates against folders and can be shown as a list by folder or by person
- [ ] Folders nobody has opened lately, or that nobody is assigned to, are called out at the top
- [ ] The owner and managers assign from the coverage view

**Screenshots**

- [ ] The banner at the top of a team folder
- [ ] Assignee faces in the feed list
- [ ] The coverage grid
- [ ] The coverage list by folder and by person

### 5. Notifications

- [ ] A manager sets notifications on a team folder and every teammate gets them
- [ ] A manager sets notifications on a single site in a team folder
- [ ] Choose who gets them: everyone, the assigned teammates, or named people
- [ ] Choose what triggers them: every new story or Focus stories only
- [ ] Choose whether teammates can turn them off
- [ ] Instant delivery to iPhone
- [ ] Instant delivery to Android
- [ ] Instant delivery by email
- [ ] Instant delivery to the browser, even when NewsBlur is not open
- [ ] A teammate's own setting and a team rule on the same site produce one notification, not two
- [ ] Rules set by a manager show "Set by your team" in the teammate's notifications dialog, with a lock if required
- [ ] A checkup grid of teammates and folders that shows whose notifications are working and whose are not
- [ ] Problems are spelled out: no device registered, notifications turned off on the phone, not seen in 90 days
- [ ] Send a test notification to one teammate or the whole team and see who received it

**Screenshots**

- [ ] A notification rule in a folder's settings
- [ ] The checkup grid with green, yellow and red cells
- [ ] A test notification arriving on a phone
- [ ] "Set by your team" in a member's notifications dialog

### 6. Slack, Microsoft Teams and webhooks

- [ ] Post new stories to a Slack channel
- [ ] Post new stories to a Microsoft Teams channel (with the Teams app of section 19, decided on 2026-12-06)
- [ ] Send new stories to any webhook
- [ ] One post per story in a channel, however many teammates follow the folder
- [ ] Choose the channel per folder
- [ ] The same triggers as phone notifications: every story or Focus only

**Screenshots**

- [ ] The channels list in the team dialog
- [ ] A story posted in Slack
- [ ] A story posted in Microsoft Teams (with the Teams app of section 19)

### 7. Training

- [ ] Train a team site or a team folder once and every teammate gets the same Focus and hidden stories
- [ ] Any teammate can train, and training on a team site is marked as the team's in the trainer
- [ ] A teammate's own training on everything else stays their own
- [ ] A rule on Focus stories notifies the team about what team training puts in Focus

**Screenshots**

- [ ] The trainer on a team folder showing team training
- [ ] A story list where team training has put stories in Focus

### 8. The team dialog

- [ ] A team dialog with tabs for Members, Folders, Coverage, Notifications, Activity, Billing and Security
- [ ] Built from the same pieces as the redesigned Preferences dialog: grouped rows, option cards with drawings, chips, a "Saved" pill, instant tooltips
- [ ] Every change is saved as it is made
- [ ] An activity log of who added, removed and changed what
- [ ] A team folder's settings open inside the team dialog, under the Folders tab: name and icon, who gets it, read mode, assignments, sites, notifications
- [ ] A breadcrumb in a folder's settings goes back to the folder list, and to Coverage when the person came from there. Esc steps back one level
- [ ] Works in the Light, Dark, Warm and Gray themes
- [ ] A native team screen on iOS, in SwiftUI, in the app's four themes
- [ ] The same screen on macOS, laid out for a Mac window
- [ ] A native team screen on Android, in Compose, in light, sepia, dark and black

**Screenshots**

- [ ] Each tab of the team dialog
- [ ] The activity log
- [ ] The team dialog in each theme

### 9. Single sign-on and provisioning (Premium Team Enterprise)

- [ ] SAML 2.0 single sign-on, set up by the owner without a sales call
- [ ] OIDC single sign-on
- [ ] Works with Okta, Microsoft Entra ID, Google Workspace, OneLogin and other standard providers
- [ ] Sign in from the identity provider's app launcher
- [ ] Sign in from NewsBlur's login page with a work email
- [ ] Domain verification by DNS record
- [ ] Coworkers on a verified domain join the team automatically at first sign in
- [ ] Require single sign-on for everyone on the domain
- [ ] SCIM 2.0 provisioning creates, updates and deactivates teammates
- [ ] An existing account is linked only after its owner proves it is theirs
- [ ] Single sign-on in the iOS app
- [ ] Single sign-on in the Android app
- [ ] Deactivating a teammate signs them out of every device at once
- [ ] A removed teammate whose account existed before joining keeps it, and gets back in by confirming a personal email address and setting a password
- [ ] A removed teammate whose account was created by single sign-on is locked, and can ask for an export of their private feeds
- [x] The web's Leave and Remove confirmations say when a removal signs the person out, and when leaving or a removal closes their account
- [ ] The iOS and Android Leave and Remove confirmations say the same
- [ ] Session length limit for the team
- [ ] Everything marked Enterprise only in section 17 is refused on Premium Team by the server, not only hidden

**Screenshots**

- [ ] The Security tab with a verified domain
- [ ] The SAML setup form
- [ ] The login page asking for a work email
- [ ] Single sign-on on a phone

### 10. Billing

- [x] Team plans are bought on the web, through Stripe Checkout, as a subscription of their own anchored to the 1st at 00:00 UTC
- [x] PayPal sells no team plan, and a payment on a PayPal team plan starts no team, takes none over and gives no plan. PayPal stays for Premium, Premium Archive and Premium Pro
- [x] iOS and macOS sell no team plan. In the premium screen, "Team plans are managed on the web" opens the web page where the account buys or manages one
- [x] Android sells no team plan, in the Google Play build or the F-Droid one. The Google Play build's premium screen, and the team dialog's buttons in both builds, open the same web page
- [x] The owner's paid period end comes from the Stripe subscription that bills the team, only while it is active and its latest invoice is paid, so the team lapses on the right day
- [x] A team shows as the current plan on the web, iOS, macOS and Android, which read it from the profile. Its owner changes its plan from the cards rather than buying it again, and a second Stripe subscription that pays for it anyway bills it through the newest, and staff are told
- [x] The owner's account pays. Premium Team and Premium Team Enterprise are plans on the owner's own NewsBlur account, bought through Stripe Checkout
- [x] An owner who pays for Premium, Archive or Pro through Stripe buys the team on a subscription of its own, and once the team's first payment lands their own plan ends at once, its unused part a credit on their Stripe balance that pays toward the team's invoices. An own PayPal plan stops renewing and runs to the end of its period
- [ ] A teammate's own Stripe or PayPal renewal is cancelled when they join. App Store and Play subscribers get a notice with a link
- [x] Each plan is billed by use: a monthly base, and an amount for each teammate other than the owner who reads at least one story that month. Premium Team is $49 a month plus $6, and Premium Team Enterprise $79 plus $9. A teammate who reads nothing costs nothing
- [x] Every team's month is the calendar month in UTC. The base is charged on the 1st, and the month's active teammates on the next 1st, on the same invoice as the new month's base. The first month's base is prorated from the moment the team started
- [x] An active teammate who held a seat for part of the month pays for that share of the whole month, kept to the cent. The month's total for teammates is rounded down to whole dollars, and a total under a dollar charges nothing
- [x] The owner agrees to the rates and chooses the maximum team size in the dialog before Stripe Checkout, and the dialog shows the most a month can cost at that size. Nobody can start a team without both
- [x] Switching between the two plans is made at once and prorates the base for the rest of the month, and the month's active teammates are billed at the rate of the plan the team is on when the month ends
- [x] On a hand over the old owner is refunded the unused part of the base, and is charged for the teammates who read before it on a charge of its own, a few minutes after it. The new owner pays their base prorated from the hand over
- [x] If the rates change, an existing team moves to them at the first month that starts at least 30 days after an email to its owner. A team started, bought again or taken over after the change is on the new rates from its first day
- [x] Receipts list the base, and each active teammate with the dates they held a seat and their share, then the rounding, adding up to the charge
- [ ] Invoices and card changes through the Stripe customer portal
- [ ] If the owner cancels or a payment fails, the team goes inactive the day the paid period ends, with one email to every teammate. No grace
- [ ] A payment that succeeds later brings the team back at once
- [ ] Team folders and settings are kept when a team goes inactive, so it can come back
- [x] Staff can change a team's maximum size, never below the seats in use, up to the largest the server takes, and comp a team
- [ ] One email to a teammate who leaves or is removed, saying which plan their account is on now

**Screenshots**

- [ ] The Billing tab
- [ ] The team plans in the iOS premium screen
- [ ] The team plans in the Android premium screen

## Features, part 2: extensions

Where an idea comes from a competitor, the competitor is named.

### 11. Reading together

- [x] Presence: "Maya is reading this folder now"
- [x] Claim a story: "I've got this one", shown to the team
- [x] Assign a single story to a teammate with a due date (Feedly)
- [x] Story status for triage: new, in review, done, ignored
- [x] Must read flag from a manager, with a count of who has acknowledged it
- [x] Comments on stories, private to the team, with mentions (Inoreader, Feedly)
- [x] Mention a teammate and it notifies them on their phone or in Slack (Feedly)
- [x] Shared highlights and notes on a story (Inoreader, Feeder)
- [x] Team saved stories with shared tags, as a board the whole team adds to (Feedly, Inoreader)
- [x] Reactions on stories
- [x] "While you were out": what the team read and flagged while you were away
- [x] Hand a story to a teammate from the share menu
- [x] Team blurblog: one shared stream of everything the team has shared

**Screenshots**

- [ ] Presence and a claimed story in a story list
- [ ] A comment thread with a mention
- [ ] A must read story and its acknowledgment count
- [ ] The team board of saved stories
- [ ] "While you were out"

### 12. Coverage and schedules

- [x] Timetables: who is on duty for a folder by day and hour
- [x] Notifications that only go to whoever is on duty
- [x] Handoff note at the end of a shift
- [x] Vacation mode that reassigns a teammate's folders
- [x] Rotating assignment across teammates
- [x] Escalation: if nobody opens an alert in 15 minutes, notify the manager
- [x] Time to first read per folder, as a number the manager can track
- [x] Weekly coverage report by email: what came in, what got read, by whom
- [x] Alert when a folder goes unread for a set number of days

**Screenshots**

- [ ] The timetable for a folder
- [ ] A handoff note
- [ ] The weekly coverage report email

### 13. Alerts and delivery

- [x] Keyword alerts across every team feed at once
- [x] Spike alerts when a keyword suddenly shows up in many stories (Brand24)
- [x] Duplicate stories clustered into one alert
- [x] Broken feed alerts, so a dead feed is not mistaken for a slow news week
- [x] Quiet hours per teammate and per team
- [x] Batched alerts: one notification every 15 minutes or every hour
- [x] Slack app with buttons: mark read, claim, save, open in NewsBlur
- [x] Discord (Feeder)
- [x] Telegram (Feeder)
- [x] Google Chat (Visualping)
- [x] PagerDuty and Opsgenie for critical keywords
- [x] Signed webhooks with retries and a delivery log
- [x] Different channels per folder or per client (Syften)
- [x] Alert rules on a schedule, such as business hours only
- [x] Email alerts to a distribution list that is not a teammate

**Screenshots**

- [ ] A keyword alert rule
- [ ] A spike alert
- [ ] A broken feed alert
- [ ] The Slack message with buttons
- [ ] The webhook delivery log

### 14. Digests and reports

- [x] Scheduled email digest of a team folder to people who do not have a seat (Feedly, Inoreader, Muck Rack)
- [x] Digest builder with the team's logo and a chosen layout (Inoreader)
- [x] Open and click stats per digest recipient (Feedly)
- [x] AI written daily team briefing across team folders
- [x] Weekly report as PDF or spreadsheet (Brand24, Awario)
- [x] White label branding, on Premium Team Enterprise only: reports, digests, public pages and widgets carry the team's name and logo and none of NewsBlur's (Awario)
- [x] RSS and JSON output feed for every team folder (Inoreader)
- [x] Public read only page for a team folder
- [x] Embeddable widget of a team folder for an intranet

**Screenshots**

- [ ] The digest builder
- [ ] A digest email
- [ ] Digest open and click stats
- [ ] A public team folder page

### 15. Sources

- [x] A team library of the sites in team folders plus sites teammates choose to submit, with one click to add one to a team folder. A teammate's private feeds never appear in it (Feeder)
- [x] Lightweight flat-team site suggestions queue: any teammate can add directly or suggest a site for any teammate to approve & add or dismiss
- [x] A team newsletter address, so email newsletters land in a team folder (default team address + optional per-folder rotatable addresses)
- [x] Shared Web Feeds for sites without RSS
- [x] Page change tracking for pages that are not feeds (Visualping, Inoreader)
- [x] Import a list of Google Alerts as feeds
- [x] Import and export a team folder as OPML
- [x] Starter folders by field: security advisories, regulators, tech press (plus AI & engineering and finance & markets)
- [x] Suggested sites for a team folder based on what is already in it
- [x] Reddit, YouTube and podcast sources in team folders
- [x] Podcast and video transcripts searchable by the team (Inoreader)

**Screenshots**

- [ ] The team library
- [ ] A site suggestion waiting for approval
- [ ] Starter folders

### 16. Search and AI

- [x] Shared AI prompt filters on a team folder
- [x] Ask AI across a team folder: "what happened with our competitors this week"
- [x] Shared saved searches
- [x] One search across everything the team has ever received
- [x] Company and person tracking: follow a name across all team feeds (Feedly, Inoreader)
- [x] Translate stories for the team (Inoreader, Feedly)
- [x] Pooled AI usage with a breakdown per teammate (Inoreader)
- [x] Pooled Listen hours with a breakdown per teammate
- [x] Bring your own AI key (Inoreader)

**Screenshots**

- [ ] Ask AI answering a question about a team folder
- [ ] Team search results
- [ ] The pooled usage breakdown

### 17. Admin and security

- [x] ~~More roles: folder editor, billing only, read only viewer (Feedly)~~ *(Skipped per flat-team principle: strictly Owner + Member, all active teammates share full team and billing permissions)*
- [x] ~~Free viewer seats that can read team folders and receive digests but not change anything~~ *(Skipped per flat-team principle)*
- [x] Groups of teammates, used to share folders
- [x] Groups synced from the identity provider (Premium Team Enterprise only)
- [x] Client workspaces inside one team: a named set of folders, channels and teammates per client (Syften, Meltwater)
- [x] Sign in with Google or Microsoft for Premium Team
- [x] Two factor sign in required for teams without SSO
- [x] Audit log export as CSV (Premium Team Enterprise only)
- [x] Audit log streaming to a SIEM (Premium Team Enterprise only)
- [x] Sign in history per teammate (Premium Team Enterprise only)
- [x] IP allow list (Premium Team Enterprise only)
- [x] Data retention setting for the team (Premium Team Enterprise only)
- [x] Full team export (Premium Team Enterprise only)
- [x] Usage dashboard: active teammates, most read sites, sites nobody reads (Inoreader)
- [x] Preselect folders at invite time (Feedly)

**Screenshots**

- [ ] The usage dashboard
- [ ] A client workspace
- [ ] The audit log export

### 18. More billing

- [x] Pay by invoice or purchase order
- [x] Tax IDs on invoices
- [x] A team of any size without asking anyone: every team is billed by use, and its owner raises the maximum team size themselves

**Screenshots**

- [ ] An invoice with a tax ID

### 19. Integrations

- [x] Team MCP server and CLI, so an AI agent can read and triage the team's folders
- [x] Team API keys that are not tied to a person (Sparkfeed)
- [x] Zapier, IFTTT and n8n triggers for team folders (Inoreader)
- [x] Create a Jira, Linear, Asana or Trello ticket from a story
- [x] Send a story to Notion or a Google Sheet
- [x] Push a story to Salesforce or HubSpot (Klue, Crayon)
- [x] A proper Microsoft Teams app, since Microsoft retired its RSS connector in May 2026
- [x] Calendar feed of the on duty schedule

**Screenshots**

- [ ] An AI agent triaging a team folder through MCP
- [ ] A ticket created from a story

### 20. Apps

- [x] Team badges, banners and "Read by" in the iOS app
- [x] Team badges, banners and "Read by" in the Android app
- [x] The team screens and a folder's settings in the iOS app
- [x] The team screens and a folder's settings in the Android app
- [x] Home screen widget for a team folder
- [x] Team folders in the Mac app's menu bar

**Screenshots**

- [ ] A team folder on iPhone
- [ ] A team folder on Android
- [ ] The widget

### 21. Self hosted

- [x] ~~A team license for self hosted NewsBlur with the team features unlocked~~ *(Skipped per Sam — not pursuing self-hosted teams)*

### 22. Sort by relevance (Premium Archive, Premium Pro and both team plans)

- [ ] Relevance as a third order beside Newest and Oldest on every site, folder and All Site Stories, saved per site and folder like the order is today
- [ ] Five collapsible groups in the story titles list, each with its count, newest first inside, all open at first, collapse remembered per folder
- [ ] "More like this" and "Less like this" on a story row, in the open story and in the story menu: one press, a second press on the other switches, a press on the same clears, with Undo
- [ ] After a press, similar unread stories below the reader move to their new group at once
- [ ] Stories that training hides show in Not at all relevant, with how many the header includes
- [ ] "Why it's here" on any story: the training, the similar stories, the interest or the site habit that placed it
- [ ] "What relevance has learned": interests a reader can edit, pause, remove or add in their own words, every More and Less press, what they taught by reading, saving and sharing with each removable, the sites that rank up or down, and Reset
- [ ] On a team folder the ranking is the team's: one score per story for the whole team, on the owner's account, apart from the owner's own taste
- [ ] A list that mixes private and team sites ranks each story by the taste that serves its site
- [ ] A teammate sees their own contributions and can remove any. Presses show who made them. Reading is shown to others only as team totals
- [ ] Mark read on scroll never marks a collapsed group
- [ ] "Mark as read" on a group header, for that group's unread stories in the open list
- [ ] Relevance as the default story order in Preferences
- [ ] An account without the plan sees the choice with a plan mark, an explanation and the offer of Premium Archive, and costs the server nothing
- [ ] AI matching on the stories the local score cannot place, from the plan's included AI credits, resting at 80% used
- [ ] The same order, groups, More and Less, Why and learned screen on iOS, macOS and Android

**Screenshots**

- [ ] A folder in relevance order with all five groups
- [ ] More like this pressed, with stories moving and Undo
- [ ] Why it's here
- [ ] What relevance has learned
- [ ] A team folder in relevance order
- [ ] The order control for an account without the plan

## The feature page

A page for Premium Team that the welcome page (`templates/reader/welcome.xhtml`) links to and previews.

- [ ] A Premium Team section on the welcome page with the pitch and a link to the full page
- [ ] The full feature page, one section per numbered section above
- [ ] Every feature listed under its section
- [ ] One to several screenshots per section, taken from the Screenshots lists
- [ ] The two prices and what separates them
- [ ] A "Start a team" button that signs up or logs in, then opens the team checkout
- [ ] Reads well on a phone
- [ ] All text goes through the localization API

## Groundwork

Things that are not team features but that the team features need.

- [x] Android push through Firebase Cloud Messaging. Shipped in PR #2235 on 2026-11-26. Play builds only; F-Droid keeps polling
- [ ] Web Push, so browser notifications arrive when NewsBlur is not open. Today `send_web` only publishes to an open tab
- [ ] Notification frequency is honored. `NotificationFrequency` is stored today but nothing reads it
- [ ] A notification budget for team rules. Email is capped at 20 a day per user (`MAX_EMAILS_SENT_PER_DAY_PER_USER`) and at most 3 stories are sent per fetch per user
- [ ] Each device reports whether notifications are allowed in system settings
- [ ] Each device acknowledges a test notification
- [ ] Slack, Microsoft Teams and webhook output. IFTTT is the only outbound integration today
- [ ] The Preferences dialog's builders (`make_group`, `make_row`, `make_cards`, `make_chips`, the status pill) move to a shared mixin in `media/js/newsblur/common/` that both dialogs extend
- [ ] The team dialog carries the Preferences dialog's class as well as its own, so it gets the row, card and chip styles in all four themes without edits to the hand maintained Warm and Gray stylesheets
- [ ] The team dialog saves one change per control through the team endpoints. It reuses the "Saved" pill but not the Preferences form diff

## How it works

### Teams and roles

| Role | Can do |
|---|---|
| Owner | Everything, plus billing, single sign-on, deleting the team, transferring ownership. One per team |
| Manager | Create and edit team folders, assign teammates, set notifications, invite and remove members |
| Member | Read team folders, and mark read, mute, train, save and rename team sites for the team. Edit team folders as a manager does unless the team's setting is turned off. Keep their own private feeds |

A person joins with a NewsBlur account. If they already have one, they keep it. The team never sees their private feeds, folders, saved stories or reading.

### Team folders

- Team folders live under one top level folder named after the team. Inside it, managers build whatever tree they want.
- A manager's changes reach every teammate's open app within seconds.
- Each folder is shared with everyone or with a chosen set of teammates.
- Members edit the folders they see as managers do, unless the owner or a manager turns the team's setting off; then they cannot rename, move or delete team folders, or add and remove their sites. What they do to a team site (read it, mute it, train it, save a story, rename it, change how it is shown) they do for the team.

### Read status

A team folder acts as one account. Whatever any teammate does to a team site, everyone sees.

| Mode | Whose unread counts | What teammates see |
|---|---|---|
| Shared (the default) | One for the whole team | Who read each story first, and when |
| Read receipts | Each teammate's own | Who has read each story |
| Personal | Each teammate's own | Nothing |

In every mode, a team site's mute, training, saved stories, notifications, name and view settings are the team's.

### Icons, banners and overlays

It has to be obvious at a glance what is shared.

- **Feed list.** The team's top level folder is pinned above a person's own folders and shows the team name and member count. Its whole tree sits on a tinted band. Faces on a folder show who is assigned. A folder in read receipts or personal mode carries a small mark, and a private copy of a team site a team badge.
- **Story list header.** A banner on every team folder: "Team folder. Shared read status. Assigned to Maya and Dev. Notifications on for 6 of 6." Managers get a link to the folder's settings.
- **Story rows.** In shared and read receipt folders, a small pill: "Read by Maya" or "3 of 6 read".
- **Story detail.** A "Read by" line with names and times.
- **Notifications dialog.** Rules set by a manager show "Set by your team", with a lock if they cannot be turned off.

### Dialogs

All of them are built from the redesigned Preferences dialog's pieces (`media/js/newsblur/reader/reader_preferences.js`): tabs across the top, titled groups of rows, a name and a line of explanation on the left of each row and its control on the right, option cards with small drawings, chips for lists, a "Saved" pill, and no Done button.

1. **Team dialog.** Tabs: Members, Folders, Notifications, Activity, Billing, Security.
2. **Team folder settings.** Inside the team dialog, under the Folders tab, with a breadcrumb back: name and icon, who gets it, read mode, assignments, sites, notifications.
3. **Notification checkup.** The grid described below.
4. **Join screen.** What joining means, what the team can and cannot see.
5. **Upgrade dialog.** The "For teams" row.

### Notifications

A manager creates a rule on a team folder or a single site:

- **What:** every new story, or Focus stories, which include what the team's training puts in Focus
- **Where:** each teammate's phone, email and browser, plus a Slack channel or a webhook, and a Teams channel once the Teams app of section 19 exists
- **Who:** everyone with the folder, the assigned teammates, or named people
- **Control:** teammates can turn it off, or it is required

The checkup grid has a row per teammate and a column per folder. Each cell is green, yellow or red:

- Green: the rule applies and at least one device has received a notification recently
- Yellow: the rule applies but nothing has been delivered yet
- Red, with the reason: no device registered, notifications turned off in the phone's settings, teammate not seen in 90 days

### Single sign-on and provisioning

- The owner verifies a domain with a DNS TXT record, then pastes identity provider metadata (SAML) or a client ID and secret (OIDC).
- Sign in works from the provider's app launcher and from NewsBlur's login page.
- First sign in creates the account and joins it to the team.
- "Require SSO" turns off password login for accounts on the domain.
- SCIM creates, updates and deactivates teammates. Deactivation removes the seat, removes team folders, drops the account to its own plan and deletes every session.
- The mobile apps sign in through the system browser and return to the app.

## How it fits the code

There is no team, organization or seat concept in the repo today. The nearest things are gift codes (`MGiftCode` in `apps/profile/models.py`) and the lifetime Pro grants in `apps/oauth/reader_grants.py`.

### New app: `apps/team`

All new tables, which the migration rules treat as always safe. Nothing is added to `profile_profile`, `auth_user` or `reader_usersubscription`.

- [x] `Team`: name, slug, owner (one team per owner), plan (`team` or `team_enterprise`), seat_limit, status
- [x] `TeamMember`: team, user, role, status (active, removed). One active membership per user across all teams
- [x] `TeamInvite`: team, email, token, role, expiry
- [ ] `TeamFolder`: team, parent, title, position, read_mode, audience (everyone or chosen members)
- [ ] `TeamFeed`: team_folder, feed, position, added_by
- [ ] `TeamFolderMember`: team_folder, user, kind (audience or assigned)
- [ ] `TeamNotificationRule`: one for a team folder or a site; trigger, audience, phone, browser, email, how often, and required with who made it so and when
- [ ] `TeamChannel`: team, kind (slack, webhook), its address or credentials encrypted, and `TeamSlackWorkspace` for the Slack app's encrypted token
- [ ] Every channel and webhook URL is checked with `validate_public_url` when it is saved and again when it is sent, and is posted with a short timeout, so a manager cannot point task servers at an internal address or hang a worker
- [ ] Channel URLs and the OIDC client secret are credentials: stored encrypted, never logged, and never returned whole by an endpoint
- [ ] `TeamDomain`: team, domain, verification token, verified_at, require_sso
- [ ] `TeamSSOConfig`: team, protocol, provider metadata, SCIM token hash
- [x] `TeamActivity`: team, actor, action, target, timestamp
- [x] The team is anchored on its owner. One helper answers "whose account does this teammate's team usage fall under" and returns the owner's user id

Everything in NewsBlur is keyed by user id (subscriptions, read state, classifiers, notifications, usage). The team reuses that machinery through its owner's user id, the account that pays. There are no hidden accounts.

What that means in practice:

- The owner's read state in a shared folder is the team's read state.
- Training on a team site or a team folder is the team's, kept on the owner's account. When the owner shares a site they already follow, its training, read state, name and mute so far become the team's.
- Listen, Ask AI and AI filter usage by any teammate is counted against the owner's account, with the teammate recorded for the breakdown.
- Slack, Teams and webhook posts are scored with the team's training on the site and its team folder.
- The owner sees team folders the same way every teammate does, under the team's top level folder, and keeps private folders beside it.

### Team folders: merged in at read time

The collision: a user's folders are one JSON blob (`UserSubscriptionFolders` in `apps/reader/models.py`), a folder is identified by its title, and a subscription belongs to exactly one user (`unique_together = ("user", "feed")` on `UserSubscription`).

- [x] Team folders live in team tables (`TeamFolder`, `TeamFeed`, `TeamFolderMember` in `apps/team/models.py`) and are written into nobody's blob, the owner's included
- [x] One function, `resolve_folders` in `apps/reader/folders.py`, returns a person's folders with their team's merged in as one more top level folder, so web, iOS and Android render them as ordinary folders. The functions that walk a folder tree have one implementation, shared with `UserSubscriptionFolders`
- [x] `load_feeds` and `load_feeds_flat` return the merged tree, and for a teammate a `team_folders` key (each team folder's id, path, read mode, audience, assignees, whether this person can edit) and a `team_sites` key. Old clients ignore both
- [x] A folder shared with chosen teammates is absent for everyone else, and a folder inside it can narrow that audience but not widen it
- [x] What a member may see is cached under the team's `folders_version`, which every change to the team's folders or members raises
- [x] Reorganize with AI (`apps/reorganize`) reads and writes only a person's own blob, so it never shows the AI, counts or changes a team folder. A team site someone files in a folder of their own stays where it is (`apps/reorganize/teams.py`): no proposal moves, mutes, unsubscribes from or adds one, no folder of their own takes the title of the team's top level folder, and an undo leaves what has moved to the team since as the team has it. A teammate reorganizes with the plan held through the team, runs are counted per person, and the sites an apply adds fit the room the team shares. The web tab shows team folders as locked (2026-12-02)
- [x] A member with a private top level folder named like the team sees the team's as "<team name> (Team)", stored on their seat so it does not shift
- [x] An account without Premium Pro pays nothing for any of this, and a Pro account on no team pays one indexed lookup
- [x] Every other server path that maps a folder to its sites uses the same function: river of a folder, mark a folder unread, folder RSS, the trainer, `load_folder_feed_ids` in `apps/analyzer/models.py`, `calculate_feed_scores`, folder auto mark read, classifier notifications, the briefing and IFTTT
- [x] The owner sees every team folder: an audience never leaves the owner out
- [x] Every endpoint that edits folders refuses a member's edit of a team path with "Managed by your team" and sends a manager's edit to the team tables: add, delete, rename and move for sites and folders
- [x] Every response that returns `folders` after an edit returns the merged tree, since the web redraws its folder list from it
- [x] `save_feed_order` strips the team's folder before saving, and does not count team sites as missing
- [x] A rename or move of a team folder carries along everything keyed by its path, through one helper that personal renames use too: folder scoped training, folder icons, folder auto mark read, collapsed state, classifier notifications, briefing sources and dashboard rivers
- [x] A manager's edit publishes `reload:feeds` to every teammate who can see the folder, which all three clients already handle

### Team sites: held on the owner's account, read through it

A team is its owner's account, so a team site is the owner's `UserSubscription`, with the owner's read state, counts, mute, title and training. A teammate holds nothing for it. For each request, one object answers which account serves each site for the person asking (`site_accounts` in `apps/team/accounts.py`): the owner's for a team site in a folder they can see, their own for everything else. A teammate may act on the owner's data for exactly those sites and for nothing else of the owner's.

- [x] A manager adds a site and the owner's account follows it, counted once in the team's 10,000 sites. Nothing is filed in the owner's own folders and nothing is posted on the owner's profile
- [x] The owner's team sites are never filed into the owner's own folders by cleanup, and are never deleted when the owner deletes a private placement, a private folder or "all sites"
- [x] The feed chooser never mutes a team site. A team site is muted from its own menu, for everyone
- [x] A feed merge moves the team's site to the surviving feed
- [x] "Move to team": the folder leaves the mover's blob and becomes a `TeamFolder` with the same sites. When a manager who is not the owner moves a site the owner does not follow, the manager's subscription, read state and training become the team's. When the owner already follows it, the owner's stay
- [x] The feed list gives a teammate the owner's rows for the team sites they can see, with one extra query, and hides their own copy of such a site while it is a team site
- [x] The river, unread story hashes (the apps' offline sync), a single feed, folder RSS and the read and saved story views read each site with the account that serves it, so a list mixing private and team sites is ordered, paged and filtered correctly
- [x] A request with no team sites runs exactly the commands it runs today
- [x] Team sites always use the owner's unread window, so one teammate's settings cannot shorten what another sees
- [x] Every way of marking read or unread acts on the account that serves the site: single stories, batches of hashes, a feed to a date, everything, reading through a blurblog, IFTTT, the API and the archive extension
- [ ] A change to a team site is published to every teammate who can see it, so stories and counts update in every open client
- [x] Each read records who made it (a Redis hash per story, kept 30 days) and when the site was last read by whom. Story payloads carry it as `team_reads`. No new endpoint
- [x] A teammate's own "Read stories" list holds what they read, team stories included
- [x] The feed list tells the client how many teammates read each team site, so it can ask before a bulk mark as read. A bulk mark as read on team sites moves read dates forward only and keeps an undo record for 7 days. One sent by an app version that cannot ask is shared like any other and can be undone from the Activity tab
- [x] Teammates' visits count as the owner's activity for fetching and counting, so team sites stay fresh while the owner is away
- [ ] The briefing, Listen, search, IFTTT, the archive assistant, clustering and trending treat a team site as the person's own to read

### Training, saved stories, notifications, names and view settings: one for the team

- [x] Training on a team site is saved on the owner's account whoever trains, and every teammate's stories and counts are scored with it. Two teammates training at once both keep their rules
- [x] Training scoped to a team folder is saved under the owner's path for that folder, whatever title the trainer sees on the team's top level folder
- [x] Nobody's global training applies to team sites: they are scored by their site training and their team folder training only
- [x] A team site's name, mute, auto mark read setting and custom icon are the owner's row's, changed by any teammate who can see the site
- [x] A story saved on a team site is saved for the team, with who saved it. A teammate's Saved Stories shows their own saves and the team's on sites they can see. Only saves made after a site joined the team are the team's
- [x] A save the team made on a site that later leaves the team stays the team's: it stays on the account that holds the team's sites, which lists, counts and can unsave it, nobody else sees it, a bulk delete of that account's own saves leaves it, and it is the team's for everyone again if the site comes back. A hand over carries these saves with the team's others to the new owner's account
- [x] A save made from outside the reader (IFTTT, the bookmarklet) of a team site's stored story is the team's, found by its address among the site's newest 500 stories; an address the person already saved on their own stays their own save
- [x] A team site's notification setting is one for the team, and is delivered to every teammate who can see the site through their own devices and email
- [x] View settings for team sites and team folders are kept per team, in a team table, and merged over a person's own

### Read receipts and personal modes

Built after shared mode. In these two modes each teammate keeps their own read state for the folder's sites, in a subscription of their own that is placed in none of their folders, while everything else about the site stays the team's.

- [ ] Switching a folder to read receipts or personal gives each teammate who can see it their own read state, starting from the team's so nobody wakes to thousands of unread stories
- [ ] Their counts are scored with the team's training
- [ ] Switching back to shared first makes the team's state everything any teammate who gets the folder has read, with the latest of their mark read dates, then drops those rows, and everyone reads the team's state again
- [ ] Those rows are never filed into a teammate's own folders and go when the teammate leaves

### Transfer, lapse and leaving

- [x] On an ownership transfer the team's sites, read state, training, saved stories, notification settings, names and view settings move to the new owner's account in the background, in chunks. Teammates keep reading through the previous owner's account until the move is done, and reads made during it are carried over
- [x] When a team lapses, teammates lose access on their next request. The owner's team sites are set aside, neither fetched nor counted against the owner's own plan, and come back as they were when the team is paid for again
- [x] Leaving a team leaves nothing of the team on the leaver's account. Their own copy of a site that was also a team site is theirs again, with the state it had
- [x] The owner cannot delete their account while the team has other members

### Premium Pro for teammates

The tier flags on `Profile` (`is_premium`, `is_archive`, `is_pro`) are read in more than 120 places, including database joins that set feed fetch priority (`Feed.count_subscribers` in `apps/rss_feeds/models.py`) and the profile the iOS and Android apps parse. An effective tier computed on the side cannot reach all of those, so a teammate carries the real Pro flags and a new table remembers what they had on their own.

Two things the first draft of this plan got wrong, found by reading the code:

- `setup_premium_history` cannot bring someone back down to their own plan. It only ever raises a tier, and tiers bought in the App Store, on Play or by gift exist only as the activation call made at the time. So the grant keeps a snapshot of the person's own tier and restores it.
- `deactivate_premium` mutes every site, not only the ones over the free limit. The person then picks their 64 in the feed chooser. The email sent when a seat ends has to say that.

The grant:

- [x] `TeamProGrant` in `apps/team`: one row per person holding team Pro, with their own tier at the moment they joined (free, trial, premium, archive, archive extra, pro), their own trial end if they were on a trial, and when the grant began
- [x] `grant_team_pro` sets the Pro flags on the teammate's `Profile` without calling `activate_pro`, so no welcome email, staff email or payment row is produced
- [x] The grant never writes `premium_expire`. That stays the teammate's own paid through date
- [x] On a new grant: the teammate's muted sites are reactivated up to what the team has room for, feeds are scheduled at Pro speed, and the archive backfill starts if they were not already on Archive
- [x] `release_team_pro` restores exactly the snapshotted tier if it is still paid for, restores a trial that is still running, and otherwise calls `deactivate_premium`
- [x] One row per person, removed when the seat ends, so team Pro is never snapshotted as someone's own tier

Guards on the existing premium code (`apps/profile/models.py` and `apps/profile/tasks.py`):

- [x] The `PremiumExpire` task skips anyone holding a grant and the owner of an active team
- [x] `deactivate_premium` on a grant holder lowers their snapshot to free and returns, so a store expiry cannot strip team Pro
- [x] `activate_premium`, `activate_archive` and `activate_pro` on a grant holder raise the snapshot and return. That one guard covers store receipts, gift redemption, Stripe webhooks and referral credit
- [x] The App Store renewal handler (`apps/profile/apple_subscriptions.py`) ranks a teammate by their own tier, so their renewal is not dropped as a cross tier purchase
- [x] Referral credit (`MReferral.award_credit`) is computed from the person's own tier
- [x] `can_register_oauth_application` accepts a grant

A seat's life:

- [x] none to active: an invite is accepted on an active team
- [x] active to ended: the teammate leaves or is removed, or the team lapses. Team Pro ends at once in every case, with one email
- [x] No grace state, no reminder emails and no dates to track. The grant row exists exactly as long as the seat is active on an active team
- [x] A teammate whose own plan ran out while they were on the team drops to free when the seat ends

A team's life:

- [x] `Team.paid_through` holds the end of the owner's paid period. The lapse cannot use `premium_expire`, which counts every payment as a year
- [x] `activate_team` and `deactivate_team` are the two functions billing calls. Deactivating releases every teammate's grant at once and sends one email to everyone. Activating grants again with fresh snapshots
- [x] The hourly task lapses teams and repairs overwritten flags, bills a month that is still open after it ended, tells staff of a month Stripe would not bill, finishes an own plan's turn to credit, and moves teams to new rates after their notice. It ends no grace and sends no reminders
- [x] The same beat task lapses a team whose `paid_through` has passed
- [x] If the owner's account is deleted, the team goes inactive and its teammates are released

A new teammate's own subscription:

- [x] On join, a Celery task calls `cancel_premium_stripe` and `cancel_premium_paypal`. Both stop renewal at the end of the paid period, with no refund, and leave the separate AI filter billing subscription alone
- [x] App Store and Play subscribers are found from their recent payment rows, shown a note on the join screen, and sent one email with the links to cancel
- [x] A lapsed team that comes back does not cancel anything again. Cancelling happens only on join

Shared allowances. The scope is the owner plus each teammate for the period they were on the team. Usage rows keep the teammate's own user id, which is the per teammate breakdown, so no field is added to any Mongo document.

- [x] Sites: one check in `apps/team/sites.py`, with the team row locked, wherever a site becomes active: adding a site, OPML import, batch subscribe, the feed chooser, unmute and `auto_activate`. A site any teammate already follows costs nothing
- [x] The count is distinct active sites across the team, exact when enforcing and cached for five minutes when displayed
- [x] Someone whose private feeds push the team past 10,000 can still join. Their sites beyond what fits are muted, newest first, and they choose which to keep in the feed chooser
- [x] Listen: the 10 hours a week are counted across the scope (`apps/listen/usage.py`), and the message at the cap names the team and its owner
- [x] Ask AI and transcription: counted across the scope (`apps/ask_ai/usage.py`)
- [x] Archive Assistant's 100 a day: counted across the scope (`apps/archive_assistant/models.py`)
- [x] Credits for natural language classifiers: everyone on an active team spends the owner's monthly credits, 100 for each person active on the team in the month and never fewer than 1,000 (see "Billing" below). Past them, a teammate's use is charged to the owner's Stripe customer once the owner has turned usage billing on, against the owner's spending limit, with the teammate recorded on each cost row
- [x] Only the owner can turn usage billing on for the team
- [x] When the team hits a shared limit, the teammate who hit it is told it is the team's limit and who to ask

Counting:

- [x] Paid subscriber counts and gauges (`apps/monitor/views/newsblur_users.py`, `apps/statistics/models.py`) leave grant holders out, and a new gauge counts team seats
- [x] Feed fetch priority follows the flags, so team sites are fetched at Pro speed

This is the riskiest integration in the plan. That code handles Stripe, PayPal, App Store and Play history and has a lot of special cases.

### Notifications

- [ ] Team rules are read from their own tables when a story arrives. A rule never writes a teammate's own setting, and no field is added to `MUserFeedNotification`
- [ ] Channel posts run once per story from the feed fetcher hook that calls `push_feed_notifications`, scored only with the team folder's classifiers

### Single sign-on and SCIM

- [ ] Today's login is username and password, plus native Apple and Google sign in (`apps/api/social_auth.py`), whose rule is that provider identities never link on email alone. SSO keeps the rule
- [ ] Linked identities are stored like `SocialIdentity`, whose `provider` column is only 16 characters, so either a wider value or a separate table
- [ ] Sessions last 10 years (`SESSION_COOKIE_AGE`) and the mobile apps authenticate with that cookie. SSO teams get a session length limit
- [ ] Deactivation deletes the user's sessions from Redis
- [ ] The apps sign in through the system browser and come back with a one time code, modelled on the native flow in `social_auth.py`
- [ ] Choose libraries after checking each is maintained. Candidates: `python3-saml` (needs xmlsec in the Docker image), Authlib for OIDC, `django-scim2` for SCIM

### Billing

The owner's account pays, so a team plan is one more plan on a `Profile`, next to Premium, Archive and Pro. It is billed by use: a monthly base, and an amount for each teammate other than the owner who reads at least one story that month. Team plans are sold through Stripe alone, on the web. Every team's month is the calendar month in UTC, from 00:00 UTC on the 1st to the next 1st (`apps/team/months.py`), and every boundary is worked out as a Unix time in UTC, never from the server's clock or anyone's time zone. Every amount is kept in cents. What shapes it:

- A team is started only from a payment Stripe confirms through its own API, the subscription active and its latest invoice paid, never from a notification's contents alone.
- Stripe can't move an existing subscription's billing date to a future 1st, so a team plan is always a new subscription made by Stripe Checkout and anchored to the next 1st, never a plan of the owner's own changed in place.
- Stripe opens each renewal as a draft invoice at 00:00 UTC on the 1st and charges it about an hour later. The month's teammates are added to that draft, so the new month's base and the month before's teammates are one charge.
- An invoice item made without naming the draft it belongs on waits for the customer's next invoice, a month late, so none is made that way.
- `premium_expire_from_payments` reads a payment row with no plan by its amount, and a charge of teammates alone can come to any amount. So every team charge's row names its plan and the period it paid for.
- Stripe charges a renewal some time after the period ends. A team that lapsed at the exact end of its period would tell everyone the plan had ended and then come straight back, so the hourly task lapses a team one day after `paid_through`.

One function for Stripe and staff comps:

- [x] `record_team_payment(user, plan, provider, paid_through, reference, paid_at, ...)` in `apps/team/billing.py`, called only on a confirmed payment. It creates or finds the owner's team, sets its plan and provider, moves `paid_through` forward, reactivates the team if it had lapsed, sets the owner's Pro flags, opens the span the payment paid for, links the agreement to the rates and sets the team's rate version
- [x] Payment notices from Stripe and PayPal are verified before they are acted on, for every plan. This needs each provider's signing secret in settings
- [ ] App Store and Play purchases are verified with the store before any plan starts, for every plan
- [x] It does not go through `activate_pro`, which would send the Pro welcome email and call back into the payment sync. The owner gets a team welcome email, and staff get the usual upgrade email with the team plan named
- [x] Someone who holds team Pro from another person's team and buys a team plan gets no second team. Their purchase is flagged to staff
- [x] New columns on `Team`: the billing provider and its reference, the pending owner and when the transfer was requested, and when the name was confirmed
- [x] `Profile.canonical` and the web globals carry the team plan, the person's role, the billing provider, the paid through date and any pending transfer, so every client can show the current plan

Rates and their versions:

- [x] `apps/team/rates.py` holds `RATE_VERSIONS`: for each version, both plans' base and teammate amounts in cents, the lookup key of the Stripe price that charges each base, and the moment the version is offered from. Version 1 is Premium Team at 4900 and 600 cents and Premium Team Enterprise at 7900 and 900. `offered_version()` is the newest version offered by team billing's clock, the one a new team agrees to and is sold at
- [x] No price id is kept in the code or the settings. `rates.base_price_id` finds the active Stripe price for a plan and version by its lookup key and keeps it for a day, and `Profile.stripe_price_plan` names the team plan of any price by its lookup key, at any version
- [x] `rates_in_force(team, month_start)` is the version a team is billed at in a month: the one its subscription began billing it at (`Team.rate_version`), and once its owner was told of a newer one, that one from the month it starts for them
- [ ] In Stripe's test and live modes, the Premium Team and Premium Team Enterprise products each have an active monthly price in USD, with the lookup keys `newsblur-premium-team-base-49` (4900 cents) and `newsblur-premium-team-enterprise-base-79` (7900 cents), the earlier team prices are archived, and the webhook endpoints send `invoice.created`

Buying through Stripe Checkout, anchored to the 1st:

- [x] `stripe_checkout` (`apps/profile/views.py`) hands a team plan to `stripe_billing.team_checkout`, which makes a Stripe Checkout session for a new subscription with `billing_cycle_anchor` at the next 1st at 00:00 UTC and `proration_behavior` `create_prorations`. Stripe charges the base prorated from the moment the team starts to that 1st, then renews it on every 1st. The session closes by that 1st, or a day after it opens when the 1st is further off (`expires_at`), so it can't start a subscription after its anchor
- [x] No team checkout opens in the 31 minutes before a 1st (`month_turning`), since Stripe keeps a session open for at least 30 minutes, and the refusal carries the 1st to try again from
- [x] A checkout needs the team dialog's agreement to this plan at the offered rate version (`agree_to_rates`) and a maximum team size, a whole number from 1 up, owner included (`choose_size`). It is refused below the seats the team holds (`seat_limit_below_seats`), and for a teammate taking the team over at any size but the team's own (`confirm_size`)
- [x] `TeamRateAgreement` records who agreed, to which plan and rate version, with both plans' rates as shown and the size chosen. Its id rides in the session's and the subscription's metadata, and the first payment that names it links it to the team and sets the team's size. A renewal changes neither
- [x] A first part month whose base is under Stripe's least charge still starts the team: a paid invoice with no charge counts as paid
- [x] `stripe_checkout` refuses a team purchase from a teammate who is not the owner, unless the owner asked them to take the team over, and from the owner of a team staff comp (`team_purchase_refusal`)

Stripe:

- [x] The Stripe loop in `setup_premium_history` skips the usage billing subscription and hands a team subscription's status and period end to `record_team_payment`
- [x] `stripe_signup` and `stripe_subscription_updated` know the team plans
- [x] The subscription deleted event and the invoice paid event are connected

Nowhere else:

- [x] PayPal, the App Store and Google Play sell no team plan. A team plan posted to `/profile/switch_paypal_subscription` goes back to the upgrade dialog with nothing asked of PayPal, an App Store or Play purchase of a team product starts nothing, and a payment on one of the retired PayPal team plans (`Profile.RETIRED_PAYPAL_TEAM_PLANS`) is recorded as its team plan's and gives no plan

The maximum team size:

- [x] `Team.seat_limit` is the team's maximum size, owner included, with no ceiling but the largest number its column holds (`Team.SEAT_LIMIT_COLUMN_MAX`), which clients are told as `max_seat_limit`. One rule reads a size (`Team.chosen_seat_limit`), for the checkout and for the owner's `POST /team/seat_limit`. `Team.set_seat_limit` changes it under the team row lock, refuses a size below the active seats and logs `seat_limit_changed`, for the owner and for staff alike
- [x] An email invite is refused (`team_full`, with `places_left`) when the active seats, the invites still waiting and the new ones pass the maximum. A join at the maximum is refused at `TeamInvite.accept` (`seat_limit`) with a message naming the owner
- [x] `Team.most_a_month_cents` is the base plus the teammate amount for every place but the owner's, at this month's rates, and nothing for a comp
- [x] A hand over keeps the team's maximum size, which the new owner confirms at checkout

Spans and seat stints:

- [x] A span (`TeamBillingMonth`) is the part of one UTC month that one owner's subscription paid the base for: from the later of the month's 1st and `Team.billed_since`, when that subscription began billing the team, to the next 1st, or to where another subscription began billing it, as a new owner's does on a hand over. One span per team and start
- [x] Only `record_team_payment` opens a span (`_open_span`), once for each paid period, in the month the period began in: from the purchase for a first part month, a team bought again after a lapse or a take over, and from the 1st for a renewal, whenever its notice arrives. A comp opens none, so no span opens without a paid base
- [x] A span keeps the plan it ends on, which a switch between the team plans inside it moves, and the rate version in force for its month when it opened, which its teammates are billed at
- [x] A seat stint (`TeamSeatStint`) is a time someone held a seat while the team was active. `Team.create_team` and `TeamInvite.accept` open one, and `TeamMember.mark_removed` and the deletion of an account (`apps/team/lifecycle.py end_seat_with_account`) close it. A lapse closes every open stint and a revival opens one for each seat (`deactivate_team`, `activate_team`), so days the team was off count for nobody

Who was active:

- [x] `TeamMonthlyReader` holds each teammate who read at least one story in a span, once, by a plain user id with their username at the time and their first read, so the row outlives the account. The owner, who pays for the span, has none
- [x] `TeamAccounts.note_reading` (`apps/team/accounts.py`) records a teammate's first read of a span in one transaction: the span on their seat (`TeamMember.active_month`) where it isn't yet, and their reader row, a duplicate ignored. Every other read compares the span with the seat the request already loaded and runs nothing, and `SiteAccounts.note_reading`, for an account on no team, is empty
- [x] Any story the teammate reads while on the team counts, on team sites or their own, read one by one: through `mark_story_hashes_as_read`, `UserSubscription.mark_story_ids_as_read`, `MSocialSubscription.mark_story_ids_as_read` and a blurblog they don't follow, a new share from the bookmarklet or IFTTT, and the archive extension. Marking a whole site, folder or everything read doesn't, nor does a story they had already read, which is looked up in one Redis round trip only while their span is unrecorded (`reads_a_story_first`)
- [x] The month is recorded before the story is marked read, so a read whose record fails stays unread for the client to send again. A new share records its month in the same transaction as the share (`reading_together`), and a share found already made in the span while the person held their seat records it (`note_share_found`)
- [x] A read counts in the UTC month that holds the moment the server records it, by team billing's clock (`months.now_unix`)

The month's bill:

- [x] `month_bill.span_bill` prices a span. Each reader who is not its payer pays the teammate amount times the seconds they held a seat inside the span, from their stints, over the seconds of the whole calendar month, kept to the cent with the fraction dropped, a first part month and a span a hand over cut short included. The span's total is rounded down to whole dollars, at the teammate amount of the plan the span ends on and the rate version it opened at
- [x] Stripe's `invoice.created` (`stripe_invoice_created` in `apps/profile/models.py`) only queues `BillTeamMonth` five minutes on, when the subscription paid for a span still open, so every read recorded before midnight has committed. It always answers Stripe with success, and costs an individual subscriber's renewal one lookup of open spans, which a partial index serves
- [x] `BillTeamMonth` (`month_bill.bill_ended_spans`) bills each ended, open span of that subscription under the span's row lock: one invoice item on the renewal draft, while it is still a draft, with the span as its period and a line such as "Active teammates, November: 2" in the owner's language, naming nobody. A total under a dollar adds nothing and closes the span as billed with nothing charged
- [x] A span is billed once. It is billed only while open, its item and any invoice of its own carry a Stripe idempotency key and the metadata `newsblur_team_span` naming the team and the span's start (`span_key`), and an item already carrying the key, on the draft or elsewhere, is adopted rather than made again
- [x] The hourly `TeamProGrants` is the backstop: a span still open two hours after it ended, its draft charged without it, is billed on an invoice of its own to the payer's card (`bill_spans_left_open`)
- [x] A span Stripe still refuses to bill three days after it ended is failed and tried no more, with what it comes to kept on it, and staff are told once (`TeamBillingMonth.staff_told_date`), to bill it by hand, set it open for the backstop, or waive it
- [x] The span records what billed it: the rate version and teammate amount, how many teammates and the cents charged, each teammate's share with the seconds they held a seat, and the Stripe invoice and item

The last month:

- [x] Cancelled: the subscription ends on the 1st (`customer.subscription.deleted`, `stripe_team_subscription_ended`), and the month's teammates are charged once, on an invoice of their own
- [x] Switched down to a plan of the owner's own: that plan's first invoice draft carries the team's last month
- [x] Lapsed after a failed renewal: the teammates are already on that invoice with the base, and Stripe's retries and a recovery collect both, with nothing billed again
- [x] Refunded in full, disputed, or its unused share refunded by staff (`end_team_now`): the open spans of that subscription, the one it cut short among them, are waived
- [x] Handed over: the old owner's span ends where the new owner's subscription began, and its teammates are charged to the old owner on an invoice of their own a few minutes after the hand over is settled (`settle_former_owners_plan`)
- [x] A comp has no spans, so nothing is billed

Payment rows and receipts:

- [x] `setup_premium_history` hands every Stripe charge to `apps/team/payments.py record_team_charge` first. A charge whose invoice has a line at a team plan's price, or a line naming a span, is a team's: it gets one payment row of its own, found again by the charge's id, and a `TeamCharge` with the invoice's lines in cents, read from every page of them (`all_invoice_lines`). Rows that name a charge stay out of the date dedupe, so two charges on one day are two rows
- [x] Two notices of one charge leave one row: both writers lock the account's profile row before they look for it
- [x] A team charge's row records what Stripe charged in whole dollars, and the plan and period its invoice names. A renewal is read by its base line, so one that also carries the month before's teammates pays for the month its base began. A charge of teammates alone names the plan of their line and the end of the span it billed, which ended before it was charged, so it buys no time of any plan, whatever its amount
- [x] `Profile.MONTHLY_PRICES` holds 29 alone, `Profile.team_payments()` finds team rows by their plan, and a payment on one of the archived team prices (`rates.RETIRED_LOOKUP_KEYS`) names its team plan
- [x] An own Stripe plan ended as credit when the team began billing (`TeamOwnPlanCredit`) has its rows end where it ended, once Stripe gives its invoices, which the hourly `TeamProGrants` tries until it does, so it is counted once and pays for no time after the team starts
- [x] The receipt (`apps/profile/views.py invoice`, `payments.team_receipt`) lists the base for its month, a switch's credit for the plan it left, each active teammate with the dates they held a seat and their share, the rounding, and any account credit that paid part of it, adding up to the charge. A month that was failed or waived shows as not charged. A charge whose unused share staff refunded says how much of the payment was refunded (`TeamCharge.refunded_cents`), and a payment refunded whole says it was refunded
- [x] A staff refund of the latest payment of an active team refunds the unused share of the team's latest charge, base and teammates on it alike, up to what the charge has left, and never a charge of teammates alone (`refund_unused_share`, `Profile.is_teammates_charge`). The team ends then and the month it cuts short is waived. The User Admin dialog shows the dollars refunded. The amount is decided once and kept (`TeamShareRefund`) before Stripe is asked, for that amount with a key and metadata named for the record. A later press reads the charge's refunds back first. It finishes with the refund Stripe made for the record whatever its age and whatever became of the team, and else with the kept amount, which is good for a day from when it was decided, as long as Stripe keeps the key (`SHARE_REFUND_KEPT_FOR`), and only while the team is still active, owned by the account and billed by the same subscription. Stripe is asked and the refund committed under the team's row lock, held through Stripe's answer, so a hand over or a dispute's notice waits for it. A kept amount whose team changed hands or ended is dropped and nothing more is refunded; one a day old that Stripe never refunded is dropped, and the press decides afresh for the charge staff pressed. So no interruption refunds twice. Then the team's own subscription, and no other, stops renewing, which each press on the charge and the hourly `TeamProGrants` try until Stripe confirms it (`stop_share_refund_renewals`)
- [x] The renewal notice, the welcome email and the request to take a team over state the base and the amount for each other teammate who reads a story that month

Credits by active teammates:

- [x] `ai_credits.monthly_credits` gives the owner of an active team `team_credits`: 100 for each person active (`MONTHLY_CREDITS_PER_TEAMMATE`), never fewer than 1,000 (`MONTHLY_CREDITS_PRO`), reusing the team lookup `credits_profile` makes (`Profile.credits_team`)
- [x] People are counted by UTC month (`apps/team/credits.py active_people`): the owner, and every other teammate with a reader row in that month. The owner's credit month is their own calendar month, so it is sized for the busiest of the UTC months that overlap it so far and the UTC month just before them (`counted_months`), and never drops inside it, east or west of UTC
- [x] Each month's readers are cached for five minutes beside a version of them, and a teammate's first read replaces the version once it has committed (`forget_readers`), so the credits grow at that read and a count made before it is never served after it
- [x] The owner of a lapsed team has their own plan's credits again, and after a hand over the new owner counts once and the old one as a teammate

Rate changes:

- [x] A rate change is a later version added to `RATE_VERSIONS`, with its lookup keys and the moment it is offered from, and nothing else: the hourly `TeamProGrants` runs `apps/team/rate_changes.py move_teams_to_offered_rates`
- [x] It emails the owner of each active team Stripe bills below the offered version once, under the team's row lock, and records the version, when the email went and the first 1st at least 30 days after it (`Team.rate_notice_version`, `rate_notice_date`, `rate_change_month`, `change_month_after`). A team whose email isn't sent is tried the next hour, staff are told once of an owner with no email address, and a comp never moves
- [x] In the month before the change, `stripe_billing.move_base_for_renewal` moves the subscription's base to the new price without proration (`Team.rate_price_moved_date`), so the 1st's renewal charges the new base. The month before's teammates on that invoice keep the rates their span opened at
- [x] A first payment, a team bought again and a take over set the team's version to the one its buyer agreed to, and clear any notice (`_start_rate_version`)
- [x] A switch between the team plans in the month before the change is made from the base the month was paid at, and the new plan's base then moves to the new rates for the renewal

Lapse and return:

- [x] Only a confirmed payment moves `paid_through`. A renewal Stripe has not charged, past due or failed, changes nothing
- [x] The hourly task lapses a team one day after `paid_through`
- [x] A Stripe payment that recovers brings the team back through `record_team_payment`
- [x] A full refund or a dispute ends the team at once
- [x] After a lapse the owner's own account goes through the normal `PremiumExpire` window

Switching:

- [x] An owner on Premium, Archive or Pro through Stripe buys a team plan on a subscription of its own. Once its first payment lands, `StopRenewalsMadeBefore` ends their own subscription at once with its unused part a credit on their Stripe balance (`stripe.Subscription.cancel` with `prorate` and `invoice_now`), which pays toward the team's invoices, and they have no own plan to go back to when the team ends. An own PayPal plan stops renewing and runs to the end of its period
- [x] Team and Enterprise switch both ways at once on the subscription that bills the team (`stripe_billing.switch_team_plan`), with `proration_behavior` `always_invoice`, so Stripe charges or credits the difference in the base for the rest of the month now, and the subscription keeps its 1st
- [x] The switch posts the rate version the owner was shown (`agreed_rate_version`). One that is missing or isn't in force for the team this month changes nothing in Stripe and sends the owner back with `rates_changed`, and a switch that goes through is charged at that version
- [x] A card Stripe declines leaves the team on its plan (`payment_behavior` `error_if_incomplete`) and sends the owner back with `card_declined`. After any Stripe error, a switch to a plan of the owner's own that was waiting for the month's end is scheduled again, and staff are told if Stripe refuses that
- [x] Switching from a team plan to a plan of the owner's own keeps the team until the paid month ends, then starts that plan, through a Stripe subscription schedule. `Team.pending_plan` shows the owner what is coming
- [x] Cancelling outright runs to the end of the paid month, and the team row is kept

Ownership transfer:

- [x] `transfer_ownership` is a request, not a swap. It records the pending owner, and the request runs out after 7 days. The owner can cancel it and the pending owner can decline it, and it ends if the pending owner leaves the team
- [x] The pending owner accepts by buying the team's plan through Stripe Checkout, agreeing to the rates sold now and confirming the team's maximum size. `record_team_payment` then completes the transfer in one transaction: roles swap, the team's plan, provider, reference, paid period and rate version become the new owner's payment's, and the team never lapses in between
- [x] Only the pending owner of a team may buy a team plan while holding a seat on it
- [x] Nobody's grant is released and nobody's flags change at the handover. The new owner's grant becomes an owner's, with the end of their own plan recorded. The old owner's becomes a teammate's, remembering the plan they have on their own, never the team's
- [x] A team plan's payments count toward the expiry of the account that owns the team and nobody else's, so the old owner's team payments do not become a plan of their own
- [x] The old owner's Stripe subscription stops renewing, and `refund_unused_month` refunds them the unused part of the base they paid for the rest of the month: from each paid invoice of the subscription since the month before, a switch's credit counting against it, with every page of its lines read before anything is refunded. A disputed payment gives nothing back, a renewal's teammates are never refunded, and each charge gives back no more than its own share. A base the account credit paid goes back onto the old owner's Stripe balance as one credit, made once. A switch down's credit counts first against what the cards paid, and what is left of it lowers what goes back onto the balance, so the two together never come to more than the unused base. A try Stripe fails before anything went back waits in its record (`TeamHandOverRefund`) and is tried again each hour (`retry_hand_over_refunds`). The day's limit lives in the claim every try takes (`_try_hand_over_refund`), so no try starts a day or more after the hand over, whoever asks, and a record still waiting past it goes to staff once. When only part goes back, the transfer stands and staff are told at once what went back and what didn't
- [x] The old owner pays for the teammates who read before the hand over, on their own span, and the new owner for those who read after it, the old owner among them
- [x] The old owner's later payment notices do nothing to the team
- [x] A comped team is handed over on acceptance with nothing to pay, and stays comped
- [x] The shared allowances, AI filter billing and the nightly expiry exemption follow the new owner

Staff:

- [x] The staff User Admin dialog (`media/js/newsblur/reader/reader_admin.js`) gets a team block: the maximum team size, up to the largest the server takes, plan, comp a team with no payment and no lapse date, and end a comp
- [x] A staff refund of an owner's latest team payment refunds its unused share and ends the team now

What clients read (`apps/team/client_billing.py`):

- [x] No client holds a price, a rate, a limit or a sentence the server can say. Money is cents with its currency, every time is a Unix time in seconds shown in the reader's own zone, and a month is named as `"YYYY-MM"` on the UTC calendar
- [x] Every signed in account's profile, and the web page, carry the rates sold now (`team_rates`, with `max_seat_limit`) and the web address where team plans are bought and managed (`team_plans_url`): the Billing tab for the owner of an active team, and the upgrade dialog's "For teams" row for everyone else
- [x] `GET /team/` gives the owner alone `billing` (`owner_billing`): who bills the team, this month and the part of it the owner pays for, the period paid through and the newest payment, a waiting switch, both plans' rates in force this month and as sold now, the most a month can cost, who has read so far with what each costs if they stay to the month's end, last month's bill and its state, who agreed to the rates and when, and newer rates coming. Managers and members get no billing and no amount
- [x] `transfer` gives everyone on the team what taking it over costs at the rates sold now, with the rate version and the size its checkout must post, and nothing to pay for a comp (`transfer_terms`)
- [x] The web page carries `team_month_turning`, the next half hour before a 1st, and `team_purchase_refusal`, the server's own sentence for a refused checkout or switch, for any reason it gives (`PURCHASE_MESSAGES`) and for no other
- [x] `/profile/payment_history` gives a team owner's next invoice its base for next month and an estimate of this month's teammates so far (`next_invoice_terms`)

The web dialog:

- [ ] The two team cards get their own buttons, since they sit beside the plan ladder and a Pro reader can also start a team
- [x] The Billing tab is the owner's alone: the plan and its rates, the last payment with its invoice, paid through, a waiting switch, newer rates, who agreed, this month's teammates so far with their amounts, last month's bill, and the maximum team size with Save, the most a month can cost at the size typed, and a refusal in the server's words. Managers and members have no Billing tab, even from a payload that carried billing
- [x] The page after checkout waits for the team to exist, then opens the team dialog asking for its name

The apps:

- [x] iOS, macOS and Android show the owner the same Billing tab, read only, with "Team plans are managed on the web" and a button that opens `team_plans_url`. A paid take over opens the web too, and a comp is accepted in the app. The apps sell no team plan

### Rules from CLAUDE.md that apply to every step

- New tables only, so migrations stay backward compatible. Anything that later touches a hot table starts with a `lock_timeout`.
- New Mongo fields are added in one deploy and written in the next.
- Code that runs inside Celery needs `make celery` as well as `make deploy`.
- All new interface text goes through the localization API.
- Web screens are checked in Light, Dark, Warm and Gray. The Warm and Gray stylesheets are edited by hand, with targeted edits only.
- Android screens are checked in light, dark and black, with colors centralized for Sapia.
- New iOS files are Swift.

## Build order

One step at a time, one agent at a time, each ending in passing tests and a commit. Steps 5 to 9, the core, are built on the server and the web first, and each web screen goes on localhost so it can be looked at and changed. Once the core works on the web, the iOS, macOS and Android screens are built for every step so far, along with buying a plan from each client. From then on a step with screens is built on the server, then the web, then iOS and macOS, then Android.

Core:

- [x] 1. `apps/team`: teams, members, roles, invites, join links, seat limit, activity log
- [x] 2. Premium Pro for teammates, shared allowances counted against the owner, and the fall back to a person's own plan the moment a seat ends
- [x] 3. Billing on the server: the two team plans on the owner's account through Stripe, plan switches, lapses, ownership transfer, staff controls
- [x] 3b. Buying a team plan from the web upgrade dialog: the "For teams" cards at the rates the server sells, and a start step with the maximum team size, the most a month can cost and the agreement to the rates, going on to a Stripe Checkout anchored to the 1st
- [x] 3c. Billing by use (decided 2026-12-02): on the server, the base and the active teammates on one Stripe subscription renewing on the 1st, who was active each month, the maximum team size with no limit of 10, credits by active teammates and rate changes after a notice; on the web, the Billing tab with the rates, this month's active teammates, last month's bill and the most a month can cost; and on iOS, macOS and Android, a read only Billing tab, and "Team plans are managed on the web" in the premium screen with a link to the web
- [x] 3d. Reorganize with AI for a team (decided 2026-12-02): a team run for the owner and managers over the team's folders and sites, its listing and 7 day undo in Activity, and the team's room for sites shown before a run (server and web; the apps have no Reorganize screen)
  - [x] Server: what a team run covers and the team's room, the team's one proposal, making and revising it, the apply for everyone, the 7 day undo, and what the dialog and Activity are told of both
  - [x] Web: the Reorganize dialog for a team (the choice beside "My folders", the review, the second manager's screens, confirm, applied and Undo)
  - [x] Web: the reorganization and its undo in the team dialog's Activity, with Undo
  - [x] iOS and macOS: the reorganization and its undo in Activity, with Undo
  - [x] Android: the reorganization and its undo in Activity, with Undo
  - [x] iOS and macOS: the team's run in the app's Reorganize screens (the choice beside "My folders", the team's Set up and locks, the review, the second manager's screens, confirm with the team's room, applied and Undo), and the team's folder shown locked in a teammate's own Set up
  - [x] Android: the same, built and unit tested on both flavours
  - [ ] A look at the team's run on an Android device, and at the iPad and the Mac app
- [ ] 4. Shared dialog pieces from Preferences, the team dialog with Members and Billing tabs, the join screen, the upgrade dialog row and callouts (web, iOS, Android)
  - [x] Web: the shared dialog pieces, the team dialog with Members, Activity and Billing tabs, the staff Team section, Team in the settings menu and the dashboard list
  - [x] Web: the join screen, the upgrade dialog row with Stripe and PayPal, the contact form, callouts
  - [x] iOS and macOS: the team dialog with Members, Activity, Folders, Coverage and Billing, the join screen, and the "For teams" row in the premium screen with buying through the App Store
  - [x] Android: the same screens, with buying through Google Play
  - [x] iOS, macOS and Android: the callouts for an account on no team (the line on the Premium Pro card, "Share this folder with a team" in the folder menu)
  - [ ] A look at the team dialog on a Mac, and a purchase made in each store's test setting once the products of step 3b exist
- [ ] 5 to 9. The core: team folders, read status, assignments and coverage, with team sites held on the owner's account and read through it. On the server and the web first, in these parts:
  - [x] a. Team folder tables, the merged folder list, team folders in both feed list responses
  - [x] b. Every other folder caller on the merged list, and the owner sees every folder
  - [x] c. Team sites on the owner's account: adding and removing sites, team folder editing, guards on the personal folder endpoints, merged folders in edit responses, the guards on the owner's account, feed merges
  - [x] d. "Move to team"
  - [x] e. Site accounts, the feed list and counts
  - [x] f. Reading team sites: the river, unread hashes, a single feed, folder RSS, scoring with team training
  - [x] g. Marking read and unread, who read it, live updates to teammates, bulk reads with undo
  - [x] h. The other reading surfaces: briefing, Listen, search, IFTTT, archive assistant, blurblogs, clustering, trending
  - [x] i. Team wide training, mute, names, auto mark read and icons
  - [x] j. Team wide saved stories, notification settings and view settings
  - [x] k. Transfer, lapse and revival, leaving, account deletion
  - [x] l. Team folders on the web: the tinted team section, locks and menus, the Folders tab with each folder's settings inside it, "Move to team"
  - [x] m. Read status on the web: banner, "Read by" pills and line, the mark as read confirmation and Undo
  - [x] n. Coverage on the server and the web
  - [x] o. Read receipts and personal modes on the server
  - [x] p. The read mode cards and receipt counts on the web
  - [x] q. iOS and macOS for all of the above: the team's section of the feed list, its menus and "Move to team", the banner, "Read by", marking with its confirmation and Undo, a folder's settings with its read mode, and Coverage
  - [x] r. Android for all of the above
  - [x] s. iOS, macOS and Android: choosing a team folder's icon and the "One for the team" group in a folder's settings
- [ ] Sort by relevance, on the server and the web first, in these parts (the AI matching parts after the AI credits work is on main and merged in; team relevance after parts i and j):
  - [x] S1. `apps/relevance`: profiles, presses and signals, and the gate that costs other accounts nothing
  - [x] S2. More and Less: the endpoint, the history, each story's press in story payloads
  - [x] S3. Learning from reading, saves and shares, and each person's removable contributions
  - [x] S4. The profile builder: examples, similarity on the stored story embeddings, site habits
  - [x] S5. The scorer and its cache: floors from presses and training, the five cuts, reasons
  - [x] S6. Scoring new stories as they are fetched, for accounts that use relevance
  - [x] S7. The relevance river: tiers, stable paging by cursor, hidden stories in the bottom group, counts
  - [x] S8. A press moving similar stories below the reader, with Undo
  - [x] S9. Interests learned from presses, editable
  - [x] S10. AI matching on the band the local score cannot place, with credits
  - [x] S11. Why, the learned screen's data, edit and reset
  - [x] S12. Rescoring when training changes, and measuring before launch
  - [x] W1. The order control and the screen for accounts without the plan
  - [x] W2. Group headers, collapse, paging, mark read on scroll, first run states
  - [x] W3. More and Less on rows, in the open story and in the menu, with Undo and moving rows
  - [x] W4. Why and "What relevance has learned"
  - [x] W5. Interests in "What relevance has learned", the line for AI matching at rest, and the interests Why names
  - [x] T. Team relevance: the team's profile on the owner's account, mixed lists, who taught what, transfer
  - [x] I1 to I3. iOS: the order and groups, More and Less, Why and "What relevance has learned"
  - [x] I4. iOS: the first run card, a new story placed in its group in an open list, a look on the iPad, and a Mac build
  - [ ] I5. A look at relevance in the Mac app itself
  - [x] I6. iOS lists in relevance order: the list starts at its top after Refresh, a placed story is scrolled to in the card and grid layouts, and the iPad does not open the first story by itself
  - [x] A1 to A3. Android: the order and groups, More and Less, Why and "What relevance has learned", and the first run card
  - [x] A4. Android: a new story placed in its group in an open list
  - [x] P1. AI matching's flat price on the server (1 credit for every 20 stories), with learning and rewriting interests free
  - [x] P2. The price on the web's rate card and in "What relevance has learned", then on iOS and Android
- [ ] 10. Web Push and the other notification groundwork
- [ ] 11. Team notification rules, the checkup grid, test notifications (web, iOS, Android)
  - [x] S2 to S7. Server: a rule on a folder or a site, each teammate's own choices, the owner's limits, sending with summaries, the checkup and test notifications, rules through folder changes, and the estimate of how many a rule would send
  - [x] W1. Web: the Notifications tab of the team dialog, with who won't get them, the checkup by folder or by channel, the rules, the limits and "Send a test"
  - [x] W2. Web: the rule editor in a folder's and a site's settings, the Folders list line, "Notifications for the team" in the menus, and the line on a team folder's banner
  - [x] W3. Web: "Set by your team" with a teammate's own choices, "Also notify me", "From your team", "Your checkup", and the card that asks for the browser's permission in a click
  - [x] I1 to I3. iOS: the same three, looked at on the iPhone simulator
  - [x] A1 to A3. Android: the same three, built and unit tested on both flavours
  - [ ] A look at A1 to A3 on an Android device
  - [ ] A look at I1 to I3 on the iPad and in the Mac app
- [ ] 12. Slack and webhook channels (Microsoft Teams comes with its app in step 25)
  - [x] C1 to C4. Server: a team's channels with webhooks signed, retried and paused when they keep failing, Slack through "Add to Slack" with the channel picker and what Slack's errors and events do, and rules posting their stories to channels as they come or in summaries, within the two channel limits
  - [x] W4, W5. Web: the Channels group with webhooks and Slack, "Also post to" in the rule editor, "Which folders post here?", and the channel limits
  - [x] I4, A4. iOS and Android: a team's channels shown with their state and a link to manage them on the web, "Also post to" in the rule editor, the channel limits, and the Activity sentences
  - [x] C5. Server: "Add to Slack" started from an app's browser sheet and finished by the app that started it
  - [x] I5, A5. iOS and Android: connecting and managing channels in the apps, as the web does (decided 2026-12-08)
  - [ ] The owner registers the two Slack apps and sets `TEAM_CHANNEL_KEYS` and the four Slack values
  - [ ] A look at every channel screen against a server with a channel key and the development Slack app (they are drawn from sample answers so far), and at A4 on an Android device
- [ ] 13. Team training and notifications on team training (web, iOS, Android)
  - [x] S1. Server: a teammate's own bells on team sites
  - [x] S2. Server: who last set each rule of the team's training
  - [x] S3. Server: what the team's training likes where a Focus rule is made, and which training a Focus rule uses
  - [x] W1. Web: the trainer says the training is the team's, who set each rule, and which liked rules send the team's notifications
  - [x] W2. Web: under the "Only Focus stories" card, what the team's training likes there, with a link to change it
  - [x] I1. iOS and macOS: the same in the trainer and the rule editor
  - [x] A1. Android: the same in the trainer and the rule editor
  - [ ] A look at A1 on an Android device, and at I1 on the iPad and in the Mac app
  - [ ] The two screenshots of section 7, once the demo team has training to show
  - [ ] A natural language classifier's setter by name, in the release after this one (its document gains the field in this one)
- [ ] 14. Single sign-on: domains, SAML, OIDC, account linking, require SSO, sessions
  - [x] Server: the Premium Team Enterprise gate and verified domains, the list of sessions, OpenID Connect with the owner's test sign in, who the person is with their account, seat and proofs, sign in by work email with the apps' handoff, Require single sign-on, the session length and signing out at a removal, closed accounts, and the personal email
  - [x] Server: SAML 2.0, with encrypted assertions
  - [ ] The owner puts the SAML key pair in the secrets (the SAML piece's report names the setting)
- [x] 15. SCIM provisioning
  - [x] Server: a team's identity provider adds and removes teammates through SCIM
- [ ] 16. The Security tab and the SSO login flow (web, iOS, Android)
  - [x] W1 to W3. Web: the sign in pages and the button on the login forms, the Security tab (domains, the provider, the test sign in, joining, Require single sign-on, sessions and SCIM), the personal email card and Account row, and the Leave and Remove questions
  - [x] I1 to I4. iOS and macOS: the sign in, the Security tab, and outside it the Activity sentences, the Remove and Leave questions, the personal email in the Members tab and in Preferences, and the line a member reads
  - [x] A1 to A4. Android: the same four, built and unit tested on both flavours
  - [ ] A look at A1 to A4 on an Android device
  - [ ] A look at I2 to I4 on the iPad and in the Mac app
  - [ ] A sign in and the Security tab against a team with a real identity provider (every Premium Team Enterprise state is drawn from sample answers so far)

Extensions, in the order of the sections above, each on all three platforms where it has a screen:

- [x] 17. Reading together (section 11)
  - [x] S1. Server: a team's state of a story (its claim, assignment, status, must read, reactions and comment count), read with each page of stories, at no cost to an account on no team or to a team that has never used it
  - [x] S2. Server: claiming a story, its status, reactions, and must read with who acknowledged it
  - [x] S3. Server: comments private to the team, with the teammates a comment mentions, the thread given with each story, and each change sent to open clients as it happens
  - [x] S4. Server: a notice for a mention and for a story sent or assigned to someone, by each person's own choices and limits
  - [x] S5. Server: mentions in Slack
  - [x] S6. Server: assigning a story to a teammate with a due date, and sending one from the share menu
  - [x] S7. Server: a team's saved story keeps every teammate's highlights and tags and says who made each highlight, and the team's note
  - [x] S8. Server: the team's board of saved stories
  - [x] S9. Server: the list of what teammates shared
  - [x] S10. Server: who is reading a team folder now
  - [x] S11. Server: "While you were out"
  - [x] W1 to W5. Web: the story's team state on rows and in the open story, comments and mentions, sending a story to a teammate, the board and the team's shares, presence and "While you were out"
  - [x] I1 to I3. iOS and macOS: the same
  - [x] A1 to A3. Android: the same
- [x] 18. Coverage and schedules (section 12)
  - [x] S1. Server: a folder's timetable, and who is on duty for it at any moment
  - [x] S2. Server: a rotation among a folder's assigned teammates
  - [x] S3. Server: time off, with teammates covering
  - [x] S4. Server: "Whoever is on duty" as the people a notification rule reaches
  - [x] S5. Server: how long each team folder's stories wait for a first read, counted each night, in Coverage and as a 12 week trend
  - [x] S6. Server: the notices of schedules (covering, a rotation's turn, a handoff note, an escalation, an unread folder), by each person's own choices
  - [x] S7. Server: escalation when nobody reads a story
  - [x] S8. Server: handoff notes
  - [x] S9. Server: the alert when a folder goes unread for the team's number of days
  - [x] S10. Server: the weekly coverage report by email
  - [x] W1 to W5. Web: the schedule in a folder's settings and who is on duty, time off, "Whoever is on duty" and escalation in rules, handoff notes, and the numbers and choices
  - [x] I1 to I3. iOS and macOS: the same
  - [x] A1 to A3. Android: the same
- [x] 19. Alerts and delivery (section 13)
  - [x] S1 to S10. Server: 15-minute batching (`min_15`), per-teammate & team quiet hours + rule active-hours schedules (hold & flush as summary; only escalations and PagerDuty/Opsgenie bypass quiet hours), duplicate story clustering (`sCL:` cluster + canonical URL + normalized title, 6h window, team toggle ON by default), dedicated `TeamKeywordAlert` keyword & spike rules (phrase/regex, folder scope, sliding-window spike + cooldown), broken feed alerts (>=24h fetch/page exceptions or >=max(7d, 3x interval) silence for >=4/mo feeds, once per outage, auto-resolve), Discord/Telegram/Google Chat/PagerDuty/Opsgenie/Email list channels (sealed credentials, email verification + RFC 8058 unsubscribe), persisted 50-row/14-day channel delivery log + manual Replay, Slack interactive buttons (`Mark read`, `Claim`, `Save`, `Open in NewsBlur`, matched by Slack email, in-place `chat.update`)
  - [x] Flat-team permission alignment across Steps 1 to 18 (drop Manager role & `members_edit_folders` toggle; all active teammates have full team & billing permissions)
  - [x] W1 to W5. Web: 15-minute frequency & rule active-hours editor, quiet hours (team & personal), keyword & spike alerts, broken feed alerts & dedup toggles, new channel providers & delivery log + Replay
  - [x] I1 to I3. iOS and macOS: the same
  - [x] A1 to A3. Android: the same
- [x] 20. Digests and reports (section 14)
  - [x] S1 to S9. Server: team branding (Pillow-sanitized logo upload/URL, `#RRGGBB` accent color, custom sender name) & Premium Team Enterprise-only White Label (strips NewsBlur branding & links from digests, reports, public pages, RSS feeds, and intranet widgets); scheduled external/internal email digests (`TeamDigest`, `TeamDigestRecipient`, `TeamDigestSend`, `TeamDigestEvent`) with 3 layouts (`magazine`, `compact`, `executive` with AI summary), live preview, direct recipient add + RFC 8058 one-click unsubscribe, signed open pixel & click redirect stats; shared AI-written daily team briefing (`TeamBriefing`, optional email to teammates, LLM usage recorded under owner, graceful fallback when AI credits paused); weekly report JSON + native PDF 1.4 / Excel `.xlsx` / CSV downloads; per-folder independent publishing toggles (`TeamFolderPublish`) for Public read-only page, RSS 2.0 & JSON Feed 1.1, and iframe/JS intranet widget (`auto`/`light`/`dark`, rotatable unguessable tokens, strict privacy boundary excluding comments/claims/member names)
  - [x] W1 to W5. Web: Digests & Reports tab (`team_digests.js`, `assetmodel.js`, `reader_team.js`, `reader.css` Light/Sepia/Dark/Black) with Team branding & Enterprise White Label, Digest builder + sandboxed preview + open/click stats, Daily AI team briefing reader & settings, Weekly report PDF/Excel/CSV downloads, and per-folder Publish & Share controls + Folders tab quick-link
  - [x] I1 to I3. iOS and macOS: `TeamDigests.swift`, `TeamDigestsView.swift`, `TeamActivityLog.swift`, `TeamDigestsTests.swift` wired into `TeamDialogView.swift`
  - [x] A1 to A3. Android: `TeamDigests.kt`, `TeamDigestsViews.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`), `TeamActivityText.kt`, `Test_TeamDigests.kt` wired into `TeamDialogActivity.kt`
- [x] 21. Sources (section 15)
  - [x] S1 to S10. Server: Team Library (`TeamLibraryEntry`, team folder feeds + teammate-submitted sites, one-click Add to folder, private feeds strictly excluded) & flat-team Site Suggestions queue (`TeamSiteSuggestion`, any teammate can suggest, approve & add, or dismiss); Team Newsletter Addresses (`TeamNewsletterAddress`, default team address + per-folder rotatable addresses routed directly into team folders via `EmailNewsletter.receive_newsletter`); Page Change Watchers (`TeamPageWatcher`, SSRF-safe scheduled fetch + optional CSS selector + HTML diff stories) & Shared Web Feeds (`apps/webfeed/views.py` direct team-folder subscribe + share-to-team); Google Alerts RSS/OPML bulk import & Team Folder OPML 2.0 import/export (XXE-safe, private feeds excluded); 5 curated Starter Folders (`security_advisories`, `regulators`, `tech_press`, `ai_engineering`, `finance_markets`) & Discover-powered folder-based suggested sites; Reddit/YouTube/podcast source normalization & team-searchable podcast/video transcripts (`TeamStoryTranscript`, folder-visibility scoped with timestamped snippets)
  - [x] W1 to W5. Web: Sources tab (`team_sources.js`, `assetmodel.js`, `reader_team.js`, `reader.css` Light/Sepia/Dark/Black) covering Team Library & Suggestions, Newsletter Addresses, Page Watchers & Shared Web Feeds, Google Alerts & OPML Import/Export, Starter Folders & Folder Suggestions, Reddit/YouTube/Podcast adder & Transcript Search
  - [x] I1 to I3. iOS and macOS: `TeamSources.swift`, `TeamSourcesView.swift`, `TeamActivityLog.swift`, `TeamSourcesTests.swift` wired into `TeamDialogView.swift`
  - [x] A1 to A3. Android: `TeamSources.kt`, `TeamSourcesViews.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`), `TeamActivityText.kt`, `Test_TeamSources.kt` wired into `TeamDialogActivity.kt`
- [x] 22. Search and AI (section 16)
  - [x] S1 to S9. Server: Shared AI prompt filters (`apps/team/prompt_filters.py`, reusing `MClassifierPrompt` under team owner's canonical folder key with strict folder-visibility scoping); Ask AI across a team folder (`apps/team/folder_ask.py`, `TeamFolderAskHistory`, 7/14/30d grounded story citations & shared visibility-scoped history) & team-shared story translation (`TeamStoryTranslation`, 20 languages, team cache avoids double-charging); Unified Team Archive Search (`apps/team/search_trackers.py`, stories + transcripts, visibility-scoped & private-feed isolated), Shared Saved Searches (`TeamSavedSearch`), and Company/Person/Topic Entity Trackers (`TeamEntityTracker` with word-boundary aliases & live match counts); Pooled AI Usage & Pooled Listen Hours per-teammate breakdown (`apps/team/usage_breakdown.py`); Bring Your Own AI Key (`apps/team/ai_keys.py`, `TeamAIKey` Fernet-encrypted write-only storage for Anthropic/OpenAI/Google Gemini/xAI with Test Key & automatic team LLM routing)
  - [x] W1 to W5. Web: Search & AI tab (`team_search_ai.js`, `assetmodel.js`, `reader_team.js`, `team_story_view.js` inline team translation, `reader.css` Light/Sepia/Dark/Black)
  - [x] I1 to I3. iOS and macOS: `TeamSearchAI.swift`, `TeamSearchAIView.swift`, `TeamActivityLog.swift`, `TeamSearchAITests.swift` wired into `TeamDialogView.swift`
  - [x] A1 to A3. Android: `TeamSearchAI.kt`, `TeamSearchAIViews.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`), `TeamActivityText.kt`, `Test_TeamSearchAI.kt` wired into `TeamDialogActivity.kt`
- [x] 23. Admin and security (section 17)
  - [x] S1 to S10. Server: Flat-team Owner + Member preserved (no extra roles or free viewer seats); Team Groups with folder-access sync (`TeamFolderMember.KIND_AUDIENCE`) + Enterprise IdP/SCIM group sync & Client Workspaces + Preselected folders/groups at invite time (`apps/team/groups_workspaces.py`, `TeamGroup`, `TeamGroupMember`, `TeamGroupFolder`, `TeamWorkspace`, `TeamInvite.folder_ids`/`group_ids`); Premium Team Google Workspace & Microsoft Entra OIDC presets + Built-in RFC 6238 TOTP 2FA with Fernet-sealed secrets, 8 SHA-256 recovery codes, replay guard, and team-wide `require_two_factor` policy (`apps/team/auth_security.py`, `UserTwoFactor`); Usage Dashboard for all active team plans + Enterprise-only Audit Log CSV export, SIEM JSON/CEF webhook streaming (`TeamSIEMStream`, SSRF guard, Fernet write-only token), Sign-in History (`TeamSignInEvent`), IPv4/IPv6 CIDR IP Allowlist, Data Retention policy & daily `EnforceTeamDataRetention` Celery task, and Full Team Export `.zip` (`apps/team/compliance.py`, `0061_team_admin_security.py`)
  - [x] W1 to W5. Web: Groups & Workspaces tab, Usage tab, upgraded Security & Compliance tab, and Invite preselection widget (`team_admin_security.js`, `assetmodel.js`, `reader_team.js`, `reader.css` Light/Sepia/Dark/Black, `node/tests/team_admin_security.test.js`)
  - [x] I1 to I3. iOS and macOS: `TeamAdminSecurity.swift`, `TeamAdminSecurityView.swift`, `TeamDialog.swift`, `TeamDialogView.swift`, `TeamActivityLog.swift`, `TeamAdminSecurityTests.swift`
  - [x] A1 to A3. Android: `TeamAdminSecurity.kt`, `TeamAdminSecurityViews.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`), `TeamDialogRequests.kt`, `TeamDialogActivity.kt`, `TeamActivityText.kt`, `Test_TeamAdminSecurity.kt`
- [x] 24. More billing (section 18)
  - [x] S1 to S7. Server: Team billing profile (`billing_company_name`, `billing_email`, `billing_address`, `billing_po_number`, `billing_method` card vs invoice, `billing_net_days` 15/30/45/60, `billing_notes`), structured `TeamTaxID` (15 global VAT/GST/EIN/ABN/etc. types with Stripe Customer Tax ID sync & Checkout `tax_id_collection`), `TeamPurchaseOrder` (frozen billing & Tax ID snapshot, server-rate estimation, optional Stripe `send_invoice` creation, staff email notification, void guard on paid POs), flat-team printable invoice access on `/profile/invoice/<id>` and `/team/billing/po/<id>/invoice` (`apps/team/billing_invoices.py`, `0062_team_billing_invoices.py`, `templates/profile/invoice.xhtml`)
  - [x] W1 to W3. Web: Billing tab Invoices/PO profile, Tax IDs, Purchase Orders & Receipts cards (`team_billing_invoices.js`, `assetmodel.js`, `reader_team.js`, `reader.css` Light/Sepia/Dark/Black, `node/tests/team_billing_invoices.test.js`)
  - [x] I1 to I3. iOS and macOS: `TeamBillingInvoices.swift`, `TeamBillingInvoicesView.swift`, `TeamDialogView.swift`, `TeamActivityLog.swift`, `TeamBillingInvoicesTests.swift`
  - [x] A1 to A3. Android: `TeamBillingInvoices.kt`, `TeamBillingInvoicesViews.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`), `TeamDialogActivity.kt`, `TeamActivityText.kt`, `Test_TeamBillingInvoices.kt`
- [x] 25. Integrations (section 19)
  - [x] S1 to S8. Server & MCP: Team-owned API keys (`TeamAPIKey`, SHA-256 hashed, `nb_team_...`, scoped `read`/`triage`/`write`, optional folder scope, survives creator removal) + `/team/api/v1/{folders,stories,triage,search,coverage}` + 5 new Team tools in `newsblur_mcp/newsblur_mcp/tools/team.py`; unified outbound `TeamConnector` & `TeamConnectorPush` (Fernet-sealed credentials, SSRF guards, native API payload builders for Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, HubSpot); Zapier/IFTTT/n8n REST Hooks (`TeamAutomationHook`) & polling trigger (`/team/integrations/triggers/stories`); Microsoft Teams Adaptive Card v1.4 channel (`TeamChannel.KIND_MS_TEAMS`) + downloadable App Manifest v1.17 JSON; live subscribing RFC 5545 `.ics`/`webcal://` on-duty schedule calendar feed (`/team/calendar/<token>.ics` with rotatable token) (`0063_team_integrations.py`, `api_keys.py`, `connectors.py`, `calendar_feed.py`, `channel_providers.py`)
  - [x] W1 to W4. Web: Integrations tab (`team_integrations.js`, `assetmodel.js`, `reader_team.js`, `reader.css` Light/Sepia/Dark/Black) + inline "Send to…" story push popover in `team_story_view.js` (`node/tests/team_integrations.test.js`)
  - [x] I1 to I3. iOS and macOS: `TeamIntegrations.swift`, `TeamIntegrationsView.swift` (with `TeamStoryPushSheet`), `TeamDialogView.swift`, `TeamActivityLog.swift`, `TeamIntegrationsTests.swift`
  - [x] A1 to A3. Android: `TeamIntegrations.kt`, `TeamIntegrationsViews.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`, `showPushStoryDialog`), `TeamDialogActivity.kt`, `TeamActivityText.kt`, `Test_TeamIntegrations.kt`
- [x] ~~26. Self hosted (section 21)~~ *(Skipped per Sam)*

Launch:

- [x] 27. The home screen widget and the Mac menu bar (section 20)
  - [x] iOS & macOS: `WidgetSourceCatalog` `team_folders` persistence, dedicated `"Team Folders"` picker section in `WidgetConfiguration.swift`, Light/Dark team badge header (`WidgetTeamHeaderView` in `WidgetBarView.swift`), Mac app top `"Team"` menu (`TeamMacMenuBar.swift` + `AppMenuHelper.swift`), and optional macOS `NSStatusBar` dropdown (`MacWindowChrome/WindowChrome.swift` + `MacReaderChrome.swift`); `WidgetTimelineTests` (22/22), `Test_TeamMacMenuBar` (6/6), Mac Catalyst & `MacWindowChrome` builds green
  - [x] Android: `TeamWidgetHelper.kt`, one-tap **"Team Folder Widget"** presets in `WidgetConfig.kt` (Light/Sepia/Dark/Black via `AiClassifierPalette`, 0 raw hex literals), team header strip + direct `FolderItemsList` jump in `WidgetProvider.kt` (`view_app_widget.xml`), `Test_TeamWidgetHelper.kt` (7/7; 370/370 widget & team tests green)
- [x] 27b. `/team/join/*` is in the Apple association file, so an emailed invite link opens the join screen of the iOS and Mac apps. Launch order: the iOS and Mac builds with the join screen are released before the server change is deployed. `newsblur://team/join/<token>` and a pasted link open it too. Android builds with the join screen open invite links without a server change
- [x] 28. Translations for every new string (all 20 languages translated and compiled across Django `.po`/`.mo`, Web `djangojs`, iOS `.strings`/`.stringsdict`, and Android `values-*/strings.xml`; strict `localization/manage.py check` 0 untranslated / 0 invalid across all 20 languages; `localization/test_manage.py` 17/17 OK, `localization/test_web.js` 3/3 OK, `localization/audit.py` 0 issues, `plutil -lint` & 22 Android XML catalogs valid)
- [x] 29. Screenshots for every section (`media/img/features/team/`: 16 verified 2x retina Light-theme screenshots covering team reader folder + triage/comments, all 13 Team dialog tabs, white-labeled public folder page, and printable Purchase Order invoice with EU VAT & US EIN Tax IDs; demo team `Harbor Dispatch`, zero personal data)
- [x] 30. The feature page and the welcome page section (`/features/team`, `templates/static/feature_team.xhtml`, `templates/reader/welcome.xhtml` `#teams` band, `templates/static/features.xhtml`, `templates/static/pricing.xhtml`, `templates/static/_feature_crosslinks.xhtml`, `templates/base.html` nav dropdowns, `apps/static/views.py` live rates, `apps/static/acquisition.py`, `apps/static/sitemaps.py`, `apps/static/test_seo_pages.py` 8/8 passing, Light/Dark/mobile visually verified)
- [x] 31. Blog post (`blog/_posts/2026-12-17-newsblur-premium-team.md`, 11 verified screenshots in `blog/assets/team-*.png`, production `blog/_site/` built with `make blog-build`, preview verified at `http://127.0.0.1:4000/2026/12/17/newsblur-premium-team/`)

## Tests: ways this can fail

Written before any code. Each one is a test.

**Folders**

- [ ] A client saves feed order and the team's folder is written into a personal blob
- [ ] A stripped feed order save is refused because team sites count as missing
- [ ] Cleanup files the owner's team sites into the owner's own top level
- [ ] The owner deletes a private placement, a private folder or "all sites" and the team loses a site
- [ ] A teammate has a private top level folder named like the team, and either folder's sites vanish
- [ ] A team rename collides with a member's private folder
- [ ] A member's private folder edit makes the team's folder disappear on the web until reload
- [ ] A team folder opens in the feed list but its river's scoped training, mark folder unread, RSS feed, IFTTT folder, briefing source or folder auto mark read cannot find it
- [ ] A folder shared with some teammates shows to another teammate, or its stories, counts or actions reach them through any endpoint that takes a feed id or a story hash
- [ ] A folder inside a narrowed folder widens its audience
- [ ] A member renames, deletes, moves or adds to a team folder directly, by path or by leaf name
- [ ] A manager adds a newsletter, a briefing feed or a private branch to a team folder
- [ ] Adding a team site posts on the owner's profile or files the site in the owner's folders
- [ ] A teammate's feed chooser mutes team sites by leaving them out
- [ ] A manager renames or moves a team folder and folder scoped training, icons, auto mark read, collapsed state, classifier notifications, briefing sources or dashboard rivers stop following it
- [ ] A feed merge deletes a team site
- [ ] Two managers add the same site at once and the team passes 10,000 sites, or the site is counted twice
- [ ] "Move to team" by a manager loses their read state when the owner did not follow the site, or overwrites the owner's when they did
- [ ] A new team site is not pushed live to open web clients until they reconnect
- [ ] Ten teammates each reload several times for one edit

**Read status**

- [ ] An account that is not Pro runs one more query or Redis command in the river, a single feed, unread hashes or mark as read
- [ ] A Pro account on no team pays more than one lookup per request
- [ ] A lapsed team, a removed seat or a hidden folder still serves the team's state on the next request
- [ ] A team site only the owner follows cannot be opened by a teammate
- [ ] One teammate's unread window or date filter shortens what another teammate sees
- [ ] Two teammates paging the same team site get repeated or skipped stories
- [ ] A river with private and team sites misorders stories, repeats them across pages or drops the team's
- [ ] Old iOS shows team folders empty, or the apps' offline sync leaves team sites out
- [ ] A team story is scored with the reader's own training in the list and the team's in the count
- [ ] A teammate's read lands in their own read state and nobody else sees it
- [ ] A teammate's read reaches the owner but not the other teammates' open clients
- [ ] A teammate's team reads fill the owner's "Read stories" list
- [ ] Reading through a blurblog, IFTTT, the API or the archive extension does not mark the team's state
- [ ] A bulk mark as read moves the team's read date backwards
- [ ] A bulk mark as read and a rename or mute by another teammate overwrite each other
- [ ] Mark all as read from an app version that cannot ask clears the team with no way back
- [ ] An undo overwrites a later read, misses archive manual unreads, or runs after 7 days
- [ ] The confirmation's count is wrong for a private folder or All Site Stories holding a team site
- [ ] "Read by" is recorded for a site in no team folder, or shown to someone who cannot see the folder or has left
- [ ] An owner who has not logged in for a week freezes team counts or slows team fetches
- [ ] Ten teammates opening at once write stale counts
- [ ] A teammate's private copy shows stale counts after the site leaves the team
- [ ] A lapse leaves team sites active on the owner's account, or deletes them
- [ ] A revival unmutes a site the team had muted
- [ ] A leaver keeps team subscriptions, team reads in their history, or a stale private copy
- [ ] A transfer loses reads made during the move, loses training or saved stories, or recounts every site at once
- [ ] The owner deletes their account and the team's state disappears
- [ ] A teammate's training on a team site applies only to them, or is saved under a folder title only they see
- [ ] Two teammates training at once lose one of the rules
- [ ] The owner's global training changes team counts
- [ ] A team save shows in the owner's list but not the saver's, or team tag counts show the owner's private tags
- [ ] A teammate's own notification and the team's both fire, or one goes to a teammate who cannot see the site
- [ ] A view setting changed by one teammate does not reach the others
- [ ] Switching a folder from shared to personal shows everyone thousands of unread stories
- [ ] A teammate's own read state row for a team site is filed into their private folders
- [ ] Coverage shows who read a personal folder, flags a folder that had nothing new, lists a departed assignee, or shows a folder the viewer cannot see

**Seats and billing**

- [x] Two people take the last place on a team at once and both join
- [ ] A teammate with a personal Premium Archive subscription leaves the team and drops to free
- [x] A team's payment fails and teammates keep Pro after the paid period ends
- [x] A teammate who leaves or is removed gets no email, or two
- [ ] A lapsed team pays again and its folders, roles or settings are gone
- [x] The scheduled premium expiry deactivates a teammate whose only entitlement is the team
- [x] A teammate's Listen or Ask AI usage is counted against their own account instead of the team owner's
- [x] One account ends up owning two teams, or active in two teams at once
- [ ] An Enterprise only feature works on Premium Team when its endpoint is called directly
- [x] A teammate's own Stripe renewal keeps charging after they join
- [x] A team plan bought through PayPal, the App Store or Google Play starts a team or takes one over
- [ ] One owner ends up paying for a team plan in two places
- [x] The hourly task lapses a team between the end of its period and the renewal arriving
- [x] The owner keeps personal Pro for a year after paying once
- [x] The AI filter usage subscription hides the team subscription
- [ ] A team is started without a payment the provider confirms
- [x] Two payment notices at once create the team twice
- [x] An owner's own Stripe plan keeps renewing beside the team, or ends without its unused part credited, or an own PayPal plan is refunded instead of kept
- [x] A transfer mutes the new owner's sites, or records the old owner's team Pro as their own plan
- [x] The old owner's Stripe subscription keeps renewing after a hand over
- [x] A staff refund leaves the team running
- [x] A comp is set on a paid team by mistake, so it never lapses
- [x] A switch down from a team plan ends the team before the paid month is over
- [x] Joining refunds the teammate, cancels at once instead of at the end of the period, or cancels their AI filter billing
- [x] The nightly expiry sends a teammate the expiry email because of an old trial date
- [x] A new signup who joins during their trial is expired by the trial branch
- [x] An App Store renewal during the seat is dropped, and the person falls to free after leaving
- [x] A Play expiry notice strips team Pro
- [x] Archive bought or gifted during the seat is lost when the seat ends
- [x] Someone leaves a team and keeps Premium Pro, for a minute or for good
- [x] Leaving and rejoining records team Pro as the person's own tier
- [x] A plan that is still paid for drops to free when the seat ends, or a plan that ran out survives it
- [x] A webhook that saves the whole profile row overwrites the grant
- [x] Joining sends the Pro welcome email or the staff upgrade email, or writes a payment row
- [x] A shared meter counts usage from before someone joined or after they left, or gives each person their own 10 hours
- [x] AI filters bill the teammate's own Stripe customer or ignore the owner's spending limit
- [x] The team passes 10,000 sites through add a site, OPML import, unmute or the feed chooser
- [x] A site several teammates follow is counted more than once, or muted sites are counted
- [x] Deleting the owner's account leaves teammates on Pro for good

**Billing by use**

- [x] A team bought on the 31st, in a February of 28 days, in December, or at 23:00 UTC when the server's and the owner's own date is already the 1st renews on another day than the next 1st at 00:00 UTC, or its first part month's base isn't prorated from the moment it started
- [x] A first part month's base under Stripe's least charge leaves the team unstarted
- [x] A team checkout completes after the 1st its subscription is anchored to, or opens in the half hour before a 1st
- [x] A team checkout without an agreement to the rates sold now, or without a chosen maximum size, starts a team
- [x] A renewal opens its span twice or in another month than the one its period began in, or a team bought again mid month is billed for the part of the month before it paid
- [x] A month's teammates go on its bill twice, through Stripe sending its draft again, the task running twice or the backstop
- [x] Stripe made the month's line but its record was lost, and the next try adds a second line
- [x] The month's line is made without its draft and lands on the next month's invoice, or names the wrong month
- [x] Stripe hears an error from `invoice.created` when queueing the month's bill goes wrong
- [x] A renewal draft charged without its teammates leaves them never billed, or the backstop bills a span too early or one whose line is on an invoice Stripe couldn't charge
- [x] A first part month's teammates are divided over the part month instead of the whole month, or never billed on the first 1st
- [x] Teammates are priced at the plan the team was on when the bill ran, not the plan it ended the month on
- [x] A teammate on the team for part of the month pays more or less than that share, one who left and came back is billed twice or for the gap, or days the team was lapsed are billed
- [x] The owner is billed as a teammate of the span they pay for
- [x] Reading while staff comped a team is billed once the team is bought later that month, or a comped team is billed at all
- [x] Teammates who come to less than a dollar add a $0 line
- [x] A cancelled team's last month is never billed, billed twice, or followed by a bill for a month after it
- [x] A team switched down to a plan of the owner's own never has its last month billed
- [x] A month whose payment was refunded in full, disputed or refunded by staff is billed for its teammates
- [x] A lapsed team that recovers is billed its ended month again
- [x] A month Stripe can never bill is tried forever or given up on too soon, or staff hear of it never or more than once, also when the notice can't be queued the hour it fails
- [x] An individual subscriber's renewal draft costs the webhook more than one lookup
- [x] A declined card or any other Stripe error on a switch between the team plans moves the team, or drops a switch to a plan of the owner's own waiting for the month's end
- [x] A switch between the team plans doesn't prorate the base, or is charged at other rates than the Billing tab showed, also when the month turns to newer rates between showing them and the switch
- [x] A hand over bills the old owner for a teammate who read only after it or the new owner for one who read only before it, refunds the teammates on a renewal, or charges the old owner later than a few minutes on
- [x] A hand over at the turn of a month leaves the new month to the old owner's subscription
- [x] A hand over refunds a disputed payment or one charge's share from another, refunds to a card a base the account credit paid, credits it twice, or puts back on the balance more than the lower plan's unused base after a switch down
- [x] A hand over after a switch between the team plans refunds only the switch's invoice
- [x] A hand over's refund misses a base line on a later page of an invoice's lines, or refunds from part of them when Stripe won't give a page
- [x] A hand over's refund Stripe failed before anything went back is never tried again, is tried a day or more after the hand over by any caller, a late settle task among them, tells staff more than once, or is made twice when tries of it overlap
- [x] A charge of a month's teammates alone reads as a plan of a year by its amount, or a team charge is recorded without its team plan
- [x] Two charges on one day leave one payment row, or two notices of one charge at once leave two
- [x] A renewal's row pays for the month its teammates were billed for instead of its base's month, or its receipt doesn't add up to the charge
- [x] A renewal whose base line is on its invoice's second page is recorded with no plan
- [x] An own plan ended as credit is counted twice in revenue or pays for time after the team starts, also when Stripe won't give its invoices at first
- [x] A plan's first charge that carries the team's last month buys a year of that plan
- [x] A staff refund of the latest payment refunds a charge of teammates alone, the whole charge instead of its unused share, or more than the charge has left
- [x] Stripe's notice of a staff refund of a team's unused share brings the team back, or a second staff refund refunds again
- [x] A staff refund of a team's unused share interrupted at any step is refunded twice, refunded at an amount decided more than a day before, or left unfinished by the next press; or a refund Stripe made is not finished by the next press, whatever its age; or the team's subscription renews after it; or the refund stops any other subscription of the account; or a kept amount is refunded after the team changed hands or ended, or a refund Stripe refused leaves a record behind
- [x] A payment at an archived team price names no plan or gives one
- [x] A story read on the web, in the apps, through a blurblog, a bookmarklet or IFTTT share, or the archive extension makes nobody active
- [x] Stories already read and sent again, or marking a whole site, folder or everything read, make someone active
- [x] A team story another teammate read first doesn't count for the next teammate who reads it, or the owner is counted
- [x] Changing a share, sharing a story again, or changing a share from an earlier month or from before joining the team makes someone active
- [x] A share refused when it is made makes someone active, or a share saved when its month didn't commit is never counted
- [x] A read whose month couldn't be recorded is marked read anyway and never counted
- [x] A read at 23:59:59 UTC on the last day of a month and one at 00:00:01 on the 1st land in the wrong months, with the server's and the owner's time zones away from UTC
- [x] A teammate who reads and then leaves, comes back or deletes their account isn't billed, is billed twice, or holds seat time after the deletion, also when a lapsed team comes back as the account is deleted
- [x] Reading while the team is lapsed makes someone active
- [x] Two first reads of a month at once record two readers
- [x] An account on no team or the owner runs one more query, Redis command or transaction on a read or a share, or a teammate does after their first read of a month
- [x] A teammate who reads before and after a hand over isn't active in each owner's span
- [x] The team's credits aren't 100 for each person active in the month, or fall below 1,000
- [x] The credits drop inside the owner's credit month when the UTC month turns, for an owner east or west of UTC
- [x] A teammate's first read doesn't raise the credits at once, or a count made while it commits is served after it
- [x] The owner of a lapsed team keeps the team's credits, or a hand over counts the new owner twice
- [x] A manager changes the maximum team size, a ceiling remains, or it drops below the seats held
- [x] An email invite past the maximum is sent, the invites still waiting aren't counted, or sending one again counts twice
- [x] A join past the maximum goes through, or its refusal doesn't name who can raise it
- [x] The most a month can cost counts the owner as a teammate, or shows a cost for a comp
- [x] A hand over changes the team's maximum size, or skips the new owner's agreement to the rates sold now
- [x] A client is told a largest maximum size other than the largest the server takes
- [x] An owner is told of new rates twice or never, or the new rates start before the first 1st at least 30 days after the email
- [x] The last month at the old rates has its teammates billed at the new ones
- [x] A team moves to new rates though its owner's email wasn't sent, staff hear more than once of an owner with no email address, or a staff comp moves
- [x] A team started, bought again or taken over once new rates are offered is billed at the old ones
- [x] A switch between the team plans in the month before new rates renews at the old base
- [x] A manager or member is shown the team's billing, on the web, iOS, macOS or Android
- [x] The Billing tab's teammates so far differ from what the 1st bills, or a state of the team leaves a field out
- [x] A teammate who read but comes to less than a dollar is said to have read nothing
- [x] A take over is shown at other rates or another size than its checkout charges
- [x] An owner's next invoice estimates the month's teammates differently from what the 1st adds
- [x] A refused team purchase is shown without the server's words, or an address with a reason the server never gives puts words on the page
- [x] The page a refused purchase lands on fails to render for a time to try again that the server never gives
- [x] A client holds a price or a limit, reads a missing price as a comp, or names a month a day off for a reader west of UTC
- [x] The owner's newest charge is looked up without the index on its subscription

**Notifications**

- [ ] A teammate with a personal setting and a team rule on the same feed gets two notifications
- [ ] A Slack channel gets one post per teammate instead of one per story
- [ ] The owner's private training on a site changes what a team channel receives
- [ ] Removing a rule wipes a teammate's own earlier setting
- [ ] A required rule is turned off through the existing notifications endpoint
- [ ] The checkup shows green for a device whose token was revoked
- [ ] A webhook URL that points at an internal address is saved or called
- [ ] A slow webhook holds up a Celery worker
- [ ] A channel URL shows up whole in a log line or an API response

**Single sign-on**

- [ ] An assertion for an email that belongs to an existing account takes over that account without proof
- [ ] A deactivated teammate's phone stays signed in
- [ ] An unverified domain is used to claim accounts
- [ ] Require SSO locks out the owner when the identity provider is misconfigured
- [ ] An account that existed before joining is locked when its teammate is deprovisioned

**Sort by relevance**

- [ ] A free or Premium account runs one more query or Redis command on the river, a single site, unread hashes, mark read or saving training
- [ ] An Archive or Pro account that never chose relevance pays more than one lookup on a read
- [ ] `order=relevance` from an account without the plan returns anything but the Newest first list, or ranks anything
- [ ] A story arriving above the reader shifts or repeats the next page
- [ ] A collapsed group is marked read by scrolling past it or by reaching the end of the list
- [x] A story placed in a collapsed group the list is still paging through is missing when the group opens, or comes again when paging on
- [ ] A story training hides is dropped from a relevance list, or a press on it cannot bring it up
- [ ] A press is lost, counted twice, or cannot be undone exactly
- [ ] A skipped story counts against stories like it
- [ ] A teammate's private reading reaches the team's ranking, or team reading reaches their own
- [ ] The owner's own taste or global training ranks team sites
- [ ] A team site is scored once per teammate instead of once
- [ ] A teammate sees another's reading, or a press on a folder they cannot see is accepted
- [ ] A removed contribution comes back on the next refresh
- [ ] The embedding or search store being down fails a fetch, a press or opening a list
- [ ] AI matching runs with no credits left, past 80% used, on a site nobody opened in relevance order, or adds to a usage bill
- [ ] A matched story spends anything but a twentieth of a credit, or learning or rewriting an interest spends credits or rests for them
- [ ] An AI failure caches a wrong answer or loses the local score
- [ ] Android reads a saved order it does not know and crashes
- [ ] An account that loses the plan with relevance saved is left with an empty or broken list

## Open decisions

- [x] **Listen hours.** Decided 2026-11-26: the team shares Pro's 10 hours a week. Worst case about $94 a month per team at $2.16 per generated hour, the same exposure as one Pro subscriber.
- [x] **Sites per teammate.** Decided 2026-11-26: the team shares Pro's 10,000 sites.
- [x] **Splitting a team plan among strangers.** Decided 2026-11-26: accepted. Anyone the team invites can join.
- [x] **What else belongs in the $129 tier.** Decided 2026-11-26: white label branding, audit log export and SIEM streaming, the IP allow list, session limits and sign in history, groups synced from the identity provider, and data retention with full export. For comparison, Inoreader's 10 seat plan is $119.99 and includes SAML but none of those and no SCIM.
- [x] **Who owns an account.** Decided 2026-11-26: it depends on how the account was created. One that existed before joining stays the person's. One that single sign-on created is locked on removal, with an export on request. A team can never read anyone's private account.
- [x] **Teammates who already pay.** Decided 2026-11-26: their Stripe or PayPal renewal is cancelled automatically when they join and they keep what they paid for until it runs out. App Store and Play subscribers get a notice with a link, since only the subscriber can cancel those.
- [x] **Grace period on removal.** Decided 2026-11-26: none. Leaving or being removed downgrades the account at once.
- [x] **Free trial.** Decided 2026-11-26: none.
- [x] **Name of the $129 tier.** Decided 2026-11-26: Premium Team Enterprise.
- [x] **Transferring ownership.** Decided 2026-11-26: self serve. The new owner accepts and enters a card, the team's shared read status and training are copied to their account, and the old owner's team plan ends.
- [x] **Annual billing.** Decided 2026-11-26: monthly only.
- [x] **How shared sites are counted.** Decided 2026-11-26: distinct sites across the team.
- [x] **Price above 10 seats.** Decided 2026-12-02: no seat packs. Every team is billed by use, a base plus each other active teammate, with no limit of 10.
- [x] **PayPal for team plans.** Decided 2026-12-02: team plans are paid by card through Stripe only. PayPal stays for Premium, Premium Archive and Premium Pro.
- [x] **Shared limits on a large team.** Decided 2026-12-02: the 10,000 sites and the 10 hours of Listen a week stay as they are at any team size. Only credits grow with active teammates.
- [x] **A teammate on the team for part of a month.** Decided 2026-12-02: an active teammate's amount is scaled by the share of the month they were on the team.
- [x] **Switching between the two team plans in the middle of a month.** Decided 2026-12-02: the base is prorated on the day of the switch, and active teammates are billed at the rate of the plan the team is on when the month ends.
- [x] **Which extension features to drop.** Decided 2026-11-26: the onboarding call, priority support, security documents, the nonprofit discount, SMS alerts, Apple Watch alerts, the Live Activity and critical alerts. White label branding stays, on Premium Team Enterprise only.

## Marketing

The research ranks the most winnable search territory as delivery ("rss to slack", "rss to microsoft teams", "slack news alerts"), then team readers ("team rss reader", "shared rss reader for teams"), then replacing the free tool ("google alerts for teams"). The full list is in the research file.

- [x] The feature page (see above)
- [ ] A page for RSS to Slack
- [ ] A page for RSS to Microsoft Teams, which can speak to the connector Microsoft retired in May 2026
- [ ] A page for RSS to webhook
- [ ] A page for security teams
- [ ] A page for agencies
- [ ] A page for competitive intel
- [ ] A page for legal and regulatory teams
- [ ] A page for newsrooms
- [ ] A comparison page against Feedly for teams
- [ ] A comparison page against Inoreader for teams
- [ ] A comparison page against Feeder for teams
- [ ] A comparison page against Google Alerts
- [x] A blog post announcing it, through the existing blog workflow

Facts for those pages. Each needs checking against the live source before it is published:

- [ ] Feedly's team features start at $1,600 a month
- [ ] Feedly and Inoreader team folders are opt in. Ours are pushed
- [ ] Read status is individual at Feedly and Inoreader. Feeder shares it but only for a whole workspace and without showing who read what
- [ ] No reader found assigns folders to people or verifies notification delivery
