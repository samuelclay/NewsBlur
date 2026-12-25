---
layout: post
title: "Reddit RSS feeds are back on NewsBlur"
description: "Reddit RSS feeds work again on NewsBlur after Reddit's network security blocks. Follow any subreddit, user, multireddit, comment thread, or search feed."
date: 2026-11-21 11:18:05 -0800
tags: ["web"]
image: /assets/newsblur_logo_512.png
feature_pages: [reddit-and-x]
---

In the middle of October, Reddit started refusing NewsBlur's requests for subreddit feeds with 403 and 429 errors and "You've been blocked by network security" responses. By early November, every Reddit RSS feed in NewsBlur had stopped updating. It [came up on the forum](https://forum.newsblur.com/t/13890) right away, alongside news that Reddit is retiring its public RSS feeds.

Since November 10, Reddit feeds are working again on NewsBlur. NewsBlur now gets Reddit posts from [RedListen](https://redlisten.com), a service that serves Reddit's own listings. Subreddit, user, multireddit, comment, and search feeds all update again, and existing subscribers don't need to change anything.

### How to follow a subreddit in NewsBlur

If you are looking for a way to keep reading Reddit in an RSS reader after Reddit's network security blocks and RSS shutdown, open **Add Site** (**+** at the bottom of the sidebar) on [NewsBlur](https://www.newsblur.com/) and paste any public Reddit URL:

- A subreddit like `https://www.reddit.com/r/programming`
- A user profile, multireddit, comment thread, or Reddit search URL

NewsBlur turns it into a feed automatically, and it works on every NewsBlur plan including Free.

### What's different

RedListen has a monthly limit on how many posts it returns, so NewsBlur reads Reddit a little differently than it used to:

- **Subreddits are checked about once an hour,** many at a time. Quiet subreddits get every post. The busiest ones get a share of their posts, and that share grows with the number of NewsBlur readers following them.
- **Hot and Top feeds read the same as New.**
- **Reddit's front page, r/all, and r/popular aren't available,** and those feeds will say so.
- **Comment thread and search feeds update at most twice a day,** and less often while they're quiet. Comment threads older than 30 days can't be fetched anymore.
- **Refreshing a Reddit feed yourself still fetches it right away,** and so does adding a new one.
- **Posts keep their formatting.** Reddit sends post text as plain text with formatting marks, and NewsBlur turns it into paragraphs, links, emphasis, code, quotes, and lists. Images come through too.
- **Personal Reddit RSS feeds,** the ones with `?feed=` in the address, still come straight from Reddit for as long as Reddit serves them.

### Availability

It's been live since November 10. It all happens on NewsBlur's servers, so it works on the web and in every app without an update. If a subreddit isn't coming through the way you'd expect, let me know on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
