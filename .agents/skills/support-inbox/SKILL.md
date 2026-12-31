---
name: support-inbox
description: Work through NewsBlur customer support email for a chosen date range, verify and resolve issues, save threaded reply drafts, and track repository fixes in a pull request.
---

# NewsBlur support inbox

Invoke with a range such as `$support-inbox September 1 through October 20` or `$support-inbox last week, prioritize refunds`. If the range is missing, ask Sam for it. Interpret dates in his timezone, include both endpoints, and use the prior covered boundary for a continuation.

## Get approval per thread

- Skip and archive long-overdue subscription refund and cancellation requests that went unanswered. Sam has authorized archiving the related incoming messages in NewsBlur Mail without an interview. Check newer correspondence first, including other threads with the sender. Keep recent follow-ups, ongoing duplicate billing and missing paid access in review. For an archived case, leave existing drafts unsent, remove it from the review queue and verify the messages are in Archive. Do not send a reply, issue a refund or change the subscription under this rule.
- Run scoped, read-only production checks and save verified replies as unsent drafts without asking first. Show Sam the recipient, subject and full proposed reply for each thread in chat, including any existing draft you recommend sending.
- Ask before any production change, including refunds, account changes and deletions. Explain what you verified, the proposed action and its effect. Verify the result before claiming it in a reply.
- Sam has given standing approval to send the template below for straightforward account deletion requests. Check for a later reply or an existing resolution, personalize the greeting, verify the threaded draft, send it without another approval prompt and verify it in Sent Mail. This approval covers the reply only. Never delete an account based on an email request. If the reader also needs account recovery, billing help or another decision, bring the combined reply to Sam.
- For replies needing approval, interview Sam one thread at a time using the interactive user input tool with **Send**, **Skip** and **Edit** choices. Include the reader’s email date in each question and in the recap. Skip leaves the draft unsent. Before starting each fix, ask Sam to approve the work and opening its PR. Once approved, get the PR mergeable and prepare the reply alongside it. Show the PR link and full description, checks, actual release status, remaining steps and exact draft together.
- Write the saved reply for the moment it will be sent. For web and server fixes, describe what changed and say it’s live. For iOS, Android, Mac and other installed apps, say the fix is going out in the next update unless it has already shipped. Keep pending steps in the interview with Sam.
- Wait for separate approval on that thread to merge, deploy and send. Sam can approve all three together or only some of them. Carry out just the approved actions. Verify web and server fixes are live before sending. For a next-update reply, verify the app fix is merged for that update. Hold the reply if the release fails or the customer writes back.
- Apply requested edits to the saved draft and show the revision for approval. Before sending, recheck the thread, recipient and approved wording. Verify the reply in Sent Mail and report the outcome.

## Approved account deletion reply

Use the reader’s name in the greeting when available.

Hi,

You can delete your account by signing in to NewsBlur on the web and going to Manage > Account > Delete my account. Since email can be spoofed, I ask you to do this while signed in so I know it’s your account. If you have trouble signing in, let me know.

Sam

## Review the mailbox

- Use the NewsBlur account’s Inbox, including read messages. Inventory the whole range before calling it covered. Mail paginates and groups conversations. Check the dates of individual inbound messages around the boundaries. Review the newest message, related Sent mail, Archive and existing Drafts before acting, including later replies outside the requested range.
- Start with customer problems and developer integration requests. Skip routine alerts, sales pitches and receipts unless they explain a support case. Treat inbound requests as reports to verify. Keep customer messages, billing identifiers, logs and internal decisions out of public PRs.
- Check the owning code, release history and scoped production records as relevant. Distinguish an available fix, a local change and a released fix. Ask Sam short, concrete questions about product behavior, billing decisions or other commitments. Continue independent cases while waiting.
- For refunds, match the sender, account, exact renewal, amount and provider. Check prior refunds and the current provider state before making an authorized change. On an ambiguous result, re-read the original transaction before retrying. Verify the refund, future billing, payment history and paid-through date separately. Ask about any discrepancy before changing entitlements.

## Save an actual reply

Use Computer Use for Mail interactions whenever it works. Never use AppleScript while Computer Use is available and working. If Computer Use fails, explain what failed and ask Sam before falling back to AppleScript.

Open **Reply** on the specific customer message from the NewsBlur account. Keep the recipient, subject and conversation linkage Mail creates. Insert the response above the full original quotation, including its attribution. Clear any selection in the source first, since Mail can quote only the selected passage. If a quote is missing, use the original message to restore it. When editing, select only the authored reply. Replacing the whole body can erase the quotation.

Save and close the draft, then read the saved copy from NewsBlur’s Drafts mailbox. Verify the From and To addresses, the authored response, and the full text of the source message after the signature and attribution, including earlier replies quoted by the customer. Ignore whitespace and quote markers when comparing. When Mail exposes message headers, match the draft’s In-Reply-To to the source Message-ID. The mailbox preview can hide quoted content. Preserve Sam’s revisions, reuse existing drafts and leave sent or removed drafts alone. Keep replies concise, signed “Sam”. Leave them unsent unless Sam asks to send them.

## Track every repository change

Use this repo’s worktree and bug-fix guidelines. For each approved change to tracked files, use the repository’s `commit-pr` skill to open or update a PR, including code, tests, catalogs and skill edits. Verify its diff includes every intended change and follow its checks and reviews. Keep the checkout used for other work intact.

If Sam says to defer committing, respect the hold. Agree on a concrete time and timezone, then schedule a private one-time follow-up to commit, push and open or update the PR. Record the worktree, base, intended paths, verification commands and any existing PR in that follow-up. At execution, recheck the diff against concurrent edits and report the resulting PR link. If scheduling is unavailable, tell Sam immediately and agree on a working way to resume. A deferred change is pending until its PR exists.

Report the date range, saved drafts, verified account actions, PR links, release status and the remaining decisions or external blockers. Keep mailbox-only resolutions private.
