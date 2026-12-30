---
name: commit-pr
description: >-
  Use when the user runs /commit-pr, says "commit and push", "open a PR",
  "ship this", asks to update an existing PR with new changes, or asks to
  resolve PR review comments in the NewsBlur repo. Commits, opens or updates
  the PR, pre-flights what CI runs, then stays on the PR until it is verifiably
  clean: marked ready for review, green required checks, and zero unresolved
  Claude/Codex review threads on the current head. Other skills (investigate-forum)
  call this for the push-to-clean-PR loop instead of repeating it.
---

# /commit-pr

Commit pending changes and open or update a PR, then watch CI and the automated review bots through to green and resolved. Adapted for NewsBlur from the Tavus skillshare `commit-pr` skill; the CI and review-thread loop is the same, the repo specifics are NewsBlur's.

## Goal: what "done" means

The goal is a **verified-clean PR**, not a pushed branch. Immediately before ending the turn, re-run the live checks and confirm all of the following on the **current head SHA**:

1. Every required check is green (`gh pr checks`).
2. Zero unresolved Claude/Codex review threads (the GraphQL query in section 6, run fresh; never trust a result from before the last push).
3. The PR is marked **ready for review**. Draft is this skill's starting state, never its ending state, unless the user explicitly asked for a draft in this run.

Review-task state, not a fixed delay, decides when the review wait is over. Ending the turn while a review workflow is queued or running, or while an unresolved automated review thread exists, is a failure of this skill. If no review check is pending for the current head, run the final thread query immediately; do not wait out a timer. Every wait is on a known action: each pending check belongs to a workflow whose recent run durations are queryable (section 5), so size the wait from that record, never from a guessed interval.

If genuinely blocked (a review check is stuck, CI is broken by something outside this PR, a comment needs a decision only Sam can make), end the turn by stating exactly what is unresolved and why. Never imply the PR is clean when the final verification did not run or did not pass.

## NewsBlur specifics

| Thing | Value |
|---|---|
| Repo | `samuelclay/NewsBlur`, default branch `main` |
| PR template | none; use the body the caller supplies, else the generic default at the bottom |
| CI on pull requests | `tests.yml` (Django Tests: `node-tests`, `test (core)`, and `test (team)` shards), `ios-actions.yml` (iOS Tests, only when the PR touches `clients/ios/` or that workflow), `android-actions.yml` (Android Tests) |
| Review bots on pull requests | `claude-pr-review.yml` (Claude PR Review, on the Claude Max subscription via `CLAUDE_CODE_OAUTH_TOKEN`; runs on open, reopen, ready_for_review, and synchronize, posting one top-level summary per PR and inline threads after) and the ChatGPT Codex GitHub App (`chatgpt-codex-connector[bot]`, on the ChatGPT subscription via `chatgpt.com/codex/settings/code-review` automatic reviews or `@codex review`; reads `## Review guidelines` in `AGENTS.md`) |
| Commit subjects | Plain imperative sentence, no conventional prefix (`Fix`, `Add`, `Never ration ...`). Match `git log --oneline -10`. |
| Commit trailers | The attribution lines from the current session's system reminder (`Co-Authored-By`, `Claude-Session`) |
| PR footer | `🤖 Generated with [Claude Code](https://claude.com/claude-code)` then the session URL, per the session reminder |
| Labels | Whatever the caller asks for (`forum` for forum-triage PRs) |
| Python style | Black line length 110, isort profile black, flake8 |
| Tests | Run inside Docker: `docker exec -t newsblur_web[_<worktree>] python manage.py test <scope> --noinput --keepdb -v 1`. Never a local Python. Each worktree has its own Postgres and Mongo test databases, and `--keepdb` keeps only the Postgres one between runs; Redis and Elasticsearch stay shared by every checkout. |
| Worktrees | Feature work lives in `.worktree/<branch>` with containers `newsblur_*_<branch>`; see CLAUDE.md |

## Workflow

### 0. Identify where you are and what CI will check

```bash
git rev-parse --show-toplevel
git branch --show-current
ls .github/workflows/
```

Cache these for the run. If the branch is `main`, stop: propose a branch name and create it before committing (see Notes).

**Visual evidence for UI changes.** If the change is visible on screen, capture before/after screenshots and attach them with `gh pr create --attach 'path.png#Alt text'` (or `gh pr edit --attach` on an existing PR; gh 2.99+ uploads and rewrites the body). For a web change the headless helper `.agents/skills/investigate-forum/screenshot.py` captures a logged-in worktree stack without a browser; the claude-in-chrome tools work too when Sam has asked for browser use. Backend-only PRs show the failing-then-passing test output instead.

Open every screenshot with the Read tool before attaching it and confirm it shows what its alt text claims: the right screen, the right theme, the fix actually visible. After the PR is created or edited, read the body back (`gh pr view --json body -q .body`) and confirm every image is an uploaded URL, not a local path. If a screenshot could not be captured, say so in the body; never describe evidence that is not there.

### 1. Pre-flight: run what CI runs

Django Tests runs Node web tests in `node-tests` and splits the full Django `apps` suite across `test (core)` (non-team apps and top-level `apps/test*.py`) and `test (team)` (`apps.team`) (see `tests.yml`); locally run the modules the diff touches, from the worktree's own web container:

```bash
docker exec -t newsblur_web_<worktree> python manage.py test apps.<app>.<module>.<TestClass> --noinput --keepdb -v 1
docker exec -t newsblur_web_<worktree> sh -c "black --check --line-length 110 <changed .py files>; isort --check-only --profile black <changed .py files>; flake8 --max-line-length 110 --select=E9,F63,F7,F82,F821 <changed .py files>"
```

If the worktree stack is stopped, `make worktree` from the worktree brings it back. iOS and Android changes follow the build commands in CLAUDE.md and `clients/ios/CLAUDE.md`; at minimum the compile-only check must pass. Fix failures before committing.

**Lean-diff pass.** Read [references/engineering-principles.md](references/engineering-principles.md), then read the whole diff once and take out what does not need to ship: scratch scripts, unused settings, narration comments, redundant test setup. Stay inside the scope Sam asked for.

**New or changed tests.** When the diff adds or changes a test case, run the `deslopify-tests` skill in review mode before committing and apply its verdicts. The test written first to reproduce a reported bug (CLAUDE.md, Bug Fixing Workflow) already has its proof, since it failed before the fix; it still goes through review so a second test that only restates the fix is caught.

### 2. Stage and commit

Group modified files by logical change into separate commits. Stage specific files per commit, not `git add -A`, so stray files never ride along. Subject: one imperative sentence that says what changes for a user or reader, with the forum topic in parentheses when there is one, for example `Never ration a forbidden feed shared by active readers by their proxy budget (forum #13832)`. Body: why, wrapped at 72 characters, then the attribution trailers. Make all commits first, then push once.

### 3. Push

```bash
git push -u origin "$(git branch --show-current)"    # first push
git push                                             # after that
```

If the branch is behind `main`, rebase (`git pull --rebase origin main`), never merge. Never force-push a PR branch unless Sam explicitly asks.

A contributor's fork PR pushes differently: see "Contributor PRs from forks" below.

### 4. Create or update the PR

```bash
gh pr view --json number,title,url,isDraft 2>/dev/null
```

**No PR yet:** create it as a draft with the caller's body (or the generic default below), title equal to the main commit subject, at most 70 characters, no trailing period, and any requested labels:

```bash
gh pr create --draft --label forum --title "<title>" --attach "screenshots/before.png#Before" --attach "screenshots/after.png#After" --body "$(cat <<'EOF'
<body>
EOF
)"
```

Draft keeps early CI churn out of the review queue; section 5.5 promotes it in this same run.

**PR exists:** the push already updated it. Edit the body only if the scope changed (`gh pr edit <n> --body ...`).

Write the body for a reviewer walking in cold: what changed and why, what to check, exact test commands with before and after output, deploy notes (migrations; Celery restart; and the targets below).

Pick the deploy targets from the files in the diff, not from habit:

| The diff touches | Deploy note |
|---|---|
| Python or templates served by web | `make deploy` |
| Anything under `media/js` or `media/css` | `make deploy_static` in place of `make deploy`. It is a full web deploy that also builds and uploads the assets; `make deploy` never ships JS or CSS |
| Code a Celery task runs (tasks, models and helpers they call, the feed fetcher) | `make celery`, in addition to the web target |
| Only `clients/ios` or `clients/android` | None; it ships in the next store build |

Read `git log --no-merges origin/main..HEAD` first: when a later commit reversed an earlier one, the body describes the final state. Then sort every fact into one of three piles before writing:

1. **Before facts** could have been written before anyone knew the fix: the forum report, the broken behavior, who it affected, the constraint. They go in Context.
2. **Approach facts** say why this change fits the code that is already there: the helper it reuses, the path it stays on, the convention it follows. They go in Summary, after what changed.
3. **Cut facts** are about how the patch was reached: rejected options, the order things were tried, speculative future benefits. They stay out.

Show test evidence as `Before: <command> -> <failure>` and `After: <same command> -> <result>`. Never invent a baseline; when only the after exists, say what was run and what passed.

### 5. Watch CI

```bash
gh pr checks --watch
```

Size waits from the workflows' own history, not a guessed timer:

```bash
gh run list --workflow=tests.yml --status completed --limit 5 --json startedAt,updatedAt,conclusion
```

Run the watch in the background or check back near the expected finish; check state ends the wait, never elapsed time. Never end the turn while a check is queued or running.

If a check fails:

1. Read the log: `gh run view <run-id> --log-failed | grep -E "FAIL:|ERROR:|Traceback|AssertionError|FAILED \("`.
2. Classify: a regression from this PR (fix it); a failure that is also red on `main` at the merge base (`gh run list --branch main --limit 10 --json name,conclusion,headSha`), which is fixed when small and self-contained, such as a test that depends on DNS or a missing mock, and otherwise reported; or a transient failure (network, runner), which gets `gh run rerun <run-id> --failed`.
3. Fix locally, repeat the pre-flight, commit as a new focused commit, push. Never amend or force-push to fix CI on an open PR.
4. Watch again.

Known NewsBlur failure mode: `test_*_records_no_error` style tests in `Test_ScrapingBeeProxy` fail on the GitHub runner when a test feed's hostname cannot be resolved, because `FetchFeed.fetch` records a 401 before the path under test. The fix is `@patch("utils.feed_fetcher.validate_public_url")` on the test.

Local gate before every push that touches `apps/rss_feeds/models.py`, `apps/reader/models.py`, or `utils/feed_fetcher.py`: the full `apps` suite, not just the touched module, since those files reach every app. Run it in the foreground (a run started with `run_in_background` is killed under host memory pressure; a foreground run that outlives its window is moved to the background and survives). Never run two test invocations against the same worktree at once: they collide on the worktree's test databases. Runs in different worktrees have separate Postgres and Mongo test databases but still share Redis and Elasticsearch, where some tests write fixed keys. Stop the worktree stack (`make worktree-stop`) while waiting on CI and start it again for the next round.

The Django CI job aborts the test step at 7 minutes (`timeout --signal=ABRT 420`). The suite takes 3 to 4 minutes on a normal runner and the faulthandler dump shows where it was; if the abort hit the suite still progressing normally, the runner was slow: rerun once before looking for a cause.

The Claude review check (`claude-review`) currently fails on every PR before any model output (`is_error:true`, one turn, zero cost: its API call is rejected). The action also skips itself on any PR that changes its own workflow file, so a workflow fix only shows on the next PR after it merges. Report it, do not chase it, and do not treat it as a blocker when Sam says the rest is green.

### 5.5 Promote the draft, same run

As soon as every required check on the current head is green:

```bash
gh pr ready <number>
```

Promotion is on this run's critical path. The review bots skip drafts, so marking ready is what starts their first run; the fix pushes that follow trigger them again through `synchronize`. Two exceptions: Sam asked for a draft this run, or CI cannot reach green because of a blocker outside this PR (report it, do not promote a red PR).

### 6. Wait for the Claude and Codex reviews and clear their threads

After **every** push that changes the head SHA, inspect the checks on that head:

```bash
gh pr checks --json name,workflow,bucket,state,link
```

`Claude PR Review` (`claude-pr-review.yml`) is the GitHub Actions review workflow; identify it by workflow, not by a name that happens to contain "review". While it has `bucket: pending`, wait for it the way section 5 waits (recent durations come from `gh run list --workflow=claude-pr-review.yml`). Codex runs via the ChatGPT Codex GitHub App (`chatgpt-codex-connector[bot]`, on the ChatGPT subscription rather than a GitHub Actions workflow check run): comment `@codex review` if you want an on-demand re-review after pushing, and check for any `chatgpt-codex-connector[bot]` review threads. When no review check is pending for the current head, query the threads once more and handle what the bots posted.

Review threads, not flat PR comments, are the source of truth. Read every page: a single `first: 100` query hides each thread past the hundredth, which happened on #2133 at exactly 100, and a single `last: 100` hides old unresolved ones. `--paginate` follows `endCursor` and prints one JSON document per page.

```bash
PR=$(gh pr view --json number -q .number)
gh api graphql --paginate -F owner=samuelclay -F repo=NewsBlur -F number="$PR" -f query='
query($owner: String!, $repo: String!, $number: Int!, $endCursor: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100, after: $endCursor) {
        totalCount
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          isResolved
          comments(first: 20) { nodes { databaseId author { login } body path line url } }
        }
      }
    }
  }
}'
```

Unresolved threads whose author is a bot (`github-actions[bot]`, `claude[bot]`, `chatgpt-codex-connector[bot]`) or whose body names Claude or Codex are the ones to clear. If Sam asked to resolve all comments, include human threads too.

For each actionable thread:

1. Read the comment and the surrounding code.
2. Fix it locally with the smallest reasonable change, or decide it is wrong or stale.
3. Re-run the pre-flight plus any test tied to the comment.
4. Commit the fix as a new focused commit. Batch the fixes for all open threads into as few commits as make sense, then push once.
5. Reply with what changed and which test covers it (the reviewer's next round reads it), then resolve the thread. The reply goes into the thread through the REST endpoint with the first comment's `databaseId`; `gh api` takes no `-R` flag:

```bash
gh api repos/samuelclay/NewsBlur/pulls/$PR/comments -F in_reply_to="$COMMENT_DATABASE_ID" -f body="Fixed in <sha>. ..."
gh api graphql -f id="$THREAD_ID" -f query='
mutation($id: ID!) { resolveReviewThread(input: { threadId: $id }) { thread { id isResolved } } }'
```

Resolve without a code change only when the comment is wrong, stale, or already addressed by the current diff, and say why in a short reply. A comment that needs a product decision goes to Sam through AskUserQuestion; do not guess.

After any follow-up push, repeat the review-task check for the new head, wait only while a review task is pending, then `gh pr checks --watch` again.

**Round cap.** Up to ten review rounds per PR. Fix, push and go again through all ten without asking: the review bots run on a less expensive model now, and later rounds still find real things (#2146 found a secret token in a log line at round 7). If the eleventh round opens new threads, stop and ask Sam with AskUserQuestion, with the size of the PR next to the size of its first commit, whether to continue, split the PR, or merge with the new findings as follow-up issues. Ask before ten only when a round's findings need a product decision, such as all second-order races in code this PR itself introduced (a bug fix that has grown locks, leases, queues, or a new store is a subsystem, which is a product decision, not a review thread). Codex at medium thinking (its setting since #2136) keeps finding a real but ever finer edge on a growing surface; #2133 ran seventeen rounds and 102 threads before Sam called it, and the loop was not converging. When Sam closes the loop, say so in the PR body's review section so the next reader knows further findings are follow-ups.

**Final verification, mandatory, immediately before ending the turn:** re-run the thread query and `gh pr checks` against the current head and confirm the Goal holds. If not, keep working or report the blocker explicitly.

## Contributor PRs from forks

Sections 3, 5 and 6 assume a branch in `samuelclay/NewsBlur`. A PR from someone's fork differs in five places. The `contributor-prs` skill covers the work around them (reproducing, interviewing Sam, the comment to the contributor).

- **Checkout and update.** `gh pr checkout <N> -b pr-<N>` in a worktree. Bring the branch up to date with `git merge origin/main`, never a rebase: the push has to stay a fast-forward of their branch. Their commits stay and yours go on top.
- **Push with an explicit refspec**, then confirm it landed:
  ```bash
  git push git@github.com:<owner>/NewsBlur.git HEAD:refs/heads/<their branch>
  git ls-remote git@github.com:<owner>/NewsBlur.git <their branch>
  ```
  Sam's machines set `push.default=matching`, so a bare `git push` from that checkout also tries to push local `main` to the fork, and GitHub rejects the whole push.
- **Body.** A maintainer can edit a fork PR's description, and `gh pr edit <N> --body-file <file> --attach <png>` uploads images there too. Keep the contributor's text and append below it.
- **CI needs approval.** Each new head's workflow runs can sit at `action_required` and `gh pr checks` then lists nothing. Read the pushed head first and confirm the PR changes nothing under `.github/` (`gh pr view <N> --json files`). Every workflow here triggers on `pull_request`, so fork code runs without secrets. Then approve each run:
  ```bash
  gh run list --commit <full 40-character sha> --json databaseId,name,conclusion
  gh api -X POST repos/samuelclay/NewsBlur/actions/runs/<id>/approve
  ```
  A shortened SHA makes `gh run list --commit` return nothing. A subagent reports the run IDs and waits; the lead approves.
- **No bot review.** `Claude PR Review` fails during setup on a fork PR because it gets no secrets ("Could not fetch an OIDC token", "Error reading server info"), and the Codex GitHub App may not auto-review outside forks. If neither bot posts threads, zero unresolved threads proves nothing: read the whole diff yourself and say in the report that no bot reviewed it.

## When Sam says merge

Only when Sam says so in that session; the skill never merges on its own. The repo uses merge commits, not squashes.

1. Order: workflow and bot PRs first, then the rest oldest first. Check whether Sam already merged one (`gh pr view N --json state,mergedBy`); a commit pushed to a branch after its PR merged is not on `main` and needs its own PR.
2. `gh pr merge N --merge --match-head-commit <full sha of the head you reviewed>`, so a commit pushed after the review can't ride in. GitHub reports `mergeable: UNKNOWN` for a few seconds after every merge into `main`; query again before merging the next PR. When GitHub answers that the merge commit cannot be created, bring the branch up to date in its worktree with `git merge origin/main` (a merge, not a rebase: the branch has been reviewed as it is), resolve, run the touched app's suite (the full `apps` suite when models or the fetcher changed), push, then merge.
3. Two PRs that both inserted test classes at the same spot conflict in the test file only, with git interleaving the classes: keep our side of every hunk, re-insert `main`'s new top-level classes whole, and check the merged file's class set is the union of both parents and that a class edited on both sides ends up as `main`'s superset.
4. After the last merge: stop the worktree stacks, and tell Sam what is merged but not deployed, which targets deploy it (the table in section 4, taken across every merged PR), and which post-deploy steps (migrations, data scripts) the forum replies assume.
5. If Sam asks for the deploy as well: wait for Django Tests on the last merge commit on `main`. `make deploy_static` builds JS and CSS from the local `main` checkout, so bring it to that commit first with `git fetch origin main && git merge --ff-only origin/main` (`git pull` is set to rebase and refuses while any file is uncommitted) and confirm `git status --short media/` prints nothing. Run each target as `make <target> > <log> 2>&1 < /dev/null`, then read the PLAY RECAP for `unreachable=` or `failed=` above zero.

## Generic default body (when the caller supplies none)

```markdown
## Summary

<1 to 3 bullets: what changed and what behavior reviewers should expect>

## Context

<What was true before this PR, who it affected, and any forum topic, issue, or constraint a reviewer needs before reading the diff>

## Test plan

- [ ] <exact command and result>
- [ ] <before/after evidence>

## Deploy notes

<make deploy, or make deploy_static when JS or CSS changed; make celery for task code; migrations; Celery restart>

🤖 Generated with [Claude Code](https://claude.com/claude-code)

<session url>
```

## Notes for the agent

- **Never push to `main`.** If on `main`, create a branch (`<short-description>` or `forum-<id>-<slug>` for forum work) before committing.
- **Never use `--no-verify`** and never force-push a PR branch unless Sam explicitly asks.
- **One PR, one logical change.** Two unrelated changes in the tree means asking Sam whether to split them.
- **Report outcomes faithfully.** If a check failed and could not be fixed, say which one and link it. If the review wait was skipped because no review check exists on this repo yet, say so.
