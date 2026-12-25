---
layout: post
title: "Describe what you want to read, and NewsBlur finds the feeds"
description: "Describe what you want to read in a sentence and NewsBlur searches its feed index and the web for matching RSS feeds, explaining why each site was picked."
date: 2026-12-01 09:00:00 -0800
tags: ["web"]
image: /assets/describe-tab.jpg
feature_pages: [discover]
---

Finding something new to read has always started with knowing what it's called. Add + Discover Sites can find a site by its name, its address, or its category, and that works when somebody has already told you about a blog. It doesn't help when all you have is a subject. You want engineers picking apart outages, or somebody restoring a Victorian house one room at a time, and you have no idea who writes that.

So there's a new **Describe** tab. Write what you want to read in a sentence, and NewsBlur comes back with feeds that match, each with the reason it was picked.

<img src="/assets/describe-tab.png" alt="The Describe tab in Add + Discover Sites after a search for long essays about cities, housing and public transit. Earlier searches are listed on the left, and the matching feeds are on the right with their latest stories" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### How it works

Open **Add + Discover Sites** and choose **Describe**. Type a description, press **Find feeds**, and give it about a minute. The tab shows four steps as it works through them:

1. **Reading.** An AI model reads your description and turns it into a handful of search phrases. They're listed next to *Searching for*, so you can see how it understood you.
2. **Searching feeds.** Those phrases are run against NewsBlur's index of feeds.
3. **Judging.** The model checks every candidate and its recent headlines against what you wrote. Each feed gets a **Strong match**, a **Good match**, or a **Weak match**, with a sentence saying why.
4. **Searching the web.** Then it looks on the open web for sites NewsBlur has never seen.

Feeds show up as they're found and move into order as they're judged, so there's something to look through before the search is done.

If you don't know what to type, the tab opens with eleven examples. Click one and it runs.

<img src="/assets/describe-examples.png" alt="The Describe tab before a search. A box reads Describe the feeds you're looking for, and under it are example descriptions like Reviews of new iOS apps with lots of screenshots and Long essays about cities, housing and public transit" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Start from Add Site

You don't have to open the Describe tab first. The **+** at the bottom of the sidebar opens Add Site, and its box now takes a description as well as an address or a name. Type a few words and the suggestion right above the box offers to find feeds about them.

<img src="/assets/describe-add-site-popup.png" alt="The Add Site popup with trail journals from long distance hikers typed into its box. The suggestion above the box reads Find feeds about trail journals from long distance hikers, and under it, Describe what you want to read and let NewsBlur find matching feeds" style="width: 70%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Press Enter or click that suggestion, and NewsBlur opens the Describe tab and runs the search. A single word still autocompletes site names, and an address still subscribes, the way they always have.

### On your phone

Describe is in the iPhone, iPad, Mac, and Android apps too. Tap **+** at the bottom of the feed list, then **Describe** under Discover more to read. The Add Site box there takes a description as well, the same as on the web.

<div style="display: flex;flex-wrap: wrap;gap: 16px;justify-content: center;">
{% include mobile-release-phone.html image="/assets/describe-iphone.png" alt="The Describe tab on an iPhone after a search for Film photography with notes on cameras and film stocks, with the finished steps and the first result, Analog.Cafe, scored 9 out of 10 and found on the web" %}
{% include mobile-release-phone.html image="/assets/android-describe.png" alt="The Describe tab on Android after the same search, with the search phrases it used and the first result, Dusty Grain, scored 9 out of 10 and found on the web" %}
</div>

### A few descriptions

Here are five I tried.

**Long essays about cities, housing and public transit**

<img src="/assets/describe-cities.png" alt="A search for Long essays about cities, housing and public transit. It searched for urban planning long-form essays and housing policy and affordability writing, and the first two results are Pedestrian Observations and Better Institutions, both marked Strong match" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Weeknight vegetarian recipes with step-by-step photos**

<img src="/assets/describe-vegetarian-recipes.png" alt="A search for Weeknight vegetarian recipes with step-by-step photos. The first two results are Family Friend by Lukas Volger and Easy Cheesy Vegetarian, each with three recent recipes and their photos" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Indie game developers writing about their work in progress**

<img src="/assets/describe-indie-games.png" alt="A search for Indie game developers writing about their work in progress. The first two results are Deepnight Games, with devlogs for a game called Tenjutsu, and Essay Games Blog, from a solo developer" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Engineers writing about how large systems fail**

<img src="/assets/describe-systems-fail.png" alt="A search for Engineers writing about how large systems fail. It searched for postmortems of production outages and distributed systems failure analysis, and the first two results are Surfing Complexity, with three posts about recent incidents, and RelyAbility Blog, both marked Strong match" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Personal blogs by people restoring an old house themselves, room by room**

<img src="/assets/describe-old-house.png" alt="A search for Personal blogs by people restoring an old house themselves, room by room. The first result is 1889 Victorian House Restoration, with posts about the parlor, a shower, and cast iron warming ovens" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Availability

Describe is part of <a href="https://newsblur.com/?next=premium">Premium Archive and Premium Pro</a>.

It's live on the web now. The Describe tab is also built into the iPhone, iPad, Mac, and Android apps and arrives with their next updates. If a description comes back with feeds that miss the point, tell me what you typed on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
