---
layout: post
title: "X (Twitter) feeds are back on NewsBlur with usage-based billing"
date: 2026-12-08 09:00:00 -0800
tags: ["web", "ios", "android", "macos"]
image: /assets/x-feeds-newsblur-feed.png
---

X (Twitter) feeds stopped working in NewsBlur when the old free API shut down, and X now charges per post read. Rolling that cost into a flat subscription doesn't work when one reader follows two quiet accounts and another follows fifty busy ones. Now X feeds are back on NewsBlur, running on X's API and billed through the same usage credits system used by <a href="{% post_url 2026-04-02-natural-language-text-and-image-classifiers %}">natural language classifiers</a>.

Because you only pay for the posts you fetch, X feeds are open to every NewsBlur plan, including Free, with no cap on how many X accounts you can follow.

<img src="/assets/x-feeds-newsblur-feed.png" alt="The @NewsBlur on X feed open in the NewsBlur web reader in the Light theme, showing recent posts in the story list and an open post with its link, tags, and embedded image" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### How to turn it on and add accounts

1. Open **Account → Usage credits** on the web and click **Set up usage billing** to save a card on Stripe. You can add a monthly spending limit before or after turning it on.
2. Open **Add Site** (**+** at the bottom of the sidebar) and paste any public profile address, like `https://x.com/newsblur`. Old `twitter.com/username` links work too and reuse existing feeds.

<img src="/assets/x-feeds-add-site-hint.png" alt="The Add Site popup with https://x.com/newsblur entered in the box, showing the credit cost per post and per 30-day profile lookup along with a link to turn on usage billing" style="width: 70%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

If you still have older X feeds sitting paused in your sidebar, NewsBlur won't start charging for them on its own. Refresh one manually or re-add it once usage billing is on to wake it back up.

### What it costs

Each X post delivered costs 750 credits ($0.0075), which is just under a penny per post, or about 133 posts per dollar. Credits are billed at 1¢ per 1,000 ($1 per 100,000) in the same monthly pool and Stripe invoice as natural language classifiers. Paid plans spend their included monthly credits first (100 on Premium, 10,000 on Premium Archive, and 100,000 on Premium Pro), though usage billing must be on to add or fetch X feeds.

- **X post:** 750 credits ($0.0075), just under a penny per post delivered.
- **X profile lookup:** 1,500 credits ($0.015), run once when you add an account and cached for 30 days to pick up its name, bio, and avatar.
- **Empty check:** 0 credits ($0.00) when an account has no new posts.

Your first card charge runs right away once unbilled usage hits $5. After that, charges run right away at $10. At the end of the month, any remaining balance of at least $5 is billed, and anything smaller rolls over to a later month.

<img src="/assets/x-feeds-usage-credits.png" alt="The Usage credits tab in Account on the web, showing the month's credit bar, the split between natural language classifiers and X feeds with per-feed totals, the rate card, and usage billing controls with a $10 monthly limit" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### How X feeds are fetched

- **Individual public profiles only.** Lists, search feeds, and protected accounts aren't supported.
- **Replies and retweets are excluded** so you aren't paying for noise.
- **Full posts and media come through,** including long-form posts, expanded links, photos, and videos.
- **Quiet polling and daily guardrails.** Feeds check at most every two hours, back off up to 24 hours when quiet, and cap at 50 posts per feed per day.
- **Monthly limits protect your bill.** If usage hits your limit, both X feeds and natural language classifiers pause until the 1st of next month unless you raise or clear it.

### Availability

X feeds work on any plan, including Free, subject to your plan's normal site limit (64 sites on Free). Fetching happens on NewsBlur's servers, so once you turn on usage billing on the web, your X feeds update on the web and in the iPhone, iPad, Mac, and Android apps automatically. The updated **Usage credits** screen ships on the web now and comes to iPhone, iPad, Mac, and Android in their next updates.

If an X account isn't coming through the way you'd expect, or you have questions about credit usage, let me know on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
