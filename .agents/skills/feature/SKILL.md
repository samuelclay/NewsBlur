---
name: feature
description: Post a feature to the Features Board on production and write tweets
allowed-tools: Bash, Read, Glob, Grep, AskUserQuestion
---

## Context

- Recent blog posts: !`ls -t blog/_posts/*.md | head -10`
- Current features on prod: !`./utils/ssh_hz.sh -n happ-web-01 "docker exec -t newsblur_web python manage.py shell -c \"from apps.reader.models import Feature; [print(f'{f.date.strftime(\\\"%b %d, %Y\\\")}: {f.description}') for f in Feature.objects.all()[:6]]\""`

## Writing style

All text you write (feature descriptions and tweets) must sound like a human wrote it. Avoid AI slop:
- **No em dashes or double hyphens** -- don't use dashes as punctuation at all. Restructure the sentence instead.
- **No overly polished or corporate language** -- keep it direct and natural
- **No filler phrases** like "excited to announce", "we're thrilled", "game-changer"
- Write the way a developer would describe their own product

## Your task

Create a new Feature entry on the NewsBlur production database for the topic: **{{ arguments }}**, then write tweets.

### Step 1: Find the matching blog post

Search `blog/_posts/` for a blog post matching the topic "{{ arguments }}". Read the full blog post to understand:
- What the feature does
- Key capabilities and highlights
- Which subscription tiers have access
- The blog post date and URL slug

Derive the blog URL from the filename: `https://blog.newsblur.com/YYYY/MM/DD/slug-from-filename/`
(e.g., `blog/_posts/2026-03-25-daily-briefing.md` → `https://blog.newsblur.com/2026/03/25/daily-briefing/`)

### Step 2: Study existing feature style

Look at the existing features from the Context section above. Note:
- **Length**: 1-3 sentences, concise and punchy
- **Tone**: Product-focused, highlights what's new and useful
- **Structure**: Feature description + `<a href="...">Read the blog post</a>.`
- **Content**: Leads with what it does, packs in key details, sometimes mentions tier availability
- The description field contains raw HTML (the blog link is an anchor tag)

### Step 3: Write 4 feature options, mostly problem first

Sam almost always picks the option that opens with the problem, so that framing is the default and most of the options are variations on it.

A problem-first description opens with what the reader could not do, or had to put up with, before this feature, in plain words. The next sentence says what is new and what it does. Availability comes last when the post gives it. The one Sam chose for Describe:

> You no longer need to know what a site is called to find it. Write what you want to read in the new Describe tab and NewsBlur comes back with feeds that match, including sites it has never seen before. Included with Premium Archive and Premium Pro.

Write 4 descriptions, each following the existing style:

- **Three problem-first variations.** Make them different from each other, not rewordings of one sentence. Vary:
  - which side of the problem the first sentence opens on: the reader's situation ("You no longer need to..."), the old limit of the product ("Until now Add Site could only..."), or one concrete moment when the problem shows up
  - length, from two short sentences to three fuller ones
  - which detail follows the opening: how it works, a concrete example, where it shows up, or which plans include it
- **One contrast option** that leads with what the feature does, so there is something to compare against.

Take the problem from the blog post's own opening. Don't invent a pain the post doesn't describe, and don't make the problem sound bigger than the post does.

Present all options as plain text in the conversation (not inside AskUserQuestion previews, which truncate HTML). Number each option and include the full text with the HTML blog link. Put the problem-first variation you would post first.

### Step 4: Ask the user to choose a feature

Use AskUserQuestion (single-select, no previews) to ask which option they prefer. List the problem-first variation you recommend first with "(Recommended)" at the end of its label, then the other two problem-first variations, then the contrast option. Use labels that say how each one opens (e.g., "Reader's situation (Recommended)", "Old limit of Add Site", "A concrete moment", "What it does"), and put each option's full text in its description so the choice can be made from the dialog alone.

### Step 5: Post to production

Once the user picks an option, create the Feature on production:

```bash
./utils/ssh_hz.sh -n happ-web-01 "docker exec -t newsblur_web python manage.py shell -c \"
from apps.reader.models import Feature
import datetime
f = Feature(
    description='<THE CHOSEN DESCRIPTION WITH HTML LINK>',
    date=datetime.datetime.utcnow() + datetime.timedelta(minutes=1)
)
f.save()
print(f'Created Feature #{f.id}: {f}')
\""
```

Make sure to properly escape quotes in the description for the nested shell command.

### Step 6: Confirm feature

Report the Feature ID and that it's live on production.

### Step 7: Write tweet sets, mostly problem first

Write 4 **sets** of tweets (each set is 2-3 tweets that work as a thread or standalone posts). Each tweet should:
- Be under 280 characters (excluding the URL, which Twitter shortens)
- End with the blog post URL on its own line
- Follow the writing style rules above (no em dashes, no AI slop)

The same preference applies here: Sam picks the set that opens with the problem. So:

- **Three sets are problem first.** The first tweet of each opens with the problem the feature removes, and the following tweets say what is new, how it works, and who gets it. Make the three open on different sides of the problem, the same way the feature options do (the reader's situation, the old limit, a concrete moment), and vary how many tweets each has and which details they carry.
- **One contrast set** takes another angle: concrete examples, how it works step by step, or short and punchy.

List the problem-first sets first, and say in one line above them which set you would post.

Present all sets as plain text in the conversation, clearly numbered and ready to copy. Do NOT use AskUserQuestion for tweet selection. The user will copy the set they want directly.
