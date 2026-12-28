---
layout: post
title: "Remove repeated text from your feeds without hiding the stories"
description: "Use Hide Text in NewsBlur’s Intelligence Trainer to remove repeated footers, newsletter links, and other boilerplate without hiding the stories."
date: 2026-12-13 09:00:00 -0800
tags: ["web", "ios", "android", "macos"]
image: /assets/hide-text-trainer.webp
feature_pages: [intelligence-training]
---

Every MacRumors story ends the same way: "This article, [title] first appeared on MacRumors.com" and a link to discuss it in their forums. Someone on the forum [asked for a way to hide that text](https://forum.newsblur.com/t/hide-certain-text-pattern-from-post-body/13982) without hiding the stories, so the Intelligence Trainer now has a Hide Text section.

Select “Discuss this article in our forums” right in the story and choose **Hide this text**. The trainer opens with those words filled in. You can edit the pattern and see what it removes before you save.

<img src="/assets/hide-text-selection.webp" alt="The MacRumors footer selected in the web reader with Hide this text next to Highlight and Train" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

You can also type a pattern directly into the trainer. For the line that includes the story title, replace the title with `*` so the same pattern works on every story. The wildcard stops at the end of the paragraph or a line break.

<img src="/assets/hide-text-trainer.webp" alt="The Hide Text section of the trainer with This article, &quot;*&quot; first appeared on MacRumors.com typed in, a Hides 1 passage in this story badge, the matching MacRumors line highlighted in pink, and two saved patterns as dark pills" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Like other classifiers, a pattern can apply to one site, a folder, or every site. A few worth setting up:

- `This article, "*" first appeared on MacRumors.com` and `Discuss this article in our forums` on MacRumors.
- `The post * appeared first on *` on all your sites, since WordPress adds it to thousands of blogs.
- `View this email in your browser` on your newsletters folder.
- `^Sponsored by .*$` as a regex, which removes a paragraph only when it starts with "Sponsored by". Regex patterns need Premium Pro.

Hide Text never hides a story or changes its score. When a story has text hidden, a "Show hidden text" link sits next to the date, and clicking it brings the text back in pink.

<img src="/assets/hide-text-story-hidden.webp" alt="The top and end of a MacRumors story about the Disney+ app, with Show hidden text next to the date and the story ending at Related Forum: iPhone" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto 12px;display: block;">

<img src="/assets/hide-text-story-revealed.webp" alt="The same story after clicking the link: the header says Hide text again and both MacRumors footer lines are back, highlighted in pink" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 12px auto 24px;display: block;">

Hidden text stays out of the Text view and Listen too. Hide Text is available now on the web with Premium Archive and Premium Pro. Set up a pattern on the web and it works on your iPhone, iPad, Mac, and Android devices the next time they fetch stories. The next app updates add “Hide this text” to the selection menu, the trainer section, and the “Show hidden text” link.

Thanks to AvocadoToast for the idea. If there's boilerplate a pattern can't catch, let me know on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
