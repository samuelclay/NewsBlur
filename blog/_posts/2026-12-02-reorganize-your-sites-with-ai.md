---
layout: post
title: "Reorganize your sites with AI"
date: 2026-12-02 09:00:00 -0800
tags: ["web"]
image: /assets/reorganize-review.png
---

Folders make sense on the day you make them. A few years later, sites have ended up in folders you no longer think in, one folder holds two hundred sites, and plenty of what you follow stopped publishing long ago. I follow about 700 sites in a few dozen folders, and sorting that out by hand is a weekend I never get around to.

So Organize Sites has a new tab, **Reorganize with AI**. An AI model looks at your sites and folders and proposes a better arrangement. You go through the proposal, turn down whatever you disagree with, and apply the rest. Nothing changes until you press Apply.

<img src="/assets/reorganize-review.png" alt="The review screen of Reorganize with AI, showing the Art folder. Four sites arrive from other folders, five new sites are suggested, and APOD leaves for Science. Beside the list are the counts of approved and rejected changes, the switches for dead sites and suggested sites, and the folders as they will be after applying" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Asking for a proposal

Open **Organize Sites** and it starts on Reorganize with AI. Lock the folders you want left alone, pick how much it's allowed to change, and press **Propose changes**. If there's something it should know, like which folders you think of as one subject, write it in the box.

<img src="/assets/reorganize-setup.png" alt="The setup screen. On the left, every folder with its site count and a lock, with People locked. On the right, the choice of Tidy, Reorganize or Start fresh, a slider that splits folders over 60 sites and notes that Newsletters has 242, checkboxes for dead sites and suggested sites, a box for instructions, and the Propose changes button" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

The model gets each site's name, hostname, tagline, tags and a few recent headlines, along with your folder names. A locked folder and the sites in it are never sent. A proposal for 700 sites takes about a minute and a half, and less for fewer.

### Reviewing it

Every change in the proposal starts out approved, so you only touch what you disagree with. Each change has an X. Press it and the change is turned down, press it again and it's back.

There are three ways to go through it. **By folder** goes folder by folder, showing what leaves and what arrives. **All moves** lists every move once. **Final preview** shows your whole folder list the way it will look after you apply.

<img src="/assets/reorganize-final-preview.png" alt="Final preview, showing the Code folder as it will be after applying. Most sites are marked with the folder they come from, like People, Tech or Top level, one is marked Suggested, and one suggestion has its X pressed and reads Skipped" style="width: 70%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

If a site belongs somewhere other than where the AI put it, click the folder on its row in By folder and pick another one. The list holds every folder you'll have after the reorganization, including the new ones.

<img src="/assets/reorganize-choose-folder.png" alt="The folder list open on Julia Evans, who is leaving the People folder. Code is checked and marked Proposed, People is marked Keep it here, and the other folders are listed in order with their icons" style="width: 70%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Dead sites.** Sites that are failing to fetch and haven't had a story in six months start out set to unsubscribe, and sites with no new stories in two years start out muted. Each group has a switch for Keep, Mute or Unsubscribe, and you can still change any single site.

**Suggested sites.** The proposal also suggests a few sites you don't follow yet for each folder, from NewsBlur's Discover index, each with the reason it was picked. The Suggested sites switch shows none, a few, some or many of them without running the proposal again.

### Asking for a change

When a proposal is mostly right but not quite, you don't have to fix it row by row. Say what you want changed in **Ask AI to revise** and press **Revise proposal**. It makes just that change in about ten seconds and leaves the rest of the proposal and your decisions alone. To start over entirely, go back to Set up and propose again.

<img src="/assets/reorganize-revise.png" alt="The bottom of the review sidebar. Folders after lists each folder with how many sites it gains and loses, and under it the Ask AI to revise box reads Give the Apple blogs a folder of their own, above the Revise proposal and Apply 633 changes buttons" style="width: 30%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Applying, and undoing

Press **Apply** and your folders change all at once, in every app. A folder that's renamed or moved keeps its icon, saved searches and other settings, and you get an email with a backup of your subscriptions from before the change.

If you change your mind, **Undo** puts your folders back for 30 days. It brings back muted sites and drops the suggested sites you were subscribed to, but it can't resubscribe you to the sites you unsubscribed from. The backup email still lists those.

### Where to find it

Organize Sites is in the manage menu under the gear at the bottom of the sidebar, and in the Manage NewsBlur box on the dashboard. It now opens on Reorganize with AI, and the organizer you know is right beside it under **By hand**.

<img src="/assets/reorganize-manage-menu.png" alt="The top of the Manage NewsBlur menu, with Organize Sites under Mute Sites" style="width: 40%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

If you follow 20 or more sites, you may also see this once when NewsBlur loads. It's going out to a small share of readers first and to more each day.

<img src="/assets/reorganize-growth-prompt.png" alt="A card in the corner of the reader titled Let NewsBlur organize your sites, reading Get a proposed set of folders for your 698 sites, then approve or reject each change, with See a proposal and Maybe later buttons" style="width: 50%;margin: 24px auto;display: block;">

### Availability

Anyone can ask for one proposal a month and review it. Applying a proposal takes <a href="https://newsblur.com/?next=premium">Premium Archive or Premium Pro</a>, which also lets you ask for up to ten proposals a day. Revisions don't count toward either limit.

Reorganize with AI is live on the web now. If it files a site somewhere that makes no sense, tell me which site and which folder on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
