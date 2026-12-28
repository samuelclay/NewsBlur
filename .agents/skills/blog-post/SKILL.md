---
name: blog-post
description: Write a blog post for a new feature based on the current branch changes
---

## Your task

Write a blog post announcing a new NewsBlur feature based on the changes in the current branch. The blog post should match NewsBlur's voice and style.

**Arguments provided:** {{ arguments }}

Use the arguments to determine:
- **Length**: short (2-3 paragraphs), medium (standard feature announcement), or long (in-depth with history/context)
- **Tone**: Any specific tone guidance (excited, technical, casual, etc.)
- **Focus**: Any specific aspects to emphasize

### Steps to execute

1. **Analyze the branch changes** to understand the feature:
   ```bash
   git log main..HEAD --oneline
   git diff main..HEAD --stat
   ```

   Then read the full diff to understand what was built:
   ```bash
   git diff main..HEAD
   ```

2. **Read the last 10 blog posts** to match the voice and style:
   ```bash
   ls -t blog/_posts/*.md | head -10
   ```

   Read each of these files to understand:
   - The conversational first-person voice
   - How features are introduced and explained
   - Screenshot placement and formatting
   - Section structure (headers, examples, etc.)
   - How posts end (forum link, availability info)

3. **Write the blog post** following these guidelines:

   **Front matter:**
   ```yaml
   ---
   layout: post
   title: <compelling title that describes the feature>
   date: YYYY-MM-DD 09:00:00 -0700  # 9am Pacific on the publish date
   tags: ["web"]  # or ["ios"], ["android"], or multiple
   ---
   ```

   Always set `date` to 9am Pacific on the publish date, the same date as the filename. Use `-0700` during daylight time (second Sunday of March to first Sunday of November) and `-0800` otherwise. `blog/_config.yml` sets `timezone: America/New_York`, so a post dated only by its filename publishes at midnight Eastern, and feed readers in Pacific time show it on the previous evening.

   **Voice and style:**
   - First-person conversational tone ("I wanted...", "You can now...")
   - Start with the problem or motivation, then introduce the solution
   - Be direct and practical, not marketing-speak
   - Include real examples of how to use the feature
   - No em dashes or hyphens as punctuation. Restructure sentences instead.
   - Avoid AI slop: no overly polished language, no filler phrases like "excited to announce"

   **What to write and what to leave to the screenshots:**
   - Say how the feature works and how people get to it. Those two are the post.
   - Don't describe what a screenshot already shows. No tour of the parts of a card or dialog, no sentence under an example saying what came back, no section on a side panel (a history list, a settings row) unless that panel is the feature. Readers can read the screenshot.
   - Cover every way in: the main screen, any shortcut that leads to it (a box that hands off to it, a menu item, a key), and each platform it ships on. Each way in gets a sentence or two and its own screenshot.
   - State availability plainly: which plans, what limits, which platforms have it now and which get it in their next update.

   **Screenshots:**
   - Use real screenshots whenever the feature is running somewhere you can reach: staging if the branch is deployed there, otherwise the worktree's local stack. Capture the web in the light theme, crop to the feature, and save the images to `blog/assets/` with the post. Check each image by opening it before you reference it.
   - Use a placeholder only for a shot you could not capture, and say so in the report:
     ```html
     <!-- SCREENSHOT: description of what to capture -->
     <img src="/assets/FILENAME.png" style="width: 80%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">
     ```
   - Adjust width (50%, 60%, 80%, 90%, 100%) based on content
   - Phone screenshots go through `{% include mobile-release-phone.html image="/assets/NAME.png" alt="..." %}`, which draws the device around a raw 720 pixel wide capture. A file name containing `android-` gets the Galaxy frame; anything else gets the iPhone frame.
   - Nothing personal goes in a published capture. Hide Sam's own entries (his searches, private feeds, account details) before capturing, and look at every headline and thumbnail: leave out a capture that leads with something violent, adult or otherwise wrong for the company blog.

   **Examples:**
   - A feature that returns results (a search, discovery, anything an AI writes) is best shown by several real examples. Give each one as the input in bold followed by its screenshot, with no commentary.
   - Run more examples than you need and keep the ones that show the feature at its best. An example whose first results are stale, broken, duplicated or off the point is not kept, and neither is one you had to explain.
   - If good examples are hard to find because the feature itself ranks poor results first, tell Sam. That is a finding about the feature, not something to hide by picking around it.

   **Structure (for medium/long posts):**
   - Opening paragraph: Problem/motivation + solution announcement
   - "How it works" or "How to use it" section
   - How to get to it: each way in and each platform, with its screenshot
   - The examples, when the feature has them
   - Closing: Availability info + forum link for feedback

   **Filename format:**
   ```
   blog/_posts/YYYY-MM-DD-slug-title.md
   ```
   Use the publish date (today unless the user names another day) and a URL-friendly slug. It must match the `date` in the front matter.

4. **Create the blog post file** using the Write tool with the full content.

5. **Start the Jekyll server** to preview:
   ```bash
   cd blog && bundle install && bundle exec jekyll serve --port 4000 --destination /tmp/newsblur-blog-preview
   ```

   Run `bundle install` first to ensure gems are up to date. Keep `--destination` outside the repo: a plain `jekyll serve` writes a development build into the committed `blog/_site`, without the fonts, analytics and comments. Other worktrees often hold port 4000, so check with `lsof -nP -iTCP:4000 -sTCP:LISTEN` and pick the next free port. Report that Jekyll is running and the URL to preview it.

   Sam reads previews from his other devices. When Tailscale is running on this machine, serve on its tailnet address (`--host <the machine's Tailscale IP>`) and give him the link with the machine's tailnet name in place of `localhost`. That address is reachable only from his tailnet. Never write the tailnet name into a committed file.

6. **Report what was created:**
   - The filename and path
   - The title
   - The preview link from step 5
   - Which screenshots are real captures and where each came from (staging, the local stack, a simulator), and any placeholder that is left with what it needs
   - Every fact in the post Sam should confirm before it goes out: prices and limits, dates, what is live and what ships later

7. **When the post is final**, regenerate the committed site and commit the post, its assets and `blog/_site` together:
   ```bash
   make blog-build
   ```

   `make blog-build` builds with `JEKYLL_ENV=production`, which the fonts in `blog/_includes/head.html`, Google Analytics and Disqus comments need. Never commit the output of a plain `jekyll build`. The diff should touch only the new post, its assets, the feeds and the index pages; if older post pages change, the build was not a production build. Deploy with `make blog` once the commits are on `main`.
