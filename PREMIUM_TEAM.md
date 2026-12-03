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

A team is a group of up to 10 NewsBlur accounts on one bill. Each teammate keeps a private account with their own feeds. On top of that the team owns folders of feeds that appear in every teammate's feed list. A manager decides, folder by folder, whether read status is personal or shared, who is assigned to watch it, and which notifications everyone gets. The manager can then check that those notifications actually reach each teammate.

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
- [x] On Stripe a payment counts as confirmed when the subscription is active and its latest invoice is paid. A full refund or a dispute ends the team at once. A partial refund does not
- [x] A switch down from a team plan on Stripe is a subscription schedule: the paid plan until the period ends, then the lower one. `Team.pending_plan` shows the owner what is coming
- [x] Voice previews and transcription are shared across the team like Listen and Ask AI. Days and weeks follow the owner's timezone, and a staff Listen reset for any teammate resets the team's hours
- [x] The message at a shared limit names the team. Only the site limit message names the owner, since making room for sites is something the owner can do
- [x] If one owner ends up paying for a team plan in two places, the newest purchase wins, the older web renewal is cancelled, and staff are emailed. The stores take the money before the server hears of a purchase, so this cannot be refused up front
- [x] Invite links are a path, `/team/join/<token>`, because the apps can claim a path but not a query string. The invite is carried through login or signup the way gift codes are, and the welcome page names the team before signup
- [x] AI filters are pay per use. A teammate can use them once the owner turns usage billing on, and the cost goes on the owner's card with each teammate's share recorded
- [x] Someone whose private feeds push the team past 10,000 sites can still join. Their sites beyond what fits are muted, newest first, and they choose which to keep
- [x] The core is built on the server and the web first: team folders, read status, assignments and the coverage view. The iOS, macOS and Android screens, and buying a plan from each client, follow for everything at once (2026-11-28)
- [x] The settings menu and the dashboard's Manage NewsBlur list mirror each other. The dashboard uses shorter names and no subtitles. An item added to one is added to the other, so Team is in both (2026-11-28)
- [x] Team sites act as one account. In a team folder a read, an unread, a mark as read and a mute by any teammate apply to everyone, and so do training, saved stories, notifications, site names and view settings (2026-11-28)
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
- [x] The order of a team folder is the team's, like its other view settings: one teammate choosing Relevance chooses it for all. Which groups a person has collapsed stays their own (2026-11-29)
- [x] Reading on team sites teaches the team's ranking, with no personal switch to turn that off. A teammate can see and remove anything they taught, and nobody else sees their reading, only team totals (2026-11-29)
- [x] A story that matches liked training on a title, author, tag, text or a Focus AI filter is always Highly relevant. Liking a whole site only nudges its stories up (2026-11-29)
- [x] The team's web screens are built before relevance in the one build queue (2026-11-29)
- [x] In relevance order the intelligence slider never fades a row. Each group header can mark its group as read. Relevance can be the default order in Preferences. In a list that mixes private and team sites, team stories carry the small team mark (2026-11-29, from the prototype)
- [x] Relevance is built on the AI credits work once that is on main. The ranking that needs no AI call is built first. The personalized Discovery work stays parked, and its vote store and interest learning are rebuilt for relevance (2026-11-29)

Decided on 2026-12-02:

- [x] Team plans are billed by use, for every team: a monthly base plus an amount for each other teammate who was active that month. Premium Team is $29 a month plus $6 for each other active teammate. Premium Team Enterprise is $49 a month plus $9. This replaces the two flat prices for 10 seats
- [x] A teammate is active in a month when they read at least one story in it, on the web, iOS, macOS or Android. A teammate who reads nothing that month costs nothing
- [x] The base is charged at the start of each month and the active teammates at its end
- [x] No limit of 10 teammates and no ceiling on a team's size. The owner sets a maximum team size, the dialog shows the most a month can cost at that size, and an invite past it is refused until the owner raises it. Nobody already on the team is ever stopped from reading. This replaces "call for more" and the "Get in touch" form
- [x] The owner agrees to the rate once, in the dialog, when starting the team
- [x] The team's credits are 10,000 a month for each active teammate, and never less than 100,000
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
- [x] The two team plans in Stripe become the $29 and $49 base prices. They were never sold at $79 and $129
- [x] iOS lists in relevance order: the list starts at its top after Refresh, a placed story is scrolled to in the card and grid layouts, and the iPad does not open the first story by itself

The upgrade dialog, sections 1, 10 and 18, and "Billing" under "How it fits the code" still describe the flat plans. Step 3c rewrites them with its design.

Still open. Each has a recommendation further down under "Open decisions":

None.

## The upgrade dialog

The upgrade dialog (`media/js/newsblur/reader/reader_premium_upgrade.js`) has three cards on top (Premium, Premium Archive, Premium Pro) and a bottom row (Free, Self-Hosted).

- [ ] A "For teams" row between them with two cards side by side
- [ ] A "Start a team" button on each card that goes to Stripe Checkout
- [ ] A line under the row: "More than 10 teammates? Get in touch."
- [ ] A line at the bottom of the Premium Pro card: "Reading with coworkers? See Premium Team"
- [ ] A callout in the notifications dialog: "Set these up for your whole team"
- [ ] A callout in the folder menu: "Share this folder with a team"
- [ ] A callout in the account dialog for anyone not on a team
- [ ] The "For teams" row with both plans in the iOS and macOS premium screen, bought through the App Store
- [ ] The "For teams" row with both plans in the Android premium screen, bought through Google Play

**Premium Team, $79/month.** Up to 10 teammates. Everything in Premium Pro, shared by the whole team, plus:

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

**Premium Team Enterprise, $129/month.** Everything in Premium Team, plus:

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
- [ ] Stripe Checkout for a team

## Features, part 1: the core

### 1. Seats and accounts

- [ ] Up to 10 teammates on one plan
- [ ] "More than 10 teammates? Get in touch" opens a short form that emails staff with the team name, seats wanted, a note and the account
- [ ] Every teammate gets every Premium Pro feature: feeds fetched every 5 to 15 minutes, archive, Ask AI, regular expressions, MCP and CLI
- [x] The team shares one Premium Pro account's allowances: 10,000 sites across team folders and everyone's private feeds
- [x] The team shares 10 hours of Listen a week
- [x] Every other Pro allowance (Ask AI, AI filters) is shared the same way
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
- [ ] Choose what triggers them: every new story, Focus stories only, or stories matching team training
- [ ] Choose whether teammates can turn them off
- [ ] Instant delivery to iPhone
- [ ] Instant delivery to Android
- [ ] Instant delivery by email
- [ ] Instant delivery to the browser, even when NewsBlur is not open
- [ ] A teammate's own setting and a team rule on the same site produce one notification, not two
- [ ] Rules set by a manager show "Set by your team" in the teammate's notifications dialog, with a lock if required
- [ ] A checkup grid of teammates and folders that shows whose notifications are working and whose are not
- [ ] Problems are spelled out: no device registered, notifications turned off on the phone, email bouncing, not seen in 90 days
- [ ] Send a test notification to one teammate or the whole team and see who received it

**Screenshots**

- [ ] A notification rule in a folder's settings
- [ ] The checkup grid with green, yellow and red cells
- [ ] A test notification arriving on a phone
- [ ] "Set by your team" in a member's notifications dialog

### 6. Slack, Microsoft Teams and webhooks

- [ ] Post new stories to a Slack channel
- [ ] Post new stories to a Microsoft Teams channel
- [ ] Send new stories to any webhook
- [ ] One post per story in a channel, however many teammates follow the folder
- [ ] Choose the channel per folder
- [ ] The same triggers as phone notifications: every story, Focus only, or team training

**Screenshots**

- [ ] The channels list in the team dialog
- [ ] A story posted in Slack
- [ ] A story posted in Microsoft Teams

### 7. Training

- [ ] Train a team site or a team folder once and every teammate gets the same Focus and hidden stories
- [ ] Any teammate can train, and training on a team site is marked as the team's in the trainer
- [ ] A teammate's own training on everything else stays their own
- [ ] Notify the team only when a story matches team training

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
- [ ] Session length limit for the team
- [ ] Everything marked Enterprise only in section 17 is refused on the $79 tier by the server, not only hidden

**Screenshots**

- [ ] The Security tab with a verified domain
- [ ] The SAML setup form
- [ ] The login page asking for a work email
- [ ] Single sign-on on a phone

### 10. Billing

- [ ] Stripe on the web
- [ ] PayPal on the web, offered under each team card the way it is for the other plans
- [ ] App Store subscriptions for both plans on iOS and macOS
- [ ] Google Play subscriptions for both plans on Android
- [ ] Whichever store sold the plan, the owner's paid period end is recorded so the team lapses on the right day
- [ ] A team bought in one place shows as the current plan everywhere, and cannot be bought a second time somewhere else
- [ ] The owner's account pays. Premium Team and Premium Team Enterprise are plans on the owner's own NewsBlur account, bought the same way as Premium Pro
- [ ] An owner who already pays for Premium, Archive or Pro is switched to the team plan with the difference prorated
- [ ] A teammate's own Stripe or PayPal renewal is cancelled when they join. App Store and Play subscribers get a notice with a link
- [ ] Two monthly prices, $79 and $129, and switching between them prorates
- [ ] Invoices and card changes through the Stripe customer portal
- [ ] If the owner cancels or a payment fails, the team goes inactive the day the paid period ends, with one email to every teammate. No grace
- [ ] A payment that succeeds later brings the team back at once
- [ ] Team folders and settings are kept when a team goes inactive, so it can come back
- [x] Staff can raise a team's seat limit and set a custom price
- [ ] One email to a teammate who leaves or is removed, saying which plan their account is on now

**Screenshots**

- [ ] The Billing tab
- [ ] The team plans in the iOS premium screen
- [ ] The team plans in the Android premium screen

## Features, part 2: extensions

Where an idea comes from a competitor, the competitor is named.

### 11. Reading together

- [ ] Presence: "Maya is reading this folder now"
- [ ] Claim a story: "I've got this one", shown to the team
- [ ] Assign a single story to a teammate with a due date (Feedly)
- [ ] Story status for triage: new, in review, done, ignored
- [ ] Must read flag from a manager, with a count of who has acknowledged it
- [ ] Comments on stories, private to the team, with mentions (Inoreader, Feedly)
- [ ] Mention a teammate and it notifies them on their phone or in Slack (Feedly)
- [ ] Shared highlights and notes on a story (Inoreader, Feeder)
- [ ] Team saved stories with shared tags, as a board the whole team adds to (Feedly, Inoreader)
- [ ] Reactions on stories
- [ ] "While you were out": what the team read and flagged while you were away
- [ ] Hand a story to a teammate from the share menu
- [ ] Team blurblog: one shared stream of everything the team has shared

**Screenshots**

- [ ] Presence and a claimed story in a story list
- [ ] A comment thread with a mention
- [ ] A must read story and its acknowledgment count
- [ ] The team board of saved stories
- [ ] "While you were out"

### 12. Coverage and schedules

- [ ] Timetables: who is on duty for a folder by day and hour
- [ ] Notifications that only go to whoever is on duty
- [ ] Handoff note at the end of a shift
- [ ] Vacation mode that reassigns a teammate's folders
- [ ] Rotating assignment across teammates
- [ ] Escalation: if nobody opens an alert in 15 minutes, notify the manager
- [ ] Time to first read per folder, as a number the manager can track
- [ ] Weekly coverage report by email: what came in, what got read, by whom
- [ ] Alert when a folder goes unread for a set number of days

**Screenshots**

- [ ] The timetable for a folder
- [ ] A handoff note
- [ ] The weekly coverage report email

### 13. Alerts and delivery

- [ ] Keyword alerts across every team feed at once
- [ ] Spike alerts when a keyword suddenly shows up in many stories (Brand24)
- [ ] Duplicate stories clustered into one alert
- [ ] Broken feed alerts, so a dead feed is not mistaken for a slow news week
- [ ] Quiet hours per teammate and per team
- [ ] Batched alerts: one notification every 15 minutes or every hour
- [ ] Slack app with buttons: mark read, claim, save, open in NewsBlur
- [ ] Discord (Feeder)
- [ ] Telegram (Feeder)
- [ ] Google Chat (Visualping)
- [ ] PagerDuty and Opsgenie for critical keywords
- [ ] Signed webhooks with retries and a delivery log
- [ ] Different channels per folder or per client (Syften)
- [ ] Alert rules on a schedule, such as business hours only
- [ ] Email alerts to a distribution list that is not a teammate

**Screenshots**

- [ ] A keyword alert rule
- [ ] A spike alert
- [ ] A broken feed alert
- [ ] The Slack message with buttons
- [ ] The webhook delivery log

### 14. Digests and reports

- [ ] Scheduled email digest of a team folder to people who do not have a seat (Feedly, Inoreader, Muck Rack)
- [ ] Digest builder with the team's logo and a chosen layout (Inoreader)
- [ ] Open and click stats per digest recipient (Feedly)
- [ ] AI written daily team briefing across team folders
- [ ] Weekly report as PDF or spreadsheet (Brand24, Awario)
- [ ] White label branding, on Premium Team Enterprise only: reports, digests, public pages and widgets carry the team's name and logo and none of NewsBlur's (Awario)
- [ ] RSS and JSON output feed for every team folder (Inoreader)
- [ ] Public read only page for a team folder
- [ ] Embeddable widget of a team folder for an intranet

**Screenshots**

- [ ] The digest builder
- [ ] A digest email
- [ ] Digest open and click stats
- [ ] A public team folder page

### 15. Sources

- [ ] A team library of the sites in team folders plus sites teammates choose to submit, with one click to add one to a team folder. A teammate's private feeds never appear in it (Feeder)
- [ ] Members suggest a site and a manager approves it
- [ ] A team newsletter address, so email newsletters land in a team folder
- [ ] Shared Web Feeds for sites without RSS
- [ ] Page change tracking for pages that are not feeds (Visualping, Inoreader)
- [ ] Import a list of Google Alerts as feeds
- [ ] Import and export a team folder as OPML
- [ ] Starter folders by field: security advisories, regulators, tech press
- [ ] Suggested sites for a team folder based on what is already in it
- [ ] Reddit, YouTube and podcast sources in team folders
- [ ] Podcast and video transcripts searchable by the team (Inoreader)

**Screenshots**

- [ ] The team library
- [ ] A site suggestion waiting for approval
- [ ] Starter folders

### 16. Search and AI

- [ ] Shared AI prompt filters on a team folder
- [ ] Ask AI across a team folder: "what happened with our competitors this week"
- [ ] Shared saved searches
- [ ] One search across everything the team has ever received
- [ ] Company and person tracking: follow a name across all team feeds (Feedly, Inoreader)
- [ ] Translate stories for the team (Inoreader, Feedly)
- [ ] Pooled AI usage with a breakdown per teammate (Inoreader)
- [ ] Pooled Listen hours with a breakdown per teammate
- [ ] Bring your own AI key (Inoreader)

**Screenshots**

- [ ] Ask AI answering a question about a team folder
- [ ] Team search results
- [ ] The pooled usage breakdown

### 17. Admin and security

- [ ] More roles: folder editor, billing only, read only viewer (Feedly)
- [ ] Free viewer seats that can read team folders and receive digests but not change anything
- [ ] Groups of teammates, used to share folders
- [ ] Groups synced from the identity provider (Premium Team Enterprise only)
- [ ] Client workspaces inside one team: a named set of folders, channels and teammates per client (Syften, Meltwater)
- [ ] Sign in with Google or Microsoft for the $79 tier
- [ ] Two factor sign in required for teams without SSO
- [ ] Audit log export as CSV (Premium Team Enterprise only)
- [ ] Audit log streaming to a SIEM (Premium Team Enterprise only)
- [ ] Sign in history per teammate (Premium Team Enterprise only)
- [ ] IP allow list (Premium Team Enterprise only)
- [ ] Data retention setting for the team (Premium Team Enterprise only)
- [ ] Full team export (Premium Team Enterprise only)
- [ ] Usage dashboard: active teammates, most read sites, sites nobody reads (Inoreader)
- [ ] Preselect folders at invite time (Feedly)

**Screenshots**

- [ ] The usage dashboard
- [ ] A client workspace
- [ ] The audit log export

### 18. More billing

- [ ] Pay by invoice or purchase order
- [ ] Tax IDs on invoices
- [ ] Self serve seat packs above 10

**Screenshots**

- [ ] An invoice with a tax ID

### 19. Integrations

- [ ] Team MCP server and CLI, so an AI agent can read and triage the team's folders
- [ ] Team API keys that are not tied to a person (Sparkfeed)
- [ ] Zapier, IFTTT and n8n triggers for team folders (Inoreader)
- [ ] Create a Jira, Linear, Asana or Trello ticket from a story
- [ ] Send a story to Notion or a Google Sheet
- [ ] Push a story to Salesforce or HubSpot (Klue, Crayon)
- [ ] A proper Microsoft Teams app, since Microsoft retired its RSS connector in May 2026
- [ ] Calendar feed of the on duty schedule

**Screenshots**

- [ ] An AI agent triaging a team folder through MCP
- [ ] A ticket created from a story

### 20. Apps

- [ ] Team badges, banners and "Read by" in the iOS app
- [ ] Team badges, banners and "Read by" in the Android app
- [ ] The team screens and a folder's settings in the iOS app
- [ ] The team screens and a folder's settings in the Android app
- [ ] Home screen widget for a team folder
- [ ] Team folders in the Mac app's menu bar

**Screenshots**

- [ ] A team folder on iPhone
- [ ] A team folder on Android
- [ ] The widget

### 21. Self hosted

- [ ] A team license for self hosted NewsBlur with the team features unlocked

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

- **What:** every new story, Focus stories, or stories matching team training
- **Where:** each teammate's phone, email and browser, plus a Slack channel, a Teams channel or a webhook
- **Who:** everyone with the folder, the assigned teammates, or named people
- **Control:** teammates can turn it off, or it is required

The checkup grid has a row per teammate and a column per folder. Each cell is green, yellow or red:

- Green: the rule applies and at least one device has received a notification recently
- Yellow: the rule applies but nothing has been delivered yet
- Red, with the reason: no device registered, notifications turned off in the phone's settings, email unverified or bouncing, teammate not seen in 90 days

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
- [ ] `TeamNotificationRule`: team_folder or feed, trigger, channels, audience, required
- [ ] `TeamChannel`: team, kind (slack, teams, webhook), URL or credentials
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
- [x] The hourly task only lapses teams and repairs overwritten flags. It no longer ends grace or sends reminders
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
- [x] AI filters are pay per use, not an allowance. A teammate can use them once the owner has turned usage billing on, and the charge goes to the owner's Stripe customer against the owner's spending limit, with the teammate recorded on each cost row
- [x] Only the owner can turn usage billing on for the team
- [x] When the team hits a shared limit, the teammate who hit it is told it is the team's limit and who to ask

Counting:

- [x] Paid subscriber counts and gauges (`apps/monitor/views/newsblur_users.py`, `apps/statistics/models.py`) leave grant holders out, and a new gauge counts team seats
- [x] Feed fetch priority follows the flags, so team sites are fetched at Pro speed

This is the riskiest integration in the plan. That code handles Stripe, PayPal, App Store and Play history and has a lot of special cases.

### Notifications

- [ ] Team rules become ordinary `MUserFeedNotification` rows, one per teammate and feed, tagged with the rule that created them
- [ ] A teammate's previous setting is kept and restored when the rule is removed
- [ ] New fields on that Mongo document are added in one deploy and written in the next
- [ ] Channel posts run once per story from the feed fetcher hook that calls `push_feed_notifications`, scored only with the team folder's classifiers

### Single sign-on and SCIM

- [ ] Today's login is username and password, plus native Apple and Google sign in (`apps/api/social_auth.py`), whose rule is that provider identities never link on email alone. SSO keeps the rule
- [ ] Linked identities are stored like `SocialIdentity`, whose `provider` column is only 16 characters, so either a wider value or a separate table
- [ ] Sessions last 10 years (`SESSION_COOKIE_AGE`) and the mobile apps authenticate with that cookie. SSO teams get a session length limit
- [ ] Deactivation deletes the user's sessions from Redis
- [ ] The apps sign in through the system browser and come back with a one time code, modelled on the native flow in `social_auth.py`
- [ ] Choose libraries after checking each is maintained. Candidates: `python3-saml` (needs xmlsec in the Docker image), Authlib for OIDC, `django-scim2` for SCIM

### Billing

The owner's account pays, so a team plan is one more plan on a `Profile`, next to Premium, Archive and Pro. The existing code already buys, switches, renews and expires plans for a `Profile` through Stripe, PayPal, the App Store and Google Play. Findings from reading it that shape this step:

- A team is started only from a payment confirmed with the provider's own API or a signed receipt, never from a notification's contents alone.
- `premium_expire` counts one payment as a year (`billing_period_days` in `apps/profile/models.py`). The $79 and $129 payments have to count as a month, or an owner who paid once would keep Pro for a year.
- Stripe charges a renewal about an hour after the period ends, and PayPal later than that. A team that lapsed at the exact end of its period would tell everyone the plan had ended and then come straight back. So the hourly task lapses a team one day after `paid_through`.
- Nothing listens for Stripe's subscription deleted event today.
- Switching a monthly plan on PayPal prorates over the real paid period.
- Team products on iOS are bought with StoreKit 2, and the signed transaction is verified on the server.
- `setup_premium_history` picks the first listed Stripe subscription without skipping the AI filter usage subscription, which would hide a team subscription once the owner turns usage billing on.

One function for all four providers:

- [x] `record_team_payment(user, plan, provider, paid_through, reference)` in `apps/team/billing.py`, called only on a confirmed payment. It creates or finds the owner's team, sets its plan and provider, moves `paid_through` forward, reactivates the team if it had lapsed, and sets the owner's Pro flags
- [x] Payment notices from Stripe and PayPal are verified before they are acted on, for every plan. This needs each provider's signing secret in settings
- [ ] App Store and Play purchases are verified with the store before any plan starts, for every plan
- [x] It does not go through `activate_pro`, which would send the Pro welcome email and call back into the payment sync. The owner gets a team welcome email, and staff get the usual upgrade email with the team plan named
- [x] Someone who holds team Pro from another person's team and buys a team plan gets no second team. Their purchase is flagged to staff
- [x] New columns on `Team`: the billing provider and its reference, the pending owner and when the transfer was requested, and when the name was confirmed
- [x] `Profile.canonical` and the web globals carry the team plan, the person's role, the billing provider, the paid through date and any pending transfer, so every client can show the current plan. Today the clients read only the tier flags, where an owner and a teammate both look like Pro
- [x] The Stripe products and prices exist in test and live mode, created 2026-11-26, monthly, in USD:

  | Plan | Lookup key | Live price | Test price |
  |---|---|---|---|
  | Premium Team, $79 | `newsblur-premium-team-79` | `price_0UgCfDwdsmP8XBlaft9XCHfp` | `price_0UgCfCwdsmP8XBlakBsOX3AZ` |
  | Premium Team Enterprise, $129 | `newsblur-premium-team-enterprise-129` | `price_0UgCfDwdsmP8XBlaqkniOnJy` | `price_0UgCfDwdsmP8XBlakzTInxlu` |

Stripe:

- [x] `team` and `team_enterprise` in `plan_to_stripe_price`
- [x] The Stripe loop in `setup_premium_history` skips the usage billing subscription and hands a team subscription's status and period end to `record_team_payment`
- [x] `stripe_signup` and `stripe_subscription_updated` know the team plans
- [x] The subscription deleted event and the invoice paid event are connected
- [x] `stripe_checkout` refuses a team purchase from a teammate who is not the owner, and when a store already bills the team

PayPal:

- [x] The PayPal plans exist in live and sandbox, created 2026-11-27, monthly, in USD, on the product the Premium and Archive plans use:

  | Plan | Live plan | Sandbox plan |
  |---|---|---|
  | Premium Team, $79 | `P-8S7370738J488325JNMEUTOI` | `P-26G78309H2256220LNMEUTOA` |
  | Premium Team Enterprise, $129 | `P-82711566SE765874KNMEUTOI` | `P-4PW05904U2821301YNMEUTOI` |

- [x] Both plans in `plan_to_paypal_plan_id`. The web client gets a team plan id from the server (`/team/paypal_plan`) only when the account may buy one
- [x] `paid_through` comes from the subscription's next billing time, only while it is active with no failed payments
- [x] Proration uses the real paid period, not 365 days

App Store (iOS and macOS, one bundle id, one set of products):

- [ ] Products `newsblur_premium_team` and `newsblur_premium_team_enterprise` in the existing subscription group, above Pro, at $79.99 and $129.99 a month, with names and descriptions in the 21 languages the other products have
- [x] Both in `APPLE_PRODUCTS` (`apps/profile/apple_subscriptions.py`) at their own rank, with the newest purchase deciding which of the two the owner has
- [x] A team owner's rank is the team rank, so their renewals are not dropped as a cross tier purchase
- [x] Team purchases call `record_team_payment` with Apple's signed expiry date
- [ ] The app buys team products with StoreKit 2 and posts the signed transaction, which the server verifies
- [x] Refund and revoke notices for team products end the team

Google Play:

- [ ] Products `nb.premium.team.79` and `nb.premium.team.enterprise.129`, each with one monthly base plan, with a title, description and benefits in the 21 languages the other products have
- [x] The server maps them, checking the enterprise id first since one id contains the other
- [ ] The app sends the purchase token, and the server verifies a team purchase with Google before starting a team
- [x] Real time notifications pass Google's expiry time to `record_team_payment`
- [x] An expiry notice for a token that was replaced by an upgrade does not end the team

Lapse and return:

- [x] Only a confirmed payment moves `paid_through`. Past due, on hold, suspended and failed renewal notices change nothing
- [x] The hourly task lapses a team one day after `paid_through`
- [x] On the web, a payment that recovers (Stripe charge succeeded, PayPal sale completed) brings the team back through `record_team_payment`
- [x] In the stores, a payment that recovers (Apple recovered, Play recovered or restarted) brings the team back the same way
- [x] A refund or revoke ends the team at once
- [x] After a lapse the owner's own account goes through the normal `PremiumExpire` window

Switching:

- [x] Premium, Archive or Pro up to a team plan, and Team up to Enterprise, take effect at once with proration where the provider has it
- [x] Switching down from a team plan on the web keeps the team until the paid month ends, then starts the lower plan. Stripe does this with a subscription schedule and PayPal with a subscription that starts on that date
- [x] In the stores, an upgrade is immediate and a downgrade takes effect at renewal, which is how each store already works
- [x] Cancelling outright runs to the end of the paid month, and the team row is kept

Ownership transfer:

- [x] `transfer_ownership` is a request, not a swap. It records the pending owner, and the request runs out after 7 days. The owner can cancel it and the pending owner can decline it, and it ends if the pending owner leaves the team
- [x] The pending owner accepts by buying a team plan on any platform. `record_team_payment` then completes the transfer in one transaction: roles swap, the team's plan, provider, reference and paid period become the new owner's payment's, and the team never lapses in between
- [x] Only the pending owner of a team may buy a team plan while holding a seat on it, on all four providers
- [x] Nobody's grant is released and nobody's flags change at the handover. The new owner's grant becomes an owner's, with the end of their own plan recorded. The old owner's becomes a teammate's, remembering the plan they have on their own, never the team's
- [x] A team plan's payments count toward the expiry of the account that owns the team and nobody else's, so the old owner's team payments do not become a plan of their own
- [x] The old owner's Stripe or PayPal subscription is stopped and the unused part of the month refunded, prorated over the real period. A refund that fails leaves the transfer standing and staff are emailed. A store subscriber gets an email with the link to cancel, and staff are emailed once
- [x] The old owner's later payment notices do nothing to the team
- [x] A comped team is handed over on acceptance with nothing to pay, and stays comped
- [x] The shared allowances, AI filter billing and the nightly expiry exemption follow the new owner

Staff and the contact form:

- [x] The staff User Admin dialog (`media/js/newsblur/reader/reader_admin.js`) gets a team block: seat limit, plan, comp a team with no payment and no lapse date, and end a comp
- [x] A full staff refund for an owner ends the team now
- [x] A larger team is billed on a custom Stripe price whose metadata names the plan (`newsblur_plan` set to `team` or `team_enterprise`). Its payments count as team payments whatever the amount
- [x] "More than 10 teammates? Get in touch" posts to a login required view that emails staff through the existing staff notification task

The web dialog:

- [ ] The two team cards get their own buttons, since they sit beside the plan ladder and a Pro reader can also start a team
- [ ] A team billed through a store shows "Billed through the App Store" or "Billed through Google Play" with no button
- [x] The page after checkout waits for the team to exist, then opens the team dialog asking for its name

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
- [x] 3. Billing on the server: the two team plans on the owner's account through Stripe, PayPal, the App Store and Google Play, plan switches, lapses, ownership transfer, staff controls
- [ ] 3b. Buying a team plan from the web upgrade dialog. The StoreKit and Play Billing purchase screens built for the flat plans are replaced in step 3c
- [ ] 3c. Billing by use (decided 2026-12-02): a design first, then the server (the base and the active teammates on one Stripe subscription, who was active each month, the maximum team size, credits by active teammates, no limit of 10), the web (plan card, Billing tab with the rate, this month's active teammates and the most the month can cost), and iOS, macOS and Android (the "managed on the web" line in place of the purchase screens)
- [ ] 3d. Reorganize with AI for a team (decided 2026-12-02): a team run for the owner and managers over the team's folders and sites, its listing and 7 day undo in Activity, and the team's room for sites shown before a run (server and web; the apps have no Reorganize screen)
- [ ] 4. Shared dialog pieces from Preferences, the team dialog with Members and Billing tabs, the join screen, the upgrade dialog row and callouts (web, iOS, Android)
  - [x] Web: the shared dialog pieces, the team dialog with Members, Activity and Billing tabs, the staff Team section, Team in the settings menu and the dashboard list
  - [x] Web: the join screen, the upgrade dialog row with Stripe and PayPal, the contact form, callouts
  - [x] iOS and macOS: the team dialog with Members, Activity, Folders, Coverage and Billing, the join screen, and the "For teams" row in the premium screen with buying through the App Store
  - [x] Android: the same screens, with buying through Google Play
  - [ ] iOS, macOS and Android: the callouts for an account on no team (the line on the Premium Pro card, "Share this folder with a team" in the folder menu), a look at the team dialog on a Mac, and a purchase made in each store's test setting once the products of step 3b exist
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
  - [ ] s. iOS, macOS and Android: choosing a team folder's icon and the "One for the team" group in a folder's settings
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
- [ ] 10. Web Push and the other notification groundwork
- [ ] 11. Team notification rules, the checkup grid, test notifications (web, iOS, Android)
- [ ] 12. Slack, Microsoft Teams and webhook channels
- [ ] 13. Team training and notifications on team training (web, iOS, Android)
- [ ] 14. Single sign-on: domains, SAML, OIDC, account linking, require SSO, sessions
- [ ] 15. SCIM provisioning
- [ ] 16. The Security tab and the SSO login flow (web, iOS, Android)

Extensions, in the order of the sections above, each on all three platforms where it has a screen:

- [ ] 17. Reading together (section 11)
- [ ] 18. Coverage and schedules (section 12)
- [ ] 19. Alerts and delivery (section 13)
- [ ] 20. Digests and reports (section 14)
- [ ] 21. Sources (section 15)
- [ ] 22. Search and AI (section 16)
- [ ] 23. Admin and security (section 17)
- [ ] 24. More billing (section 18)
- [ ] 25. Integrations (section 19)
- [ ] 26. Self hosted (section 21)

Launch:

- [ ] 27. The home screen widget and the Mac menu bar (section 20)
- [x] 27b. `/team/join/*` is in the Apple association file, so an emailed invite link opens the join screen of the iOS and Mac apps. Launch order: the iOS and Mac builds with the join screen are released before the server change is deployed. `newsblur://team/join/<token>` and a pasted link open it too. Android builds with the join screen open invite links without a server change
- [ ] 28. Translations for every new string
- [ ] 29. Screenshots for every section
- [ ] 30. The feature page and the welcome page section
- [ ] 31. Blog post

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

- [x] Two invites are accepted at once and the team ends up with 11 seats
- [ ] A teammate with a personal Premium Archive subscription leaves the team and drops to free
- [x] A team's payment fails and teammates keep Pro after the paid period ends
- [x] A teammate who leaves or is removed gets no email, or two
- [ ] A lapsed team pays again and its folders, roles or settings are gone
- [x] The scheduled premium expiry deactivates a teammate whose only entitlement is the team
- [x] A teammate's Listen or Ask AI usage is counted against their own account instead of the team owner's
- [x] One account ends up owning two teams, or active in two teams at once
- [ ] An Enterprise only feature works on the $79 tier when its endpoint is called directly
- [x] A teammate's own Stripe renewal keeps charging after they join
- [x] A team plan bought in the App Store or on Play does not start a team, or lapses on the wrong day
- [ ] One owner ends up paying for a team plan in two places
- [x] The hourly task lapses a team between the end of its period and the renewal arriving
- [x] The owner keeps personal Pro for a year after paying once
- [x] The AI filter usage subscription hides the team subscription
- [ ] A team is started without a payment the provider confirms
- [x] Two payment notices at once create the team twice
- [x] A team owner's switch between providers refunds most of a month
- [x] A transfer mutes the new owner's sites, or records the old owner's team Pro as their own plan
- [x] The old owner's store subscription keeps renewing the team after a transfer
- [x] A Play expiry notice for an upgraded token ends the team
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

- [ ] The feature page (see above)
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
- [ ] A blog post announcing it, through the existing blog workflow

Facts for those pages. Each needs checking against the live source before it is published:

- [ ] Feedly's team features start at $1,600 a month
- [ ] Feedly and Inoreader team folders are opt in. Ours are pushed
- [ ] Read status is individual at Feedly and Inoreader. Feeder shares it but only for a whole workspace and without showing who read what
- [ ] No reader found assigns folders to people or verifies notification delivery
