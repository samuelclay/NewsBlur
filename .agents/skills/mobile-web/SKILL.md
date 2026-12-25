---
name: mobile-web
description: End-to-end tests and screenshots of the NewsBlur web reader's phone layout (body.NB-mobile at 768px and narrower, or a phone held sideways). Use when changing anything the phone layout touches (views/mobile_*.js, css/reader/mobile.css, common/mobile_utils.js, reader.js layout code, story title/detail views, modals or popovers), when asked to test or screenshot the site on a phone, or to attach phone screenshots to a PR. Runs Playwright with iPhone emulation and real touch events against a running dev stack, and restores the dev account's settings afterwards.
---

# Mobile web

The web reader turns into a phone app at 768px and narrower, and on short touch screens such as a phone held sideways. The desktop panes become stacked full-screen screens that slide over one another: feed list, dashboard, story list, and a swipeable story screen for grid layouts. `views/mobile_layout_view.js` runs it, with the gesture and history helpers in `common/mobile_utils.js` and every style in `css/reader/mobile.css`.

This skill drives that layout the way a thumb would, in the Playwright docker image on the stack's network. Swipes, edge swipes, long presses and pull to refresh are real CDP touch events, so `touch-action` and pointer events behave as on a phone.

## Running

From the repo root or a worktree, with its stack running (`make`, or `make worktree` in a worktree):

```bash
python3 .agents/skills/mobile-web/run.py smoke                 # the regression suite
python3 .agents/skills/mobile-web/run.py all                   # every scenario except next_unread
python3 .agents/skills/mobile-web/run.py tour --args dark --out /tmp/phone-dark
python3 .agents/skills/mobile-web/run.py smoke --workspace mobile-web --feed 476
```

The workspace defaults to the checkout you run it from. Each scenario prints `PASS` and `FAIL` lines and a count. Any failure or exception makes `run.py` exit non-zero, and a crash leaves a `<scenario>-crash.png` behind. Screenshots go to `--out` (default `/tmp/newsblur-mobile-web`) as `<scenario>-<name>.png`. Read them after a run; a passing check does not prove a screen looks right.

Node unit tests for the pure helpers are separate: `node --test node/tests/mobile_utils.test.js`.

## Scenarios

| Scenario | What it covers |
|---|---|
| `smoke` | Every reader flow with assertions: screens and history, the Dashboard screen, long-press sheets, list inline expansion, grid → story screen, swipe paging, toolbar previous/next, Text view, Train modal, edge-swipe back (cancel and complete), browser back/forward, back from a search, pull to refresh, modal close, then `regressions` |
| `regressions` | Bugs from code review, each confirmed failing before its fix. Add a check here for every phone layout bug you fix |
| `tour` | Screenshots of every screen in order. `--args dark` for the dark theme, applied in the page and never saved |
| `modals` | The 20 modals plus the activity sheet: each opens full width with nothing hanging off the screen |
| `team` | The team dialog on every tab the `--user` account sees, as full screen sheets with nothing hanging off the side, in screenshots top to bottom. `--args dark` for the dark theme |
| `player` | The Listen and podcast player floats as a one-row bar at the bottom of each screen, clear of the toolbar row under the nav bar, opens as a bottom sheet and closes from the shade. Uses whatever the account's player already holds and skips when it's empty |
| `page_scroll` | The feed list and story list scroll the page itself while at rest, which is what lets a phone browser shrink its toolbar: bars stay stuck to the top, more stories load, and a sheet or slide holds each list where it was |
| `sheets` | A story's Share form, Save tags and notes, and Related stories slide up as bottom sheets over the shade instead of opening inside the story, the share field takes the cursor without iOS zooming in, and the shade closes each. Saves and unsaves one story, shares nothing |
| `rtl` | Arabic: screens slide from the left, swipe directions reverse, the edge swipe starts at the right edge |
| `landscape` | 852×393 keeps the phone layout |
| `tablet` | iPad portrait gets the phone layout with a two-column grid |
| `resize` | Narrowing a desktop window switches to the phone layout with the open feed, widening switches back, and the feed's desktop layout is untouched |
| `desktop` | A desktop window never sees the phone layout, its chrome, or tagged history entries |
| `river_switch` | Desktop Split layout: leaving a folder for All Site Stories fades both panes out exactly as drawn (feed titles, river padding, scroll position, a stuck story header, a video frame as an empty box), then fades the river in. The story pane fades only when a river or folder is on either side of the switch, and nothing fades with animations off |
| `feed_list_entrance` | Desktop with the Unread filter: on a reload, from the server and from the localStorage copy, the feed list enters as one cascade. No row that the filter hides enters first, no second wave starts after it, and a reload keeps the Saved filter selected |
| `story_pane_views` | Desktop Split layout: when the reader picks the story pane's view itself (selecting a story whose site keeps another view than its folder, opening a folder with another saved view), the pane jumps straight to it; choosing a view with its taskbar button still slides. Turns off opening the newest story for the run |
| `stale_page` | Desktop: opening a feed or folder cancels the page of stories still loading for the last one. Holds the server's answer to every later page (with `page.route`), then reopens the same folder, another folder and the same feed: the old page's request is aborted, the new first page goes out without waiting behind it, and none of its stories reach the new list once the held answers are let go |
| `dashboard_realtime` | Desktop dashboard: a new story announced over the socket for a feed in two modules shows in both, and modules rebuilt after one changes river still take new stories. The announcement and the story are made up in the test (the page's `feed:story:new` listeners are called and the fetch by hash is answered with `page.route`), so nothing is saved. Needs two modules ordered newest first that share a feed, as All Site Stories and Infrequent Site Stories do |
| `safari` | iOS Safari's browser mode (`navigator.standalone === false`): the layout's edge swipe stands down for Safari's own, Back after Safari's swipe doesn't slide twice, and a tap on the back button still slides |
| `static_pages_phone` | Signed out, the homepage and every public page in the manual sidebar at 320 and 375 wide (the first and later iPhone SE): no page is wider than the screen, and no element or text reaches past its edge unless it sits in a box that scrolls sideways on its own, so clipping what sticks out doesn't pass. Names what sticks out and keeps a shot of each failing page |
| `feed_cache` | The feed list draws from its localStorage copy before `/reader/feeds` answers (held with `page.route`), a feed opens meanwhile, the server's answer merges in without a redraw, and signing out clears the copy. Ends signed out, so it runs last |
| `next_unread` | Next unread reads to the end of a feed, moves on to the next feed with unreads and stays on the story screen. It marks every story it passes as read, so `all` skips it. It only starts in a visible feed with 1 to 6 unread stories that has another unread feed below it, and fails up front when there is none |

Scenarios pick the active visible feed with the most unread stories, then the busiest one that shows read stories too. When the account hides read feeds and everything is read, the harness switches the feed list to All first. A feed showing fewer than four stories is switched to all stories so there is something to swipe through. Both changes save to the account and are put back after the run. Pass `--feed <id>` to choose the feed yourself. A scenario is `scenarios/<name>.py` with a `run(ctx)` function and an optional `VIEWPORT` override. `harness.py` documents the `ctx` helpers (`login`, `open_feed`, `set_layout`, `tap_story`, `state`, `check`, `shot`, and `ctx.touch.swipe/drag/long_press`).

## Settings the runs change

Toggling list and grid, choosing Feed or Text on the story screen, and switching themes all save to the dev account. Every worktree shares one database, so these are the same settings the main checkout shows. `run.py` snapshots the account's `view_settings` and `preferences` in the web container before the first scenario, restores every key that changed afterwards (even when a scenario fails), and prints what it put back. Don't run scenarios with the `run_in_background` flag and then edit settings in the browser at the same time; the restore would undo your edits.

Other data does change and is not restored: opening stories marks them read, and `next_unread` reads through a whole feed.

## Gotchas

- **Adding a stylesheet to `newsblur_web/assets.yml`** needs `docker restart newsblur_web_<worktree>` before the page links it. JavaScript under `media/js/newsblur/views/` is picked up by glob, with no restart.
- **A tap during momentum scrolling only stops the scroll**, as on a real phone. Wait about a second after a vertical swipe before tapping a button, or the tap is swallowed.
- **`page.evaluate` invokes a snippet whose value is a function.** Wrap snippets that assign functions in `(() => { ... })()`.
- **A feed can appear in several folders.** Locate rows with `>> visible=true` (`ctx.feed_row` does).
- **A list at rest is not its own scroller.** While the feed list or story list sits still, the page scrolls in its place (`body.NB-mobile-page-scroll`), so `window.scrollY` moves and the list's `scrollTop` reads and sets the page's. During a slide, an edge swipe, a sheet or a modal the list scrolls itself again.
- **Emulated Chromium is not Safari.** iOS Safari's own edge swipe-back, rubber banding and the soft keyboard still need a real iPhone. When the browser animates its own swipe-back, popstate carries `hasUAVisualTransition` and the layout switches screens without a second slide.
- **CDP touch events never set `:hover` or `:active`**, but real phones apply both the moment a thumb lands. To test what a touch looks like, force the states with `CSS.forcePseudoState` (`hover_changes` in `scenarios/regressions.py`).
- **A `backdrop-filter`, like `transform` or `filter`, makes an element the containing block** of its absolutely positioned descendants. The story list's search pill drops its glass while its field is open for that reason.

## Screenshots on a PR

Attach images with `gh` 2.99.0 or newer, referencing the same local paths in the body so they get rewritten to hosted URLs. Build the argument list as an array; zsh does not split a string of flags:

```bash
ARGS=(); for f in /tmp/newsblur-mobile-web/tour-light-*.png; do ARGS+=(--attach "$f"); done
gh pr comment <number> --body-file body.md "${ARGS[@]}"
```
