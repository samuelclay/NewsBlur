---
layout: post
title: "Feeds you sign in to are yours alone"
description: "Add a login to a feed in NewsBlur and get a private copy that other readers can’t find in search or subscribe to."
date: 2026-12-28 09:00:00 -0800
tags: ["web"]
image: /assets/private-feeds-stories.png
---

If you and I subscribe to the same blog, NewsBlur fetches it once for both of us. That works fine until you pay for a subscription and the very same feed address gives you the whole story and me the first paragraph.

Now when you sign in to a feed, NewsBlur fetches a separate copy just for you. Other readers can’t find your copy in search or subscribe to it. If I want the whole story, I’ll need my own subscription.

<img src="/assets/private-feeds-stories.png" alt="A lock above the story titles marks this feed as private. Other readers can’t find it in search or subscribe to it." style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Adding a private feed

On the web, click the **+** at the bottom of the sidebar or press `a`. Paste the feed’s HTTPS address and click **Feed login**. If you click **Add site** first and the publisher asks you to sign in, NewsBlur opens the login form for you.

<img src="/assets/private-feeds-add-site.png" alt="Add site with a Feed login button below the feed address" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

A reader on the forum [wanted to follow the Martian collection at Standard Ebooks](https://forum.newsblur.com/t/issue-with-website-with-multiple-feeds/14000). For that feed, choose **HTTP Basic**, enter your contributor email as the username and leave the password blank. Then click **Add site**.

<img src="/assets/private-feeds-basic.png" alt="The Standard Ebooks Martian collection in Add site with HTTP Basic selected and an optional password" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

HTTP Basic also works with a username and password. If your publisher gives you a bearer token, a cookie or a custom header for the feed, choose that instead.

NewsBlur encrypts the feed address and login and uses them each time it checks for new stories. Use the final feed address, since NewsBlur won’t forward your login through a redirect. The login applies only to the feed. It doesn’t sign you in to the publisher’s website or unlock articles in Text view.

### Already subscribed?

Open the site’s menu and choose **Site Settings → Feed login**. You can add a login to a feed you already follow and keep it in the same folder with your custom title and notifications. Everybody else keeps getting the public feed.

<img src="/assets/private-feeds-settings.png" alt="The Feed login tab in Site Settings with empty fields for replacing a saved login and an Update login button" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

If your password changes or a token expires, come back here to update it. NewsBlur checks that the new login works before replacing the old one. Unsubscribing removes the saved login.

You can add and update feed logins on the web with [Premium Archive or Premium Pro](https://newsblur.com/?next=premium). If you run into trouble, let me know which publisher and login method you’re using on the [NewsBlur forum](https://forum.newsblur.com). Please keep your private feed address and login out of the post.
