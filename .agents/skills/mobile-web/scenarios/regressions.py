"""
regressions.py: bugs found in code review of the phone layout (PR #2189), each confirmed failing
before its fix. smoke.py runs these too.
"""

import time

FEEDS_SCREEN_X = (
    "(() => { var m = getComputedStyle(document.querySelector('.left-pane')).transform; "
    "return m === 'none' ? 0 : parseFloat(m.split(',')[4]); })()"
)
STORY_LISTENERS = (
    "(() => { var s = NEWSBLUR.reader.active_story; "
    "return (s._events['change:selected'] || []).length + (s._events['change'] || []).length; })()"
)
# Everything visible about a row and its contents, to compare a row at rest with the same row
# under a forced :hover and :active.
ROW_LOOKS = """(el) => {
  var looks = {};
  [el].concat(Array.from(el.querySelectorAll('*'))).forEach(function (node, i) {
    var s = getComputedStyle(node);
    looks[i + ' ' + (typeof node.className === 'string' ? node.className : node.tagName)] = [
      s.display, s.visibility, s.opacity, s.backgroundColor, s.color, s.transform, s.boxShadow
    ].join(' | ');
  });
  return looks;
}"""
STORY_ROW = "#story_titles .NB-story-title-container:nth-child(5) .NB-story-title"


def check_manual_story_action(ctx):
    page = ctx.page
    story = page.locator(".NB-mobile-story-page-current .NB-feed-story").first
    actions = story.locator(".NB-feed-story-sideoptions")
    first_action = actions.locator(":scope > .NB-sideoption:visible").first
    read = ctx.evaluate("gettext('Mark as read')")
    unread = ctx.evaluate("gettext('Mark as unread')")
    preference = ctx.evaluate("NEWSBLUR.Preferences.read_story_delay")
    feed_id = story.evaluate("el => el.nb_story_detail_view.model.get('story_feed_id')")
    set_source = "(el, id) => { el.nb_story_detail_view.model.set('story_feed_id', id, {silent: true}); }"
    read_status = "el => !!el.nb_story_detail_view.model.get('read_status')"

    def set_mode(delay):
        page.evaluate(
            """delay => {
                NEWSBLUR.Preferences.read_story_delay = delay;
                NEWSBLUR.reader.add_body_classes();
            }""",
            delay,
        )

    # regressions.py exercises the same story twice in both modes, without marking it on the dev account.
    mark_url = "**/reader/mark_story_hash*"
    page.route(mark_url, lambda route: route.fulfill(json={"code": 1, "story_hashes": []}))
    try:
        for delay in [-2, -1]:
            set_mode(delay)
            # A saved story can remain in the reader after its source feed is gone.
            if delay == -1:
                story.evaluate(set_source, -1)
            initial = story.evaluate(read_status)
            for before in [initial, not initial]:
                label = unread if before else read
                if not ctx.check(
                    f"manual mode {delay} offers {label} first", first_action.inner_text().strip() == label
                ):
                    return
                with page.expect_response(mark_url):
                    first_action.tap()
                ctx.check(
                    f"{label} changes the story once in mode {delay}", story.evaluate(read_status) != before
                )
        ctx.check(
            "toggling a story without its source feed completes without errors",
            not ctx.errors,
            ctx.errors[:3],
        )
        for key in ["Enter", "Space"]:
            before = story.evaluate(read_status)
            with page.expect_response(mark_url):
                first_action.press(key)
            ctx.check(f"{key} activates the focused read button", story.evaluate(read_status) != before)
        set_mode(0)
        ctx.check(
            "the automatic reader hides the article read action",
            not actions.get_by_role("button", name=read, exact=True).count()
            and not actions.get_by_role("button", name=unread, exact=True).count(),
        )
    finally:
        story.evaluate(set_source, feed_id)
        set_mode(preference)
        page.unroute(mark_url)


def check_regressions(ctx, feed_id):
    """Expects to start on the feeds screen."""
    # The header back button once animated as an edge swipe, sliding the feeds screen in from the
    # trailing edge instead of from behind on the leading edge.
    ctx.open_feed(feed_id)
    ctx.page.locator(".NB-mobile-titles-bar .NB-mobile-bar-back").tap()
    ctx.wait(90)
    x = ctx.evaluate(FEEDS_SCREEN_X)
    rtl = ctx.evaluate("document.documentElement.dir === 'rtl'")
    ctx.check("header back slides the feed list in from the leading edge", x > 0 if rtl else x < 0, x)
    ctx.wait(900)

    # Text-mode story pages leaked their StoryDetailView, which kept its bindings on the story.
    ctx.open_feed(feed_id)
    ctx.set_layout("grid")
    ctx.tap_story(1)
    check_manual_story_action(ctx)
    before = ctx.evaluate(STORY_LISTENERS)
    for _ in range(3):
        ctx.page.locator(".NB-mobile-story-view-option[data-view='text']").tap()
        ctx.wait(900)
        ctx.page.locator(".NB-mobile-story-view-option[data-view='feed']").tap()
        ctx.wait(500)
    after = ctx.evaluate(STORY_LISTENERS)
    ctx.check("switching Feed and Text doesn't leak story listeners", after <= before, (before, after))
    check_story_header_sticky(ctx)
    check_short_story_swipe(ctx, rtl)

    # Closing the story screen mid page turn (Safari's own swipe-back is instant) used to finish
    # the turn anyway: it repopulated the pager and selected, so marked read, the next story.
    story_before = ctx.state()["story"]
    ctx.page.locator(".NB-mobile-story-next").tap()
    ctx.wait(60)
    ctx.evaluate("(() => { NEWSBLUR.app.mobile.story_pager.close(); })()")
    ctx.wait(1200)
    pager = ctx.evaluate(
        "({story: !!NEWSBLUR.app.mobile.story_pager.story, "
        "views: $('.NB-mobile-story-page .NB-feed-story-content').length})"
    )
    ctx.check(
        "closing mid page turn leaves the pager empty", not pager["story"] and pager["views"] == 0, pager
    )
    ctx.check("closing mid page turn doesn't select the next story", ctx.state()["story"] == story_before)
    # Leave the story screen through history, the way a pop really happens.
    ctx.page.go_back()
    ctx.wait(1000)

    # A screen change during an edge swipe (reader_opened, feed_reset) used to leave the drag's
    # classes behind, and NB-mobile-transitioning makes every screen ignore taps.
    release = ctx.touch.drag(5, 400, 160, 400, steps=8)
    ctx.wait(60)
    ctx.evaluate("(() => { NEWSBLUR.app.mobile.set_screen(NEWSBLUR.app.mobile.screen); })()")
    release()
    ctx.wait(900)
    stuck = ctx.evaluate(
        "({transitioning: document.body.classList.contains('NB-mobile-transitioning'), "
        "dragging: $('.NB-mobile-dragging').length, "
        "inline: $('.NB-mobile-screen').filter(function () { return this.style.transform; }).length})"
    )
    ctx.check(
        "a screen change mid edge-swipe clears the drag",
        not stuck["transitioning"] and not stuck["dragging"] and not stuck["inline"],
        stuck,
    )
    ctx.set_layout("list")
    check_layout_menu(ctx, feed_id)
    check_inline_scrolls_to_story(ctx)
    check_story_buttons(ctx)
    check_list_follows_pager(ctx)
    check_sheet_swipe(ctx)
    check_swipe_back_anywhere(ctx)
    ctx.open_feed(feed_id)
    ctx.set_layout("list")
    check_stale_story_button(ctx)
    check_next_unread_into_full_screen(ctx, feed_id)
    check_story_list_pills(ctx)
    check_story_iframe_sandbox(ctx, feed_id)
    check_story_toolbar_fits(ctx)
    check_share_badge_opens_story(ctx)
    check_cross_feed_back(ctx, feed_id)
    check_touch_hover(ctx, feed_id)
    check_mark_read_menu(ctx, feed_id)
    check_mark_read_confirm_sheet(ctx, feed_id)
    check_discovery_back(ctx)
    check_folder_pills(ctx)
    check_dashboard_edge_to_edge(ctx)


def check_story_header_sticky(ctx):
    """regressions.py: On a scrolled mobile story screen at rest (NB-mobile-page-scroll),
    overflow: hidden on .NB-mobile-story-pager used to trap sticky positioning so the feed title
    bar disappeared until a horizontal swipe began, then vanished again on release."""
    measure = (
        "(() => {"
        " var hdr = document.querySelector('.NB-mobile-story-page-current .NB-feed-story-header-feed');"
        " var tb = document.querySelector('.NB-mobile-story-toolbar');"
        " if (!hdr || !tb) return null;"
        " var hr = hdr.getBoundingClientRect(), tr = tb.getBoundingClientRect();"
        " return {"
        "  page_scroll: document.body.classList.contains('NB-mobile-page-scroll'),"
        "  scroll_y: Math.round(window.scrollY),"
        "  hdr_top: Math.round(hr.top),"
        "  tb_bottom: Math.round(tr.bottom),"
        "  overflow_x: document.documentElement.scrollWidth > window.innerWidth"
        " };"
        "})()"
    )
    prev_min_height = ctx.evaluate(
        "(() => { var el = document.querySelector('.NB-mobile-story-page-current .NB-feed-story');"
        " var prev = el ? el.style.minHeight : '';"
        " if (el) el.style.minHeight = '2200px';"
        " window.scrollTo(0, 600); return prev; })()"
    )
    ctx.wait(300)
    try:
        rest = ctx.evaluate(measure)
        ctx.check(
            "a scrolled mobile story at rest pins its feed title bar beneath the toolbar",
            rest
            and rest["page_scroll"]
            and rest["scroll_y"] >= 500
            and abs(rest["hdr_top"] - rest["tb_bottom"]) <= 2
            and not rest["overflow_x"],
            rest,
        )
        # Slow short horizontal drag that cancels back to the same scrolled story.
        width = ctx.viewport["width"]
        ctx.touch.swipe(int(width * 0.7), 420, int(width * 0.7) - 30, 420, steps=6, step_ms=40)
        ctx.wait(700)
        after_cancel = ctx.evaluate(measure)
        ctx.check(
            "after a cancelled swipe the feed title bar stays pinned beneath the toolbar",
            after_cancel
            and after_cancel["page_scroll"]
            and after_cancel["scroll_y"] >= 500
            and abs(after_cancel["hdr_top"] - after_cancel["tb_bottom"]) <= 2,
            after_cancel,
        )
    finally:
        ctx.evaluate(
            "(prev => { var el = document.querySelector('.NB-mobile-story-page-current .NB-feed-story');"
            " if (el) el.style.minHeight = prev; window.scrollTo(0, 0); })(%r)" % prev_min_height
        )
        ctx.wait(200)


def check_short_story_swipe(ctx, rtl):
    """A swipe below a short article should open the next story just like a swipe on its text."""
    current = ctx.page.locator(
        "body.NB-mobile-page-scroll .NB-mobile-story-page-current .NB-feed-story"
    ).first
    current.evaluate("el => { el.textContent = 'A short update.'; }")
    expected = ctx.evaluate("NEWSBLUR.app.mobile.story_pager.pages.next.story.get('story_hash')")
    width = ctx.viewport["width"]
    y = ctx.viewport["height"] - 100
    start_x, end_x = (60, width - 60) if rtl else (width - 60, 60)
    ctx.touch.swipe(start_x, y, end_x, y)
    ctx.wait(800)
    ctx.check("swiping below a short article opens the next story", ctx.state()["story"] == expected)


def hover_changes(ctx, selector):
    """What a forced :hover and :active changes on the first match. Touch browsers apply both
    the moment a thumb lands, before they know it's a scroll."""
    cdp = ctx.touch.cdp
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    node = cdp.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
    row = ctx.page.locator(selector).first
    rest = row.evaluate(ROW_LOOKS)
    cdp.send("CSS.forcePseudoState", {"nodeId": node, "forcedPseudoClasses": ["hover", "active"]})
    ctx.wait(50)
    touched = row.evaluate(ROW_LOOKS)
    cdp.send("CSS.forcePseudoState", {"nodeId": node, "forcedPseudoClasses": []})
    return {key: (rest.get(key), touched.get(key)) for key in rest if rest.get(key) != touched.get(key)}


def check_touch_hover(ctx, feed_id):
    """A thumb landing on a row to scroll the list lit it up with the desktop hover (its manage
    arrow, a darker background, a shrunken grid card), as if half selected. Rows now show a
    press only once a finger rests on them. Expects to be on the story list."""
    feed_row = f".NB-feedlist .feed[data-id='{feed_id}']"
    for theme in ("light", "dark"):
        ctx.evaluate(
            f"(() => {{ document.body.classList.toggle('NB-dark', {str(theme == 'dark').lower()}); }})()"
        )
        for layout in ("list", "grid"):
            ctx.set_layout(layout)
            changes = hover_changes(ctx, STORY_ROW)
            ctx.check(f"a touch doesn't light up a {layout} story ({theme})", not changes, changes)
        changes = hover_changes(ctx, feed_row)
        ctx.check(f"a touch doesn't light up a feed row ({theme})", not changes, changes)
        # Folder titles and the Saved Stories header showed their collapse arrow and pushed their
        # counts aside on hover.
        for name, selector in (
            ("folder title", ".NB-feedlist .folder > .folder_title"),
            ("collapsible header", ".NB-feeds-header:has(.NB-feedlist-collapse-icon)"),
        ):
            if not ctx.evaluate(f"!!document.querySelector({selector!r})"):
                continue
            changes = hover_changes(ctx, selector)
            ctx.check(f"a touch doesn't change a {name} ({theme})", not changes, changes)
    ctx.evaluate("(() => { document.body.classList.remove('NB-dark'); })()")
    ctx.set_layout("list")

    # A finger that rests on a row shows a press, and one that moves off to scroll clears it.
    row = ctx.page.locator(STORY_ROW).first
    ctx.press_point(row)
    story_before = ctx.state()["story"]
    box = row.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    pressed = "document.querySelector('" + STORY_ROW + "').classList.contains('NB-mobile-pressed')"
    ctx.touch._send("touchStart", x, y)
    ctx.wait(40)
    early = ctx.evaluate(pressed)
    ctx.wait(200)
    resting = ctx.evaluate(pressed)
    for step in range(1, 6):
        ctx.touch._send("touchMove", x, y - step * 12)
        ctx.wait(16)
    scrolled = ctx.evaluate(pressed)
    ctx.touch._send("touchEnd")
    ctx.wait(300)
    ctx.check(
        "a resting finger presses a row, and scrolling releases it",
        not early and resting and not scrolled,
        {"early": early, "resting": resting, "scrolled": scrolled},
    )
    ctx.check("scrolling off a pressed row doesn't open it", ctx.state()["story"] == story_before)


TOOLBAR_FIT = """(() => {
  var bar = document.querySelector('.NB-mobile-story-toolbar').getBoundingClientRect();
  var buttons = Array.from(document.querySelectorAll('.NB-mobile-story-toolbar .NB-mobile-toolbar-button'));
  var label = document.querySelector('.NB-mobile-story-next-unread span');
  return {
    clipped: buttons.filter(function (b) {
      var r = b.getBoundingClientRect();
      return r.left < bar.left - 0.5 || r.right > bar.right + 0.5 || r.width < 36;
    }).map(function (b) { return b.className; }),
    label_visible: label.getBoundingClientRect().width > 0
  };
})()"""


def check_story_toolbar_fits(ctx):
    """The story toolbar needed about 384px, so 320 and 360px phones clipped Next unread. Every
    button must fit, with a long translation too. Expects to be on the story list."""
    page = ctx.page
    ctx.set_layout("grid")
    ctx.tap_story(1)
    for width in (320, 360):
        page.set_viewport_size({"width": width, "height": 700})
        ctx.wait(400)
        fit = ctx.evaluate(TOOLBAR_FIT)
        ctx.check(
            f"every story toolbar button fits at {width}px", not fit["clipped"] and fit["label_visible"], fit
        )
    ctx.evaluate(
        "(() => { document.querySelector('.NB-mobile-story-next-unread span').textContent = "
        "'N\u00e4chste ungelesene Geschichte'; })()"
    )
    ctx.wait(100)
    fit = ctx.evaluate(TOOLBAR_FIT)
    ctx.check("a long Next unread translation still fits at 320px", not fit["clipped"], fit)
    page.set_viewport_size({"width": ctx.viewport["width"], "height": ctx.viewport["height"]})
    ctx.wait(400)
    ctx.page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
    ctx.wait(900)
    ctx.set_layout("list")


def cross_into_next_feed(ctx, feed_id, other):
    """Opens a story in feed_id, then does what Next unread does once that feed runs out: opens
    the next feed and selects its story. Returns the first story's hash."""
    ctx.set_layout("grid")
    ctx.tap_story(1)
    story_a = ctx.state()["story"]
    ctx.evaluate(
        f"(() => {{ NEWSBLUR.app.mobile.follow_next_unread(); NEWSBLUR.reader.open_feed({other}); }})()"
    )
    ctx.page.wait_for_function(
        f"NEWSBLUR.reader.active_feed == {other} && NEWSBLUR.assets.stories.length > 0", timeout=30000
    )
    ctx.evaluate("(() => { NEWSBLUR.assets.stories.at(0).set('selected', true); })()")
    ctx.wait(800)
    return story_a


def check_share_badge_opens_story(ctx):
    """A tap on a story's share count in a grid selected the story and marked it read but
    opened nothing, since its handler stops the tap before the card's. It opens the story screen
    at the comments now. The count shows only for stories friends commented on, as their
    avatars, so one is given the reader's own here. Expects the story list and leaves it in grid
    layout."""
    ctx.set_layout("grid")
    ctx.evaluate(
        "(() => { document.querySelector('#story_titles').scrollTop = 0; "
        "var profiles = NEWSBLUR.assets.user_profiles; "
        "var me = NEWSBLUR.assets.user_profile; "
        "if (!profiles.find(me.get('user_id'))) profiles.add(me.toJSON()); "
        "var story = NEWSBLUR.assets.stories.at(1); "
        "story.set({comment_count_friends: 1, commented_by_friends: [me.get('user_id')]}); "
        "story.story_title_view.render(); })()"
    )
    ctx.wait(300)
    badge = ctx.page.locator("#story_titles .NB-storytitles-shares >> visible=true").first
    badge.tap()
    ctx.wait(1200)
    state = ctx.state()
    ctx.check(
        "a tap on a grid story's share count opens the story",
        state["screen"] == "story" and state["story"] == ctx.evaluate("NEWSBLUR.assets.stories.at(1).get('story_hash')"),
        state,
    )
    ctx.page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
    ctx.wait(900)


def check_cross_feed_back(ctx, feed_id):
    """Next unread can carry the story screen into the next feed. Back from there to the first
    feed's story entry found its story missing from the next feed's stories, still loaded at
    that moment, and showed the list under a story entry. When the first feed then failed to
    load, the story screen sat on Loading... for good. Expects to be on the story list."""
    feeds = ctx.visible_feeds()
    others = [feed for feed in feeds if feed["id"] != feed_id and (feed["unread"] or feed["shows_read"])]
    if not others:
        ctx.check("cross-feed back has a second feed to test with", False, feeds)
        return
    other = max(others, key=lambda feed: (feed["shows_read"], feed["unread"]))["id"]
    story_a = cross_into_next_feed(ctx, feed_id, other)
    state = ctx.state()
    ctx.check(
        "Next unread's story in the next feed has its own entry",
        state["screen"] == "story" and state["entry"]["screen"] == "story" and state["story"] != story_a,
        state,
    )
    ctx.page.go_back()
    ctx.wait(1200)
    ctx.check("Back from it shows the next feed's list", ctx.state()["screen"] == "titles", ctx.state())
    ctx.page.go_back()
    ctx.page.wait_for_function(f"NEWSBLUR.reader.active_feed == {feed_id}", timeout=30000)
    ctx.wait(2500)
    state = ctx.state()
    ctx.check(
        "Back again reopens the first feed's story",
        state["screen"] == "story" and state["story"] == story_a and state["entry"]["story_hash"] == story_a,
        state,
    )
    if state["screen"] == "story":
        ctx.page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
        ctx.wait(900)
        ctx.check("and its back button returns to the first feed's list", ctx.state()["screen"] == "titles")

    # The same walk back, with the first feed's request failing.
    cross_into_next_feed(ctx, feed_id, other)
    ctx.page.go_back()
    ctx.wait(1200)
    route = f"**/reader/feed/{feed_id}**"
    ctx.page.route(route, lambda request: request.fulfill(status=500, body="error"))
    try:
        ctx.page.go_back()
        ctx.wait(3000)
        state = ctx.state()
    finally:
        ctx.page.unroute(route)
    ctx.check(
        "a failed load while reopening a story falls back to the list",
        state["screen"] == "titles" and state["entry"]["screen"] == "titles",
        state,
    )

    # Next unread crossing into a feed whose stories then failed to load sat on its loading
    # message for good, since no story was waiting on that list, only Next unread.
    ctx.evaluate("(() => { NEWSBLUR.reader.open_feed(%d); })()" % feed_id)
    ctx.page.wait_for_function("NEWSBLUR.assets.stories.length > 0", timeout=30000)
    ctx.wait(1200)
    ctx.set_layout("grid")
    ctx.tap_story(1)
    route = f"**/reader/feed/{other}**"
    ctx.page.route(route, lambda request: request.fulfill(status=500, body="error"))
    try:
        ctx.evaluate(
            f"(() => {{ NEWSBLUR.app.mobile.follow_next_unread(); NEWSBLUR.reader.open_feed({other}); }})()"
        )
        ctx.wait(3000)
        state = ctx.state()
    finally:
        ctx.page.unroute(route)
    ctx.check(
        "a failed load during Next unread into the next feed falls back to its list",
        state["screen"] == "titles" and state["entry"]["screen"] == "titles",
        state,
    )
    ctx.evaluate("(() => { NEWSBLUR.reader.open_feed(%d); })()" % feed_id)
    ctx.page.wait_for_function("NEWSBLUR.assets.stories.length > 0", timeout=30000)
    ctx.wait(1200)
    ctx.set_layout("list")


PILL_BAR = """(() => {
  var pane = document.querySelector('.right-pane').getBoundingClientRect();
  var row = document.querySelector('.right-pane .NB-story-titles-header > .feed, .right-pane .NB-story-titles-header > .NB-folder');
  var names = ['NB-feedbar-discover-container', 'NB-feedbar-options-container', 'NB-search-container',
               'NB-story-title-indicator', 'NB-taskbar-nav'];
  var pills = names.map(function (name) {
    var el = name === 'NB-taskbar-nav' ? document.querySelector('.right-pane > .content-north > .NB-taskbar-nav') :
      row.querySelector('.' + name);
    if (!el || !el.offsetWidth) return null;
    var r = el.getBoundingClientRect();
    return {name: name, left: r.left, right: r.right, top: Math.round(r.top), bottom: Math.round(r.bottom)};
  }).filter(Boolean);
  var options = row.querySelector('.NB-feedbar-options');
  row.classList.add('NB-mobile-options-measure');
  var natural = options.offsetWidth, room = options.parentNode.clientWidth;
  row.classList.remove('NB-mobile-options-measure');
  var player = document.querySelector('.NB-media-player.NB-mobile-player');
  var player_box = player && player.offsetWidth && getComputedStyle(player).display !== 'none' ? player.getBoundingClientRect() : null;
  return {
    pane: {left: pane.left, right: pane.right, bottom: pane.bottom},
    nav_bottom: Math.round(document.querySelector('.NB-mobile-titles-bar').getBoundingClientRect().bottom),
    pills: pills,
    options_fits: natural <= room + 1,
    options_mode: row.classList.contains('NB-mobile-options-icon') ? 'icon' :
      row.classList.contains('NB-mobile-options-compact') ? 'compact' : 'full',
    player_top: player_box && Math.round(player_box.top)
  };
})()"""


def check_story_list_pills(ctx):
    """The story list's controls were a single scrolling row under the nav bar that hid mark read
    off screen, then floated over the bottom of the list, covering story titles. They are now a
    second bar under the nav bar that stays in view. Expects the story list."""
    page = ctx.page
    for width in (393, 360, 320):
        page.set_viewport_size({"width": width, "height": 760})
        ctx.wait(500)
        bar = ctx.evaluate(PILL_BAR)
        pills, pane = bar["pills"], bar["pane"]
        ordered = all(a["right"] <= b["left"] for a, b in zip(pills, pills[1:]))
        one_row = len({pill["top"] for pill in pills}) == 1
        inside = pills[0]["left"] >= pane["left"] and pills[-1]["right"] <= pane["right"]
        at_top = 0 <= pills[0]["top"] - bar["nav_bottom"] <= 12
        ctx.check(
            f"the story list's pills sit in one row under the nav bar at {width}px",
            ordered and one_row and inside and at_top and pills[-1]["name"] == "NB-taskbar-nav",
            bar,
        )
        ctx.check(f"the story options pill never clips its label at {width}px", bar["options_fits"], bar)
        if bar["player_top"]:
            ctx.check(
                f"the Listen player stays clear of the pills at {width}px",
                bar["player_top"] >= pills[0]["bottom"],
                bar,
            )
    page.set_viewport_size({"width": ctx.viewport["width"], "height": ctx.viewport["height"]})
    ctx.wait(500)

    # mobile.css: the pills are a bar of their own, so no story title is ever beneath them.
    clearance = ctx.evaluate(
        "(() => { var list = document.querySelector('#story_titles'); "
        "var bar = Math.round(document.querySelector('.right-pane > .content-north').getBoundingClientRect().bottom); "
        "var first = list.querySelector('.NB-story-title').getBoundingClientRect(); "
        "var hit = document.elementFromPoint(first.left + first.width / 2, first.top + 4); "
        "return {first_top: Math.round(first.top), bar_bottom: bar, list_top: Math.round(list.getBoundingClientRect().top), "
        "first_uncovered: !!hit && !!hit.closest('#story_titles')}; })()"
    )
    ctx.check(
        "the story list starts below the pills, which cover no story",
        clearance["list_top"] >= clearance["bar_bottom"]
        and clearance["first_top"] >= clearance["bar_bottom"]
        and clearance["first_uncovered"],
        clearance,
    )

    page.locator(".right-pane .NB-search-container").tap()
    ctx.wait(500)
    field = ctx.evaluate(
        "(() => { var input = document.querySelector('.right-pane .NB-story-title-search-input'); "
        "var r = input.getBoundingClientRect(); var bar = document.querySelector('.right-pane .NB-search-container').getBoundingClientRect(); "
        "var hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); "
        "var list = document.querySelector('#story_titles').getBoundingClientRect(); "
        "return {focused: document.activeElement === input, width: Math.round(r.width), below: r.top >= bar.bottom, "
        "off_list: r.bottom <= list.top, uncovered: hit === input, pane: document.querySelector('.right-pane').clientWidth}; })()"
    )
    ctx.check(
        "tapping search opens an uncovered field across the bar below the pills, above the list",
        field["focused"] and field["below"] and field["off_list"] and field["uncovered"]
        and field["width"] >= field["pane"] - 40,
        field,
    )
    ctx.evaluate("(() => { document.activeElement.blur(); })()")
    ctx.wait(400)
    ctx.check(
        "an empty search closes again",
        not ctx.evaluate(
            "document.querySelector('.right-pane .NB-story-titles-header').classList.contains('NB-searching')"
        ),
    )

    nav = ctx.evaluate(
        "(() => ({buttons: $('.right-pane .NB-taskbar-nav .NB-taskbar-button:visible').map(function () { "
        "return this.className.match(/NB-task-story-[a-z-]+/)[0]; }).get(), "
        "mark_read_in_bar: $('.right-pane .NB-story-titles-header .NB-feedbar-mark-feed-read-container:visible').length, "
        "mark_read_in_nav: $('.NB-mobile-titles-bar .NB-mobile-mark-read:visible').length}))()"
    )
    ctx.check(
        "the bar ends with Previous and Next unread, and mark read moves to the nav bar",
        nav["buttons"] == ["NB-task-story-previous", "NB-task-story-next-unread"]
        and not nav["mark_read_in_bar"]
        and nav["mark_read_in_nav"] == 1,
        nav,
    )

    # A typed search closes from its x and from its pill. On an iPhone the keyboard moved the bar
    # out from under the x before its click arrived, so the x now closes on touchend.
    searching = (
        "document.querySelector('.right-pane .NB-story-titles-header').classList.contains('NB-searching')"
    )
    for closer in (".right-pane .NB-search-close", ".right-pane .NB-search-container"):
        page.locator(".right-pane .NB-search-container").tap()
        ctx.wait(400)
        page.keyboard.type("apple")
        ctx.wait(2500)
        opened = ctx.evaluate(searching)
        if closer.endswith("container"):
            box = page.locator(closer).bounding_box()
            ctx.touch._send("touchStart", box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            ctx.touch._send("touchEnd")
        else:
            page.locator(closer).tap()
        ctx.wait(2000)
        closed = ctx.evaluate(
            "(() => ({searching: " + searching + ", query: NEWSBLUR.reader.flags.search || '', "
            "value: $('.right-pane .NB-story-title-search-input').val()}))()"
        )
        ctx.check(
            f"tapping {'the x' if 'close' in closer else 'the search pill'} closes a search",
            opened and not closed["searching"] and not closed["query"] and not closed["value"],
            (opened, closed),
        )


def check_folder_pills(ctx):
    """A named folder wraps its controls in .folder_title (folder_view.js), so they stacked over
    each other, and opening the mark read day choices or confirmation hid the whole wrapper. And
    curated rivers like Global Shared Stories showed a mark read button that throws. Expects the
    feed list."""
    page = ctx.page
    title = page.locator(".NB-feedlist .folder > .folder_title >> visible=true").first
    ctx.press_point(title)
    title.locator(".folder_title_text").tap()
    page.wait_for_function(
        "NEWSBLUR.reader.flags.river_view && NEWSBLUR.assets.stories.length > 0", timeout=30000
    )
    ctx.wait(1200)
    bar = ctx.evaluate(PILL_BAR)
    pills = bar["pills"]
    ordered = all(a["right"] <= b["left"] for a, b in zip(pills, pills[1:]))
    ctx.check(
        "a folder's pills sit in one row under the nav bar",
        len(pills) >= 3 and ordered and len({pill["top"] for pill in pills}) == 1,
        bar,
    )
    # The folder wrapper's child rule once outranked the options pill's own flex, so the pill
    # couldn't shrink and pushed the others off a narrow screen.
    for width in (360, 320):
        page.set_viewport_size({"width": width, "height": 760})
        ctx.wait(500)
        bar = ctx.evaluate(PILL_BAR)
        pills, pane = bar["pills"], bar["pane"]
        inside = pills[0]["left"] >= pane["left"] and pills[-1]["right"] <= pane["right"]
        ctx.check(
            f"a folder's pills fit at {width}px without clipping the options label",
            inside and bar["options_fits"],
            bar,
        )
    page.set_viewport_size({"width": ctx.viewport["width"], "height": ctx.viewport["height"]})
    ctx.wait(500)
    # A folder marks read from the nav bar's menu. reader.js mark_folder_as_read is stubbed so the
    # dev account keeps its unread stories, and the folder's confirmation is on to show the menu
    # skips it.
    ctx.evaluate(
        "(() => { NEWSBLUR.Preferences.mark_read_river_confirm = 'folders_only'; window.__nb_marked = []; "
        "NEWSBLUR.reader.mark_folder_as_read = function (folder, days) { window.__nb_marked.push(days || 0); }; })()"
    )
    page.locator(".NB-mobile-titles-bar .NB-mobile-mark-read").tap()
    ctx.wait(500)
    page.locator(".NB-mobile-mark-read-option[data-days='7']").tap()
    ctx.wait(600)
    marked = ctx.evaluate(
        "(() => ({marked: window.__nb_marked, confirm: $('.NB-feedbar-mark-feed-read-confirm').length}))()"
    )
    ctx.check(
        "a folder's mark read menu marks it read, already confirmed",
        marked["marked"] == [7] and not marked["confirm"],
        marked,
    )

    ctx.evaluate("(() => { NEWSBLUR.reader.open_river_blurblogs_stories({global: true}); })()")
    page.wait_for_function(
        "NEWSBLUR.reader.active_feed == 'river:global' && $('.right-pane .NB-story-titles-header .NB-folder-fake').length",
        timeout=30000,
    )
    ctx.wait(500)
    shown = ctx.evaluate("$('.NB-mobile-titles-bar .NB-mobile-mark-read:visible').length")
    ctx.check("Global Shared Stories has no mark read button, as on desktop", shown == 0, shown)
    page.locator(".NB-mobile-titles-bar .NB-mobile-bar-back").tap()
    ctx.wait(1200)


DASHBOARD = """(() => {
  var width = document.querySelector('#NB-splash').clientWidth;
  var rivers = Array.from(document.querySelectorAll('#NB-splash .NB-module-river')).filter(function (m) { return m.offsetWidth; });
  var lines = function (el) {
    var s = getComputedStyle(el);
    var content = el.clientHeight - parseFloat(s.paddingTop) - parseFloat(s.paddingBottom);
    return Math.round(content / parseFloat(s.lineHeight));
  };
  return {
    width: width,
    rivers: rivers.map(function (m) { var r = m.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right)]; }),
    title_lines: rivers.map(function (m) { var t = m.querySelector('.NB-module-river-title-text'); return t ? lines(t) : 0; }),
    options_lines: rivers.map(function (m) { var o = m.querySelector('.NB-feedbar-options'); return o ? lines(o) : 0; }),
    column_controls: $('#NB-splash .NB-dashboard-column-control:visible').length,
    squeezed_tiles: $('#NB-splash .NB-module-stats-count:visible').filter(function () { return this.offsetWidth < 60; }).length
  };
})()"""


def check_dashboard_edge_to_edge(ctx):
    """The dashboard's rivers were inset desktop cards 36px from each side, with headers that
    wrapped their title and story options onto two lines. Expects the feed list."""
    page = ctx.page
    page.locator(".NB-feeds-header-river-dashboard").tap()
    ctx.wait(2500)
    dash = ctx.evaluate(DASHBOARD)
    edge = all(left == 0 and right == dash["width"] for left, right in dash["rivers"])
    ctx.check("the dashboard's rivers run edge to edge", dash["rivers"] and edge, dash)
    ctx.check(
        "river headers keep their title and story options on one line",
        all(n <= 1 for n in dash["title_lines"] + dash["options_lines"]) and not dash["column_controls"],
        dash,
    )
    ctx.check("no dashboard tile is squeezed out", not dash["squeezed_tiles"], dash)
    page.locator(".NB-mobile-dashboard-bar .NB-mobile-bar-back").tap()
    ctx.wait(900)


def check_layout_menu(ctx, feed_id):
    """The phone story list had a list/grid toggle, and whether a story opened inline or full
    screen depended on the feed's desktop layout. The nav bar's layout menu now picks inline,
    full screen or grid, saved as the feed's desktop layout. Expects to be on the story list."""
    page = ctx.page
    stored = f"(NEWSBLUR.Preferences.view_settings['{feed_id}'] || {{}}).l"
    page.locator(".NB-mobile-layout-toggle").tap()
    ctx.wait(500)
    menu = ctx.evaluate(
        "(() => ({options: $('.NB-mobile-layout-option:visible').map(function () { return $(this).data('layout'); }).get(), "
        "active: $('.NB-mobile-layout-option.NB-active').data('layout'), current: NEWSBLUR.app.mobile.layout()}))()"
    )
    ctx.check(
        "the layout menu offers inline, full screen and grid, and marks the current one",
        menu["options"] == ["list", "page", "grid"] and menu["active"] == menu["current"],
        menu,
    )
    page.locator(f".NB-mobile-layout-option[data-layout='{menu['current']}']").tap()
    ctx.wait(600)

    ctx.set_layout("page")
    ctx.check("full screen saves a split or full desktop layout", ctx.evaluate(stored) in ("split", "full"))
    ctx.tap_story(2)
    state = ctx.state()
    inline = ctx.evaluate("$('#story_titles .NB-story-detail .NB-feed-story-content').length")
    ctx.check(
        "a full-screen list opens a story on the story screen, not inline",
        state["screen"] == "story" and state["entry"]["screen"] == "story" and not inline,
        (state, inline),
    )
    page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
    ctx.wait(900)

    ctx.set_layout("list")
    ctx.check("inline saves the list desktop layout", ctx.evaluate(stored) == "list")
    ctx.tap_story(2)
    ctx.check(
        "an inline list expands a story in place",
        ctx.state()["screen"] == "titles"
        and ctx.evaluate(
            "$('#story_titles .NB-selected .NB-story-detail .NB-feed-story-content').length == 1"
        ),
    )

    ctx.set_layout("grid")
    ctx.check("grid saves a grid or magazine desktop layout", ctx.evaluate(stored) in ("grid", "magazine"))
    ctx.set_layout("list")


def check_inline_scrolls_to_story(ctx):
    """Tapping a story in a phone's inline list scrolled its title row to the top, with the story
    below it. The story now starts at the top of the list. Expects an inline story list."""
    ctx.evaluate("(() => { document.querySelector('#story_titles').scrollTop = 0; })()")
    ctx.wait(300)
    ctx.tap_story(4)
    ctx.wait(600)
    place = ctx.evaluate(
        # The list shows from under the bar of pills, whether it scrolls itself or the page does.
        "(() => { var top = document.querySelector('.right-pane > .content-north').getBoundingClientRect().bottom; "
        "var container = document.querySelector('#story_titles .NB-story-title.NB-selected').closest('.NB-story-title-container'); "
        "var detail = container.querySelector('.NB-story-detail').getBoundingClientRect(); "
        "var row = container.querySelector('.NB-story-title').getBoundingClientRect(); "
        "return {detail_top: Math.round(detail.top - top), row_bottom: Math.round(row.bottom - top)}; })()"
    )
    ctx.check(
        "an inline story scrolls to the top of the list, past its title row",
        abs(place["detail_top"]) <= 2 and place["row_bottom"] <= 2,
        place,
    )


def check_mark_read_menu(ctx, feed_id):
    """Mark read moved from the bar to the nav bar, where it opens a menu of mark everything and
    older than 1 to 14 days. reader.js mark_feed_as_read is stubbed so the dev account keeps its
    unread stories. Expects to be on the story list."""
    page = ctx.page
    ctx.evaluate(
        "(() => { NEWSBLUR.Preferences.mark_read_river_confirm = 'feeds_folders'; window.__nb_marked = []; "
        "NEWSBLUR.reader.mark_feed_as_read = function (feed_id, days) { window.__nb_marked.push([feed_id, days || 0]); }; })()"
    )
    page.locator(".NB-mobile-titles-bar .NB-mobile-mark-read").tap()
    ctx.wait(500)
    options = ctx.evaluate(
        "$('.NB-mobile-mark-read-option:visible').map(function () { return $(this).data('days'); }).get()"
    )
    ctx.check(
        "the mark read menu offers everything and 1, 3, 7 and 14 days", options == [0, 1, 3, 7, 14], options
    )
    page.locator(".NB-mobile-mark-read-option[data-days='0']").tap()
    ctx.wait(600)
    marked = ctx.evaluate(
        "(() => ({marked: window.__nb_marked, confirm: $('.NB-feedbar-mark-feed-read-confirm').length}))()"
    )
    ctx.check(
        "Mark all as read marks the feed read without asking again",
        marked["marked"] == [[feed_id, 0]] and not marked["confirm"],
        marked,
    )


def check_story_buttons(ctx):
    """The bar's Previous and Next unread belong to an inline list: a full-screen list and a grid
    open stories on the story screen, which has its own. In an inline list, Previous expands the
    story before the open one in place. Expects to be on the story list."""
    page = ctx.page
    shown = {}
    for layout in ("page", "grid", "list"):
        ctx.set_layout(layout)
        shown[layout] = ctx.evaluate("$('.right-pane .NB-taskbar-nav:visible').length")
    ctx.check(
        "Previous and Next unread show only in an inline list",
        shown == {"page": 0, "grid": 0, "list": 1},
        shown,
    )
    ctx.tap_story(3)
    third = ctx.state()["story"]
    page.locator(".right-pane .NB-taskbar-nav .NB-task-story-previous").tap()
    ctx.wait(1300)
    state = ctx.state()
    ctx.check(
        "Previous in an inline list expands the previous story in place",
        state["screen"] == "titles"
        and state["story"] != third
        and ctx.evaluate(
            "$('#story_titles .NB-selected .NB-story-detail .NB-feed-story-content').length == 1"
        ),
        state,
    )


def check_mark_read_confirm_sheet(ctx, feed_id):
    """Moving mark read to the nav bar hid the feed bar's mark read controls, which every other
    bulk mark read confirms in, so a long-pressed "Mark newer stories as read" marked read
    without asking. A phone now asks in a sheet. reader.js mark_feed_as_read is stubbed so the
    dev account keeps its unread stories. Expects to be on the story list."""
    page = ctx.page
    ctx.evaluate(
        "(() => { NEWSBLUR.Preferences.mark_read_river_confirm = 'feeds_folders'; window.__nb_marked = []; "
        "NEWSBLUR.reader.mark_feed_as_read = function (feed_id, days) { window.__nb_marked.push(feed_id); }; })()"
    )
    asked = []
    for answer in (".NB-mobile-confirm-no", ".NB-mobile-confirm-yes"):
        # Pressed the way the reader's other callers reach it, without the nav menu's confirmation.
        ctx.evaluate("(() => { $('.right-pane .NB-feedbar-mark-feed-read').first().trigger('click'); })()")
        ctx.wait(600)
        asked.append(
            ctx.evaluate(
                "(() => ({sheet: $('.NB-mobile-confirm-popover:visible').length, marked: window.__nb_marked.length}))()"
            )
        )
        page.locator(answer).tap()
        ctx.wait(600)
    marked = ctx.evaluate("window.__nb_marked")
    ctx.check(
        "marking read outside the nav menu asks first in a sheet, and Cancel marks nothing",
        all(a["sheet"] == 1 and a["marked"] == 0 for a in asked) and marked == [feed_id],
        (asked, marked),
    )


def check_next_unread_into_full_screen(ctx, feed_id):
    """Next unread from an inline list into a feed that opens stories full screen selected the
    story there, but never showed it. Opening the next feed is what the reader does when this
    feed runs out, done here directly so no stories are marked read. Expects an inline story list."""
    page = ctx.page
    others = [
        feed
        for feed in ctx.visible_feeds()
        if feed["id"] != feed_id and (feed["unread"] or feed["shows_read"])
    ]
    if not others:
        ctx.check("Next unread into a full-screen feed has a second feed to test with", False)
        return
    other = others[0]["id"]
    ctx.evaluate(
        "(() => { NEWSBLUR.assets.save_phone_layout(%d, 'page'); window.__nb_next = "
        "NEWSBLUR.reader.open_next_unread_story_across_feeds; NEWSBLUR.reader.open_next_unread_story_across_feeds = "
        "function () { NEWSBLUR.reader.open_feed(%d); }; })()" % (other, other)
    )
    page.locator(".right-pane .NB-taskbar-nav .NB-task-story-next-unread").tap()
    page.wait_for_function(
        f"NEWSBLUR.reader.active_feed == {other} && NEWSBLUR.assets.stories.length > 0", timeout=30000
    )
    ctx.evaluate("(() => { NEWSBLUR.assets.stories.at(0).set('selected', true); })()")
    ctx.wait(1300)
    state = ctx.state()
    ctx.evaluate("(() => { NEWSBLUR.reader.open_next_unread_story_across_feeds = window.__nb_next; })()")
    ctx.check(
        "Next unread from an inline list opens a full-screen feed's story on the story screen",
        state["screen"] == "story" and state["story"],
        state,
    )
    if state["screen"] == "story":
        page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
        ctx.wait(900)
    page.locator(".NB-mobile-titles-bar .NB-mobile-bar-back").tap()
    ctx.wait(1200)
    ctx.open_feed(feed_id)
    ctx.set_layout("list")


def check_stale_story_button(ctx):
    """A Previous that selected nothing left its request standing, so a story tapped soon after
    could open on the story screen. Expects the story list."""
    page = ctx.page
    ctx.set_layout("list")
    ctx.evaluate("(() => { document.querySelector('#story_titles').scrollTop = 0; })()")
    ctx.tap_story(0)
    page.locator(".right-pane .NB-taskbar-nav .NB-task-story-previous").tap()
    ctx.wait(600)
    ctx.tap_story(2)
    ctx.check(
        "a Previous that selected nothing doesn't open the next tapped story full screen",
        ctx.state()["screen"] == "titles",
        ctx.state(),
    )


def check_list_follows_pager(ctx):
    """Swiping through stories on the story screen left the list underneath on the story it was
    opened from, so a swipe back showed that one and then jumped. The list now keeps up, in a
    grid and in a full-screen list. Expects the story list."""
    page = ctx.page
    width = ctx.viewport["width"]
    for layout in ("grid", "page"):
        ctx.set_layout(layout)
        ctx.evaluate("(() => { document.querySelector('#story_titles').scrollTop = 0; })()")
        ctx.wait(300)
        ctx.tap_story(0)
        for _ in range(5):
            ctx.touch.swipe(width - 60, 600, 60, 610, steps=10)
            ctx.wait(800)
        place = ctx.evaluate(
            "(() => { var story = NEWSBLUR.reader.active_story; var list = document.querySelector('#story_titles'); "
            "var row = story.story_title_view.$el[0].getBoundingClientRect(); "
            "return {offset: Math.round(row.top - list.getBoundingClientRect().top), scroll: list.scrollTop, "
            "index: NEWSBLUR.assets.stories.indexOf(story)}; })()"
        )
        ctx.check(
            f"the list under the story screen is already on the story being read ({layout})",
            place["index"] >= 4 and abs(place["offset"]) <= 2 and place["scroll"] > 0,
            place,
        )
        page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
        ctx.wait(900)
    ctx.set_layout("list")


def drag_sheet(ctx, selector, distance):
    """Drags the sheet down by distance from just inside its top edge, then lifts."""
    box = ctx.page.locator(selector).first.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 14
    ctx.touch.swipe(x, y, x, y + distance, steps=12, step_ms=16)
    ctx.wait(700)


def check_sheet_swipe(ctx):
    """Sheets only closed from a tap above them. They now follow a downward drag that starts at
    the top of their content and go away when it's far or fast enough, like iOS sheets.
    Expects the story list."""
    page = ctx.page
    page.locator(".right-pane .NB-feedbar-options").first.tap()
    ctx.wait(700)
    drag_sheet(ctx, ".NB-popover.popover", 40)
    snapped = ctx.evaluate(
        "(() => { var p = document.querySelector('.NB-popover.popover'); "
        "return {open: NEWSBLUR.ReaderPopover.is_open(), transform: p && p.style.transform}; })()"
    )
    ctx.check(
        "a short drag snaps the options sheet back", snapped["open"] and not snapped["transform"], snapped
    )
    drag_sheet(ctx, ".NB-popover.popover", 420)
    ctx.check(
        "dragging the options sheet down closes it", not ctx.evaluate("NEWSBLUR.ReaderPopover.is_open()")
    )

    titles = page.locator("#story_titles .NB-story-title")
    ctx.long_press(titles.nth(2))
    ctx.wait(600)
    # The story menu lived inside .NB-layout, a fixed stacking context beneath the sheet's shade,
    # so it showed dimmed under the shade and every tap on it closed it instead.
    on_top = ctx.evaluate(
        "(() => { var item = $('.NB-menu-manage-container .NB-menu-item:visible').get(1).getBoundingClientRect(); "
        "var hit = document.elementFromPoint(item.left + item.width / 2, item.top + item.height / 2); "
        "return !!(hit && hit.closest('.NB-menu-manage-container')); })()"
    )
    ctx.check("the story menu sits above its shade, so its items take taps", on_top)
    drag_sheet(ctx, ".NB-menu-manage-container.NB-mobile-sheet", 420)
    closed = ctx.evaluate(
        "(() => ({visible: $('.NB-menu-manage-container:visible').length, "
        "open: document.body.classList.contains('NB-mobile-sheet-open')}))()"
    )
    ctx.check("dragging the story menu down closes it", not closed["visible"] and not closed["open"], closed)
    ctx.long_press(titles.nth(3))
    ctx.wait(600)
    reopened = ctx.evaluate(
        "(() => { var m = document.querySelector('.NB-menu-manage-container'); "
        "return {visible: $(m).is(':visible'), transform: m.style.transform, bottom: Math.round(m.getBoundingClientRect().bottom), "
        "height: innerHeight}; })()"
    )
    ctx.check(
        "the story menu opens fully again after a drag closed it",
        reopened["visible"]
        and not reopened["transform"]
        and abs(reopened["bottom"] - reopened["height"]) <= 2,
        reopened,
    )
    page.locator(".NB-mobile-sheet-shade").tap(position={"x": 200, "y": 100})
    ctx.wait(500)

    ctx.evaluate("NEWSBLUR.reader.open_preferences_modal()")
    ctx.wait(1800)
    # A modal scrolled down scrolls back up under a downward drag rather than closing.
    scroller = ctx.evaluate(
        "(() => { var c = document.querySelector('#simplemodal-container'); "
        "var all = [c].concat(Array.from(c.querySelectorAll('*'))); "
        "var s = all.find(function (n) { return n.scrollHeight > n.clientHeight + 40 && "
        "/(auto|scroll)/.test(getComputedStyle(n).overflowY); }); "
        "if (!s) return null; s.scrollTop = 300; return s.scrollTop; })()"
    )
    if scroller:
        box = page.locator("#simplemodal-container").bounding_box()
        ctx.touch.swipe(
            box["width"] / 2, box["y"] + 300, box["width"] / 2, box["y"] + 650, steps=12, step_ms=16
        )
        ctx.wait(700)
        ctx.check(
            "dragging down a scrolled modal scrolls it instead of closing it",
            ctx.evaluate("!!document.querySelector('#simplemodal-container')"),
        )
        ctx.evaluate(
            "(() => { var c = document.querySelector('#simplemodal-container'); "
            "[c].concat(Array.from(c.querySelectorAll('*'))).forEach(function (n) { n.scrollTop = 0; }); })()"
        )
        ctx.wait(300)
    drag_sheet(ctx, "#simplemodal-container", 520)
    ctx.wait(500)
    ctx.check(
        "dragging a modal down closes it",
        not ctx.evaluate("!!document.querySelector('#simplemodal-container')"),
    )

    # The same drag threw away whatever had been changed in a modal that saves from its button.
    # Once something changes it holds still. Nothing is saved: the modal closes without Save.
    ctx.evaluate("NEWSBLUR.reader.open_preferences_modal()")
    ctx.wait(1800)
    choice = page.locator(
        "#simplemodal-container input[type=radio]:not(:checked) >> visible=true"
    ).first
    choice.tap()
    ctx.wait(300)
    drag_sheet(ctx, "#simplemodal-container", 520)
    ctx.wait(500)
    held = ctx.evaluate(
        "(() => { var c = document.querySelector('#simplemodal-container'); "
        "return {open: !!c, edited: !!c && c.classList.contains('NB-mobile-sheet-edited'), "
        "transform: c && c.style.transform}; })()"
    )
    ctx.check(
        "a modal with a change holds still under a drag down",
        held["open"] and held["edited"] and not held["transform"],
        held,
    )
    ctx.close_overlays()

    # Preferences' segmented controls change a setting without an input or change event, only
    # enabling Save, and their change could still be swiped away.
    ctx.evaluate("NEWSBLUR.reader.open_preferences_modal()")
    ctx.wait(1800)
    page.locator("#simplemodal-container .segmented-control li:not(.NB-active) >> visible=true").first.tap()
    ctx.wait(300)
    drag_sheet(ctx, "#simplemodal-container", 520)
    ctx.wait(500)
    ctx.check(
        "a modal whose Save a segmented control enabled holds still under a drag down",
        ctx.evaluate("!!document.querySelector('#simplemodal-container')"),
    )
    ctx.close_overlays()


def check_swipe_back_anywhere(ctx):
    """The story list only went back from a swipe at the screen's edge. Like the iOS and Android
    apps, a swipe right anywhere on it goes back now, while a short one snaps back and a vertical
    one scrolls. Expects the story list and leaves it on the feed list."""
    width = ctx.viewport["width"]
    # Slow enough (60px over 240ms) to stay under swipe_completes' fling speed on any runner.
    ctx.touch.swipe(140, 420, 200, 425, steps=6, step_ms=40)
    ctx.wait(700)
    short = ctx.state()
    ctx.touch.swipe(200, 600, 205, 300, steps=8)
    ctx.wait(700)
    vertical = ctx.state()
    ctx.touch.swipe(120, 420, width - 20, 425, steps=12)
    ctx.wait(900)
    full = ctx.state()
    ctx.check(
        "a swipe right from the middle of the story list goes back, a short or vertical one doesn't",
        short["screen"] == "titles"
        and not short["transitioning"]
        and vertical["screen"] == "titles"
        and full["screen"] == "feeds",
        (short["screen"], vertical["screen"], full["screen"]),
    )


def check_story_iframe_sandbox(ctx, feed_id):
    """The phone Story view's iframe once had allow-same-origin. /rss_feeds/original_story serves
    the publisher's page from NewsBlur's origin, so its scripts could act as the signed-in reader.
    Expects to be on the story list."""
    ctx.set_layout("grid")
    ctx.tap_story(1)
    # The test feed may block framing; the iframe's sandbox is what matters, so allow it here.
    ctx.evaluate(
        f"(() => {{ NEWSBLUR.assets.get_feed({feed_id}).set('disabled_page', false, {{silent: true}}); "
        "NEWSBLUR.app.mobile.story_pager.update_chrome(); })()"
    )
    ctx.page.locator(".NB-mobile-story-view-option[data-view='story']").tap()
    ctx.wait(1500)
    sandbox = ctx.evaluate(
        "(() => { var f = document.querySelector('.NB-mobile-story-page-current iframe'); "
        "return f ? {sandbox: f.getAttribute('sandbox'), reachable: !!f.contentDocument} : null; })()"
    )
    ctx.check(
        "the Story view iframe can't reach the reader's origin",
        sandbox and "allow-same-origin" not in sandbox["sandbox"] and not sandbox["reachable"],
        sandbox,
    )
    ctx.page.locator(".NB-mobile-story-view-option[data-view='feed']").tap()
    ctx.wait(500)
    ctx.page.locator(".NB-mobile-story-bar .NB-mobile-bar-back").tap()
    ctx.wait(900)
    ctx.set_layout("list")


def check_discovery_back(ctx):
    """Add + Discover's tab entries were tagged as the feed list, so browser Back between two tabs
    hid discovery and showed the feeds. Expects to be on the story list."""
    ctx.page.locator(".NB-mobile-titles-bar .NB-mobile-bar-back").tap()
    ctx.wait(900)
    ctx.page.locator(".NB-feeds-header-add-site").tap()
    ctx.wait(2500)
    # regressions.py: discovery must identify itself and expose the active source tab.
    # The desktop controls can consume the whole header, clipping the only visible tab.
    discovery_header = ctx.evaluate(
        "(() => { const title = document.querySelector('.NB-mobile-titles-bar .NB-mobile-bar-title-text'); "
        "const tab = document.querySelector('.NB-add-site-tab.NB-active'); "
        "return {title: title.textContent.trim(), tab_width: tab.offsetWidth, "
        "available_width: tab.parentElement.clientWidth}; })()"
    )
    ctx.check("discovery has a navigation heading", bool(discovery_header["title"]), discovery_header)
    ctx.check(
        "the active discovery source is visible",
        discovery_header["available_width"] >= discovery_header["tab_width"],
        discovery_header,
    )
    # A phone shows only the current tab; the rest live under More (add_site_view.js). Visit two
    # other tabs so Back crosses an entry written by a tab change.
    paths = [ctx.evaluate("location.pathname")]
    tags = []
    for index in (1, 2):
        ctx.page.locator(".NB-add-site-tabs-overflow-button").tap()
        ctx.wait(500)
        ctx.page.locator(".NB-add-site-tabs-overflow-item >> visible=true").nth(index).tap()
        ctx.wait(1200)
        paths.append(ctx.evaluate("location.pathname"))
        tags.append(ctx.state()["entry"]["screen"])
    ctx.check("discovery tabs each write their own history entry", len(set(paths)) == 3, paths)
    ctx.check("discovery tab entries belong to the story list screen", tags == ["titles", "titles"], tags)
    ctx.page.go_back()
    ctx.wait(1200)
    state = ctx.state()
    ctx.check(
        "browser Back between discovery tabs stays in Add + Discover",
        state["screen"] == "titles" and ctx.evaluate("!!NEWSBLUR.reader.flags.add_site_view"),
        state,
    )
    ctx.page.locator(".NB-mobile-titles-bar .NB-mobile-bar-back").tap()
    ctx.wait(1200)


PILL_STATE = """(() => {
  var bar = document.querySelector('.right-pane > .content-north');
  var pills = bar.querySelectorAll('.NB-feedbar-discover-container, .NB-feedbar-options, .NB-search-container, .NB-taskbar-nav');
  return {
    pending: bar.classList.contains('NB-mobile-pills-pending'),
    height: Math.round(bar.getBoundingClientRect().height),
    visible_pills: Array.prototype.filter.call(pills, function (el) {
      return el.offsetWidth && getComputedStyle(el).visibility !== 'hidden';
    }).length,
    stories: NEWSBLUR.assets.stories.length
  };
})()"""


def check_pills_wait_for_list(ctx, feed_id):
    """While a story list loaded, its bar showed the pills half drawn: squeezed, or without the
    ones the layout adds, before settling. The bar now keeps its row and shows the pills once the
    list has loaded. Expects the feed list. The feed's request is held so the wait is visible."""
    page = ctx.page
    pattern = "**/reader/feed/**"

    def hold(route):
        time.sleep(2)
        route.continue_()

    page.route(pattern, hold)
    ctx.feed_row(feed_id).tap()
    ctx.wait(700)
    loading = ctx.evaluate(PILL_STATE)
    page.wait_for_function("NEWSBLUR.assets.stories.length > 0", timeout=30000)
    ctx.wait(800)
    loaded = ctx.evaluate(PILL_STATE)
    page.unroute(pattern)
    if loading["stories"]:
        print("SKIP the pills wait for a loading list: the list drew from its cache before the request")
    else:
        ctx.check(
            "a loading story list keeps its bar's row and hides the pills",
            loading["pending"] and not loading["visible_pills"] and loading["height"] == loaded["height"],
            (loading, loaded),
        )
    ctx.check(
        "a loaded story list shows its pills", not loaded["pending"] and loaded["visible_pills"] >= 3, loaded
    )


def run(ctx):
    from page_scroll import check_scroll_regressions

    ctx.login("/")
    feed_id = ctx.pick_feed()
    check_regressions(ctx, feed_id)
    ctx.login("/")
    check_pills_wait_for_list(ctx, feed_id)
    ctx.set_layout("list")
    ctx.evaluate("(() => { document.querySelector('#story_titles').scrollTop = 600; })()")
    check_scroll_regressions(ctx)
    ctx.check_no_page_errors()
