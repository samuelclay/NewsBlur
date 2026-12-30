---
layout: post
title: "Read the news together with NewsBlur Premium Team"
description: "Share folders, claim and comment on stories, verify alerts in Slack and Microsoft Teams, send branded digests, search your team archive with AI, and pay only for active teammates."
date: 2026-12-17 09:00:00 -0800
tags: ["web", "ios", "android", "macos"]
image: /assets/team-reader-folder.png
---

Most teams still share the news the hard way: someone pastes a link into Slack, two other people miss it, three people read the same security advisory without knowing anyone else already looked at it, and nobody is sure whether the blog that went quiet last month stopped publishing or broke its feed. When teams try a shared RSS tool instead, either it starts at over a thousand dollars a month or it turns reading into a maze of admin roles and opt-in folders.

Today I'm launching **NewsBlur Premium Team** and **Premium Team Enterprise**. Your team gets shared folders pinned cleanly above each person's own feeds, where every teammate works as an equal, personal feeds stay strictly private, and you only pay for teammates who actually read a story that month. Here's how different teams put it to work:

- **Security and on-call teams** monitor vulnerability advisories with automatic shift rotations, verified phone, Slack, and PagerDuty alerts, and one-click story claiming so nothing gets missed or triaged twice.
- **Newsrooms and editorial desks** track beats in shared folders, mark breaking items **Must read**, discuss angles in private story comments, and spot unassigned coverage gaps before deadline.
- **Competitive intelligence and research teams** watch competitor blogs, pricing pages, and newsletters, pin shared archive searches, and ask AI for cited summaries across 7, 14, or 30 days of stories.
- **Agencies and analyst groups** organize client feeds into separate workspaces and send branded or white-labeled email digests, weekly PDF and Excel reports, and read-only public pages.
- **Engineering and product teams** follow release notes, changelogs, and status feeds together, pushing relevant stories straight into Jira, Linear, or Notion with one click.
- **Automation and AI-assisted teams** connect team folders to Slack, Microsoft Teams, n8n, or Claude and Cursor via NewsBlur's hosted MCP server using scoped team API keys that outlive any single account.

<img src="/assets/team-reader-folder.png" alt="NewsBlur web reader with Harbor Dispatch team folders pinned above personal folders, Security Advisories open showing coverage and notification banners, and an OpenSSL advisory with read receipts, a claim by dev_patel, a Must read acknowledgement bar, emoji reactions, and two private team comments" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Shared folders that stay out of your private reading

When you join a team, its folders show up in their own section at the top of your feed list. Your personal folders, training, saved stories, and reading history stay below that line and are never visible to your teammates, never appear in the team library or team search, and never leave in a team export.

Each team folder picks its own read mode, depending on how your team reads that beat:

- **Shared.** One unread count for everyone. When a teammate reads a story, it clears for the rest of the team. Any bulk mark as read can be undone from the Activity tab for 7 days.
- **Read receipts.** Everyone keeps their own unread count, and each story shows which teammates have read it.
- **Personal.** Shared subscriptions with independent read status, for folders people browse on their own time.

To bring an existing folder or site into the team, open its menu in the feed list and choose **Move to team**.

<img src="/assets/team-dialog-folders.png" alt="The Folders tab of the Team dialog listing City Hall, Competitors, Engineering, and Security Advisories with their audiences, assigned teammates, notification badges, and site counts" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Triage and talk right inside the story

Opening a story in a team folder gives the whole team a light workflow without leaving the reader. Anyone can claim a story so teammates know they have it, update its status (**New**, **In review**, **Done**), assign it to a teammate with a due date, or mark it **Must read** and see who has clicked **Got it**. Comments and `@mentions` stay private to teammates who have access to that folder, and saved team stories keep everyone's highlights and tags in a shared board.

You can also see who is reading a team folder right now, and a **While you were out** card on the dashboard catches you up when you return after time away.

### Coverage, rotations, and verified notifications

Assigning a beat only works if you can see gaps before a story slips past. The **Coverage** tab lays teammates out against folders, flags any folder with no one assigned, and tracks how long stories wait for a first read. Inside a folder's settings you can set weekly shifts or an automatic rotation, record time off with someone covering, leave a handoff note, subscribe to an `.ics` on-duty calendar feed, and escalate stories left unread past your deadline.

<img src="/assets/team-dialog-coverage.png" alt="The Coverage tab in Grid view highlighting that Engineering has no one assigned and showing assignees, unread counts, and last-read status across four team folders" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Notification rules target a folder or site and reach either everyone who gets it or whoever is currently on duty. You can send immediately, every 15 minutes, hourly, or daily, set team and personal quiet hours, cluster duplicate stories, add keyword and spike alerts, and get notified when a feed breaks or goes silent.

Because silent notification failures are worse than no alerts at all, the **Notifications** tab includes a **Checkup** grid showing whether every teammate's phone, browser, and email can actually receive alerts, with a button to send a live test.

<img src="/assets/team-dialog-notifications.png" alt="The Notifications Checkup tab showing green checkmarks for teammates who can receive alerts on Security Advisories, along with device indicators and a Send a test button" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Outside NewsBlur, rules post straight to Slack (with interactive **Mark read**, **Claim**, and **Save** buttons), Microsoft Teams (with Adaptive Cards and a downloadable Teams app manifest), Discord, Telegram, Google Chat, PagerDuty, Opsgenie, email lists, and webhooks, with a 14-day delivery log and one-click replay.

### Branded digests, briefings, and public pages

Not everyone who needs your team's signal wants a feed reader account. From **Digests & reports**, you can upload your team's logo, pick an accent color, and schedule email digests in Magazine, Compact, or Executive layouts to internal or external recipients, complete with open and click stats.

The same tab includes a shared daily AI team briefing, weekly coverage reports in PDF, Excel (`.xlsx`), and CSV, and per-folder publishing toggles for a read-only web page, RSS 2.0 and JSON Feed streams, and an embeddable intranet widget. Published views never include private team comments, claims, or teammate names. On Premium Team Enterprise, **White Label** removes NewsBlur branding across every digest, report, public page, feed, and widget.

<img src="/assets/team-dialog-digests.png" alt="The Digests and reports tab showing Team branding with a green accent color, custom sender name Harbor Dispatch Intel, and White Label active" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto 12px;display: block;">

<img src="/assets/team-public-folder.png" alt="A white-labeled public read-only folder page for Harbor Dispatch Security Advisories showing curated CISA and Cloudflare stories" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 12px auto 24px;display: block;">

### Shared sources, team archive search, and AI

The **Sources** tab keeps a searchable team library and a site suggestion queue, gives your team dedicated newsletter addresses that deliver straight into team folders, monitors pricing or policy pages with CSS-selector page watchers, shares Web Feeds for sites without RSS, imports Google Alerts or OPML, offers curated starter folders, and indexes podcast and video transcripts.

In **Search & AI**, teammates search every story and transcript the team has received, pin shared saved searches, track companies or topics with entity trackers, share natural language AI prompt filters, translate stories into 20 languages (cached once for the whole team), and **Ask AI** questions across 7, 14, or 30 days of any folder with grounded story citations. Teams that prefer their own model billing can also plug in an Anthropic, OpenAI, Google Gemini, or xAI API key.

<img src="/assets/team-dialog-search-ai.png" alt="The Search and AI tab showing team archive search with transcripts included, a pinned shared saved search, and Ask AI across team folders with cited stories" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Flat permissions, groups, workspaces, and security

One choice I felt strongly about while building this: teammates should be trusted as peers. There is no manager hierarchy to maintain and no per-tab permission matrix. Every active teammate can organize folders, invite people, adjust alerts, digests, integrations, and security, and handle billing or purchase orders. Only transferring team ownership to another person stays tied to the owner account.

For larger desks, the **Groups & Workspaces** tab bundles teammates into groups synced to folder audiences and groups client folders and channels into color-coded workspaces. The **Usage** tab shows which teammates read recently, which sites get the most attention, and which dead feeds nobody reads.

<img src="/assets/team-dialog-groups.png" alt="The Groups and Workspaces tab showing Editorial Leads, an IdP-synced Security Desk group, and a color-coded Acme Corp Competitive Desk workspace" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto 12px;display: block;">

<img src="/assets/team-dialog-usage.png" alt="The Usage Dashboard tab showing 4 of 4 active teammates, 7 team sites, 4 most-read sites, and 3 sites nobody reads" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 12px auto 24px;display: block;">

Any team can turn on Google Workspace or Microsoft Entra ID sign-in and require built-in TOTP two-factor authentication. **Premium Team Enterprise** adds SAML 2.0 and OIDC SSO with verified domains, SCIM directory provisioning and IdP group sync, audit log CSV export, real-time SIEM streaming (JSON or CEF), sign-in history, IP allowlists, data retention policies, and one-click full ZIP exports.

### Team API keys, MCP, connectors, and Purchase Orders

Under **Integrations**, teams can create scoped API keys that belong to the team rather than one person's account, so automations, CLI scripts, and AI agents using NewsBlur's hosted MCP server keep running even when teammates join or leave. You can also connect Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, or HubSpot to push any story out in one click with **Send to…**, or hook Zapier, IFTTT, and n8n into team story events.

<img src="/assets/team-dialog-integrations.png" alt="The Integrations tab showing scoped Team API keys for n8n and Claude Code along with the hosted MCP server URL and JSON config" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Finance teams can pay monthly by card through Stripe or generate Purchase Order invoices with Net 15, 30, 45, or 60 terms right inside the **Billing** tab. Add EU VAT, US EIN, GST, or other regional Tax IDs once and they print automatically on every invoice and receipt.

### How pricing works

Both team plans are billed by use, with no seat packs and no sales calls:

- **Premium Team:** **$49/month** plus **$6/month** for each additional teammate who reads at least one story that month.
- **Premium Team Enterprise:** **$79/month** plus **$9/month** for each additional active teammate.

The team owner is included in the monthly base. A teammate who reads nothing in a calendar month costs nothing. Before starting a team, you choose a maximum team size so your monthly spend always has a hard ceiling.

Every active teammate gets full Premium Pro across Web, Mobile Web, iPhone, iPad, Mac, and Android: 5 to 15 minute fetching, permanent story archive, regex and natural language classifiers, Ask AI, Daily Briefing, and Web Feeds. The team shares up to 10,000 distinct sites, 10 hours a week of Listen, and at least 1,000 monthly AI credits (growing by 100 per active teammate).

### Where to find it and availability

On the web, open **Account → Manage subscription** (or head straight to <a href="https://newsblur.com/?next=premium">the upgrade dialog</a>) and choose **For teams** to start a team, or read the full breakdown on the <a href="https://www.newsblur.com/features/team">NewsBlur for Teams</a> page. Once your team is active, click its header in the feed list to open the Team dialog, or open **Team** from the top menu bar in the Mac app.

Every team feature is built natively across the web reader, Mobile Web, iPhone, iPad, Mac (including the top **Team** menu and an optional menu bar unread popover), and Android, along with Home Screen team folder widgets on iOS and Android. Team billing and plan switches stay on the web, while invite links open directly in the native apps.

If your team runs into a workflow that could be smoother, or there's an integration or alert channel you'd like to see next, let me know on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
