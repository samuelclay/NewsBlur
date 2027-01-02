# Reviewing NewsBlur support fixes and replies

Use this workflow for both forum and support email. Sam can change the order, hold a case or ask for drafts only. Keep the channel's existing privacy, account and standing approval rules.

## Prepare the batch first

1. Check the requested range and existing work. Reopen a case when a reader follows up. Reuse its PR and draft, and check whether someone has already answered or shipped the fix. A thread with two readers or two fixes can need separate replies.
2. Investigate and reproduce first. Sam wants routine, well-understood fixes prepared proactively. Use a dedicated worktree per independent change and the repo's `commit-pr` workflow. Do not ask about opening each routine PR. Drive it through tests, CI and reviews. Capture matched before and after screenshots for visual changes, check what each shows and verify the uploaded links. Keep customer data out of public PRs, fixtures and screenshots.
3. Prepare a complete reply for each actionable report, including cases needing no code. Save email drafts as threaded replies in Mail. Keep private material in Mail and the private interview. Use a separate queue entry per intended reply, even if several share one PR.
4. Defer only the work that needs a product decision, private information or authorization. Continue other cases. Present blockers with concrete options. If Sam is away or asks to review later, leave a resumable list with links, status, screenshots and drafts, then wait for him to resume. Do not start a stream of questions while he is away.

## Interview one case at a time

Start with the prepared PRs, then the replies without code. Use the interactive question tool. One question per turn, one decision pending at a time. Use this order **inside the question**, with the complete clickable PR URL alone on its first line. For reply-only cases, put the direct post link or the private Mail thread reference first and omit PR-only details.

1. **N of M · PR number and title**. Link Before and After immediately below, then the specific forum post or private message. Label separate screenshot pairs by symptom. Include the reader's name. Email also needs the incoming date, recipient and subject.
2. **PR description**. Reproduce the description in the question. Explain the report, cause, fix, affected platforms, evidence before and after, remaining uncertainty, current CI, unresolved reviews and mergeability. Name any release steps. A reader should be able to decide without opening GitHub. For a reply-only case, give the finding and why no PR is needed.
3. **Reply for the exact post or recipient**. Show the entire proposed text as Sam would send it, in plain text without a block quote or truncation. Keep operational notes outside the draft. For email, include the signature and preserve the original quotation in Mail.
4. **What should I queue?** Offer concrete options, recommended first. State which actions each choice authorizes. For example, “Merge, deploy with the batch, verify and post with both screenshots”, “Merge, deploy with the batch and post text only after verification”, “Merge and hold the reply”, or “Hold both and continue”. For apps, replace the server step with “next app update”. For email, say “send” and specify any attachments. For reply-only items offer queue for posting or sending, edit, or skip. A screenshot in a PR does not authorize attaching it.

Treat feedback as feedback. If Sam asks for a change, hold that case, revise the same PR or draft, verify again and present the updated result for approval. Continue unrelated interviews while checks run. Never infer a yes from silence. Record which commit, exact draft, reply target, attachments, release and actions Sam approved. A bare approval to merge leaves sending and deployment pending. An approved “queue” option authorizes the exact delivery it describes after verification. It never means send immediately.

## Release once, then deliver

- Merge approved heads through `commit-pr`, checking each against the latest main. Queue the approved responses. Finish the interview before deploying or delivering queued responses. If Sam wants to pause, persist the queue and stop. Keep skip, hold, approved, merged, deployed and sent distinct.
- Check the final merge commit and the combined diff, including any intervening changes. Wait for the required checks on main. Run each approved server target once for the entire batch. Use `make deploy_static` for web assets or `make deploy` for Python or templates, plus `make celery` when task code changed. Never run both web targets. Verify the rollout and each fixed behavior. Mobile-only fixes require a verified merge for the next app update. They do not authorize an app release or require a server deploy.
- Before each delivery, recheck the source, latest replies, recipient, exact approved text, screenshots and release status. Hold affected replies if anything material changed or verification failed. Use the correct reply target. Send or post only approved items and verify the actual Sent message or public post and its attachments. On an ambiguous result, check for an existing delivery before retrying.
- Report merged PRs, deployment and verification results, delivered replies with links or private Sent references, and anything held or blocked. Resuming must not repeat actions or ask again for approvals that still apply.
