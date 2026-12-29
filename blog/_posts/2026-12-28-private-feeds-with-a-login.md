---
layout: post
title: "Subscribe to feeds that require a login"
description: "Sign in to RSS, Atom and JSON feeds in NewsBlur with HTTP Basic, a bearer token, a cookie or a custom header."
date: 2026-12-28 09:00:00 -0800
tags: ["web"]
image: /assets/private-feeds-basic.png
---

Click the RSS link on a site you pay for and there’s the full text of every story. Paste that same address into NewsBlur and the site sends back a login page. Your browser knows you’re signed in. NewsBlur has to fetch the feed on its own.

So I’ve added **Feed login**. You can now subscribe to feeds that use HTTP Basic, a bearer token, a cookie or a custom header. NewsBlur signs in for you every time it checks for new stories.

<img src="/assets/private-feeds-basic.png" alt="Add site with the HTTP Basic login form open for a Standard Ebooks collection" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Signing in to a feed

On the web, click the **+** at the bottom of the sidebar or press `a`. Paste the feed’s HTTPS address and click **Feed login**. If you click **Add site** first and the publisher asks you to sign in, the form opens automatically.

For **HTTP Basic**, enter the username and password the publisher gave you. Some feeds only need an email address. A reader on the forum [wanted to follow the Martian collection at Standard Ebooks](https://forum.newsblur.com/t/issue-with-website-with-multiple-feeds/14000). For that one, enter your contributor email as the username and leave the password blank.

If the publisher gives you a different way to sign in, choose it from the same menu.

* For **Bearer token**, paste just the token. NewsBlur adds the `Bearer` prefix.
* For **Cookie**, paste the name and value together, as in `session=abc123`.
* For **Custom header**, enter the header name, like `X-API-Key`, in one field and the key in the other.

<img src="/assets/private-feeds-header.png" alt="Custom header selected with X-API-Key entered as the header name" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Click **Add site** and NewsBlur tries your login before subscribing. Your copy of the feed is private, so other readers can’t find it in search or subscribe to it.

### Already subscribed?

Open the site’s menu and choose **Site Settings → Feed login**. You can sign in to a feed you already follow without losing your folder, custom title or notifications.

<img src="/assets/private-feeds-settings.png" alt="The Feed login tab in Site Settings with an Update login button" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

If your password changes or a token expires, come back here to update it. NewsBlur checks that the new login works before replacing the old one.

### Availability

Feed login is available on the web with [Premium Archive or Premium Pro](https://newsblur.com/?next=premium). Use the final HTTPS address of the feed, since NewsBlur won’t follow redirects when signing in. The login applies to the feed only. It doesn’t unlock articles in Text view.

Did I miss a way to sign in? Let me know on the [NewsBlur forum](https://forum.newsblur.com). Just the name of the login method is enough.
