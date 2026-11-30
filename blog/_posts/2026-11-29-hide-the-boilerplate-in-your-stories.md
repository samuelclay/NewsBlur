---
layout: post
title: "Hide the boilerplate that feeds tack onto every story"
date: 2026-11-29 09:00:00 -0800
tags: ["web", "ios", "android"]
---

Some feeds wrap every story in the same few lines. A popular WordPress plugin adds "The post [title] appeared first on [site]." to the bottom of every single post. Other feeds open each excerpt with the same little greeting before getting to the point. Someone on the forum [asked for a way to hide that text](https://forum.newsblur.com/t/hide-certain-text-pattern-from-post-body/13982) without hiding the stories themselves, and I wanted the same thing. So there's a new filter in the Intelligence Trainer called Hide Text.

### Hide Text in the trainer

Open the trainer on a story and you'll find Hide Text right under Story Text. Type the text you want gone, and use a * for the parts that change from story to story. `The post * appeared first on *` catches that WordPress footer no matter which post or site it names. A * only reaches the end of its own paragraph, so a pattern can't run on and swallow the rest of the story.

<img src="/assets/hide-text-web-trainer.webp" alt="The Hide Text section of the trainer with The post * appeared first on * typed in, a Hides 1 passage in this story badge, the matching Brownstoner footer highlighted in pink, and the saved pattern as a dark pill with an eye icon" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

As you type, the trainer shows you exactly what the pattern would take out of the story you're training, highlighted in pink. If it says "Not found in story", the pattern doesn't match yet, so you can adjust it before you save. Once you save, the stories you have open are cleaned up right away.

Like every other classifier, a Hide Text pattern applies to one site, a folder, or all of your sites. That WordPress footer shows up on hundreds of unrelated blogs, so it's a good one to set once for everything. Your saved patterns are also listed in Train this site, and on the web in Manage Training, so you can turn one off even when no story in front of you has that text anymore. If you're on Premium Pro, you can switch a pattern to Regex for anything a * can't describe.

### The story stays, the text goes

This is different from Hide in the trainer, which hides whole stories. Hide Text never changes a story's score. The story shows up exactly where it would have, just without the boilerplate. Your other classifiers still read the full story, so a text classifier that matches something in that footer still matches.

When a story had text taken out, a "Show hidden text" link sits next to the date.

<img src="/assets/hide-text-web-header.webp" alt="A Brownstoner story with Show hidden text next to the date and the story ending after Read More, with no footer" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Click it and the text comes back, highlighted in pink like a story change, so you can see exactly what your pattern caught. Click "Hide text again" to put it away.

<img src="/assets/hide-text-web-revealed.webp" alt="The same story after clicking the link: the header now says Hide text again and the footer The post Top 10 Brooklyn Real Estate Listings appeared first on Brownstoner is back, highlighted in pink" style="width: 90%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Hidden text stays out of the Text view too, and Listen skips it, so you won't hear "appeared first on" read aloud at the end of every story.

### On iOS, Mac, and Android

The text is removed on the server, so the iOS, Mac, and Android apps show cleaned stories as soon as you set up a pattern, even before you update them. The next versions of the apps add the Hide Text section to their trainers and the Show hidden text link to their stories.

<div style="display: flex;gap: 24px;justify-content: center;flex-wrap: wrap;margin: 24px auto;">
{% include mobile-release-phone.html image="/assets/ios-hide-text-trainer.webp" device="iphone-air" alt="The Hide Text section of the trainer on iPhone, with The post * appeared first on * typed in, Hides 1 passage in this story, the Brownstoner footer highlighted in pink, and the saved pattern as a dark pill" %}
{% include mobile-release-phone.html image="/assets/android-hide-text-trainer.webp" alt="The Hide Text section of the trainer on Android, with the saved pattern as a dark pill, The post * appeared first on * typed in, Hides 1 passage in this story, and the footer highlighted in pink" %}
</div>

<div style="display: flex;gap: 24px;justify-content: center;flex-wrap: wrap;margin: 24px auto;">
{% include mobile-release-phone.html image="/assets/ios-hide-text-revealed.webp" device="iphone-air" alt="A Brownstoner story on iPhone after tapping the link: the header says Hide text again and the footer is back in pink" %}
{% include mobile-release-phone.html image="/assets/android-hide-text-revealed.webp" alt="The same Brownstoner story on Android after tapping the link: Hide text again under the date and the footer back in pink" %}
</div>

### Availability

Hide Text is available now on the web for Premium Archive subscribers, and regex patterns need Premium Pro. The trainer section and the Show hidden text link come to iOS, Mac, and Android with their next updates. Thanks to AvocadoToast for the idea. If there's a bit of boilerplate a pattern can't catch, let me know on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
