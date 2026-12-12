---
layout: post
title: "Restyle everything: feeds, story titles, and stories"
date: 2026-12-11 09:00:00 -0800
tags: ["web", "ios", "android", "macos"]
image: /assets/reader-redesign-grid-dark-framed.jpg
---

NewsBlur has looked about the same for a long time. You could pick a font, a size, and a theme, and that was most of it. I've spent the fall redrawing the three places you spend your time in, the feed list, the story titles, and the story itself, and giving each one its own **Style** menu full of presets.

Every picture below is the same handful of stories. Nothing changed between them but the style and the theme.

### Story titles

Sixteen ways to draw a row, from a compact line to a full photo. This is **Card**, in the Warm theme.

<img src="/assets/reader-redesign-story-titles-warm-card.png" alt="Four stories from Cookie and Kate and Kitchn in the Warm theme, each drawn as a rounded cream card with its title, preview text, site and time, and a thumbnail on the right" style="width: 62%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Cover**, in Dark, hands the whole row to the photo.

<img src="/assets/reader-redesign-story-titles-dark-cover.png" alt="The same stories in the Dark theme, each a full-width photo with the title, site, and time in white over the bottom of it" style="width: 62%;margin: 24px auto;display: block;">

**Dateline**, in Gray, puts a timeline down the left side.

<img src="/assets/reader-redesign-story-titles-gray-dateline.png" alt="The same four stories in the Gray theme with a vertical timeline of times and colored site dots on the left, titles and previews in the middle, and thumbnails on the right" style="width: 62%;margin: 24px auto;display: block;">

### The story

Twenty headers for an open story. **Cover** puts the title over the story's lead photo.

<img src="/assets/reader-redesign-story-header-dark-cover.png" alt="Peanut Butter Blossoms open in the Dark theme with the Cover header: the site name, title, author, date, reading time, and tags in white over the story's photo above dark serif body text" style="width: 90%;margin: 24px auto;display: block;">

**Section**, in Warm, leads with the story's first tag like a magazine section.

<img src="/assets/reader-redesign-story-header-warm-section.png" alt="The same story in the Warm theme with the Section header: a colored square and uppercase first tag above the serif headline, separated by a thin rule from the site, date, author, and underlined tags over a bold bottom rule" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

**Dateline**, in Light, stamps the date in a card beside the headline.

<img src="/assets/reader-redesign-story-header-light-dateline.png" alt="The same story in the Light theme with the Dateline header: a calendar date card to the left of the headline, site icon, time, author, and tags" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### The feed list

Twelve layouts for your sites and folders. **Cards**, in Gray, gives each folder a card of its own, while **Color dots**, in Dark, trades each site's icon for a dot in its color.

<div style="display: flex;flex-wrap: wrap;gap: 24px;justify-content: center;align-items: flex-start;margin: 24px auto;">
  <img src="/assets/reader-redesign-feed-list-gray-cards.png" alt="The Cooking, Tech, and Writers folders in the Gray theme drawn as rounded cards with site icons and round unread counts" style="width: 286px;max-width: 100%;display: block;">
  <img src="/assets/reader-redesign-feed-list-dark-dots.png" alt="The same Cooking, Tech, and Writers folders in the Dark theme with a colored dot in front of each site and plain unread counts on the right" style="width: 286px;max-width: 100%;display: block;">
</div>

And **Large**, in Light, gives each site a tinted icon badge and its unread count underneath.

<img src="/assets/reader-redesign-feed-list-light-large.png" alt="The same Cooking, Tech, and Writers folders in the Light theme using the Large preset, with uppercase folder labels, tinted square icon badges, bold site names, and colored unread counts underneath each site" style="width: 44%;max-width: 286px;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Grid and Magazine

The Grid and Magazine views get sixteen presets apiece, and each view remembers its own. This is **Framed** in the Grid, in Dark.

<img src="/assets/reader-redesign-grid-dark-framed.png" alt="The Cooking folder in the Dark theme using the Framed Grid preset, showing three columns of framed story cards with photos, site icons, titles, and previews" style="width: 100%;margin: 24px auto;display: block;">

**Cover**, in Light, fills each tile edge to edge with the photo.

<img src="/assets/reader-redesign-grid-light-cover.png" alt="The same Cooking folder in the Light theme using the Cover Grid preset, with tall edge-to-edge story photos, site pills at the top left, and white titles at the bottom" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

And **Overlapping Card** in Magazine, in Light.

<img src="/assets/reader-redesign-magazine-light-overlap.png" alt="The same Cooking folder in Magazine view in the Light theme using the Overlapping Card preset, with a centered lead photo, a green tag pill, and an overlapping white headline card" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Where to find it

On the web there are three **Style** buttons: at the bottom of the feed list, at the top of the story titles, and in the bottom right corner, which also replaces the old five-button layout bar. Each opens the menu for its own area, with tabs across the top to jump to the other two and a **View** switcher to flip between Full, Split, List, Magazine, and Grid per feed or folder. Pick a preset and the reader changes behind the menu as you click.

<img src="/assets/reader-redesign-style-menu-light.png" alt="The Story titles Style popover in the Light theme anchored to the Grid Framed pill in the bottom right taskbar, showing the Feeds, Story titles, and Story tabs, the Full, Split, List, Magazine, and Grid switcher, a Saved for this folder pill, grouped presets, and Grid layout controls" style="width: 68%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Every preset is just a starting point. Underneath them, every piece is customizable on its own: you can change the order, weight, size, color, and styling of titles, bylines, previews, and counts, or hide entire parts altogether.

In the iPhone, iPad, Mac, and Android apps, Style is in the toolbar of the feed list, the story list, and the story. On a phone it opens as a half sheet, so you can watch the list change above it.

We went in a bunch of different directions with these presets, from classic print layouts to photo covers and quiet lists. I'd love to hear which ones you settle on, and what other directions you'd like to see.

### A new logo

Along with the new styles, NewsBlur has a new mark: an eight-ray sun paired with the original Erbar lettering from NewsBlur's wordmark. It shows up across the web site, favicon, blog, and browser extensions, with light and dark app icons across iPhone, iPad, Mac, and Android.

<img src="/assets/reader-redesign-window-light.png" alt="The new NewsBlur folded eight-ray sun logo, wordmark, and app icon shown side by side on light and dark backgrounds" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Availability

Style and the new logo are live on the web now and come to the iPhone, iPad, Mac, and Android apps in their next update. If a preset looks wrong in your theme, tell me which one on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
