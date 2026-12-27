"""
resize.py: a desktop window narrowed past the breakpoint switches to the phone layout with the
open feed, and widening it switches back, leaving the feed's desktop layout untouched.
"""

DESKTOP_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36"
)
VIEWPORT = {"width": 1280, "height": 800, "mobile": False, "touch": False, "user_agent": DESKTOP_UA}


def run(ctx):
    page = ctx.page
    ctx.login("/")
    feed_id = ctx.pick_feed()
    ctx.evaluate(f"NEWSBLUR.reader.open_feed({feed_id})")
    ctx.wait(2500)
    layout = ctx.evaluate(
        f"NEWSBLUR.Preferences.view_settings['{feed_id}'] && NEWSBLUR.Preferences.view_settings['{feed_id}'].l"
    )
    ctx.check("desktop starts without the phone layout", not ctx.state()["active"])
    ctx.shot("01-desktop")

    page.set_viewport_size({"width": 390, "height": 844})
    ctx.wait(2500)
    state = ctx.state()
    ctx.check("narrowing switches to the phone layout", state["active"], state)
    ctx.check("the open feed shows as its story list", state["screen"] == "titles", state)
    ctx.shot("02-narrow")

    page.set_viewport_size({"width": 1280, "height": 800})
    ctx.wait(2500)
    ctx.check(
        "widening switches back",
        not ctx.state()["active"] and not ctx.evaluate("document.body.classList.contains('NB-mobile')"),
    )
    ctx.check(
        "the feed's desktop layout is unchanged",
        ctx.evaluate(
            f"NEWSBLUR.Preferences.view_settings['{feed_id}'] && NEWSBLUR.Preferences.view_settings['{feed_id}'].l"
        )
        == layout,
    )
    ctx.shot("03-desktop-again")
    check_story_survives_app_switch_and_resize(ctx)
    ctx.check_no_page_errors()


def check_story_survives_app_switch_and_resize(ctx):
    """resize.py: an open story on the phone layout survives backgrounded/brief viewport bounces
    without deactivating, and restores its screen and scroll offset after a sustained desktop
    round-trip (views/mobile_layout_view.js)."""
    page = ctx.page
    page.set_viewport_size({"width": 390, "height": 844})
    ctx.wait(1000)

    story_hash = ctx.evaluate(
        """(() => {
          var stories = NEWSBLUR.assets.stories;
          var story = stories.max(function (s) { return (s.get('story_content') || '').length; }) || stories.at(0);
          var content = story.get('story_content') || '';
          story.set('story_content', content + '<div style="height:2200px"></div>', {silent: true});
          NEWSBLUR.app.mobile.open_story(story);
          return story.get('story_hash');
        })()"""
    )
    ctx.wait(700)
    ctx.evaluate(
        """(() => {
          window.scrollTo(0, 520);
          window.__nb_deactivates = 0;
          var orig = NEWSBLUR.app.mobile.deactivate;
          NEWSBLUR.app.mobile.deactivate = function () {
            window.__nb_deactivates += 1;
            return orig.apply(this, arguments);
          };
        })()"""
    )
    ctx.wait(300)

    # Backgrounded viewport bounce (iOS Safari app switch): must not deactivate or lose scroll.
    ctx.evaluate(
        """(() => {
          Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
          Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
          document.dispatchEvent(new Event('visibilitychange'));
        })()"""
    )
    page.set_viewport_size({"width": 980, "height": 844})
    ctx.wait(450)
    page.set_viewport_size({"width": 390, "height": 844})
    ctx.evaluate(
        """(() => {
          delete document.hidden;
          delete document.visibilityState;
          document.dispatchEvent(new Event('visibilitychange'));
        })()"""
    )
    ctx.wait(450)
    after_bg = ctx.evaluate(
        """({
          active: NEWSBLUR.app.mobile.is_active(),
          screen: NEWSBLUR.app.mobile.screen,
          story_hash: NEWSBLUR.app.mobile.story_pager.story_hash(),
          scroll_y: Math.round(window.scrollY),
          deactivates: window.__nb_deactivates
        })"""
    )
    ctx.check(
        "a backgrounded viewport bounce keeps the open story and scroll offset without deactivating",
        after_bg["active"]
        and after_bg["screen"] == "story"
        and after_bg["story_hash"] == story_hash
        and abs(after_bg["scroll_y"] - 520) <= 5
        and after_bg["deactivates"] == 0,
        after_bg,
    )

    # Brief foreground viewport bounce (< DEACTIVATE_DELAY_MS): must not deactivate or lose scroll.
    page.set_viewport_size({"width": 980, "height": 844})
    ctx.wait(80)
    page.set_viewport_size({"width": 390, "height": 844})
    ctx.wait(450)
    after_blip = ctx.evaluate(
        """({
          active: NEWSBLUR.app.mobile.is_active(),
          screen: NEWSBLUR.app.mobile.screen,
          story_hash: NEWSBLUR.app.mobile.story_pager.story_hash(),
          scroll_y: Math.round(window.scrollY),
          deactivates: window.__nb_deactivates
        })"""
    )
    ctx.check(
        "a brief foreground viewport bounce keeps the open story and scroll offset without deactivating",
        after_blip["active"]
        and after_blip["screen"] == "story"
        and after_blip["story_hash"] == story_hash
        and abs(after_blip["scroll_y"] - 520) <= 5
        and after_blip["deactivates"] == 0,
        after_blip,
    )

    # Sustained desktop resize and return to phone: deactivates cleanly, then restores story + scroll.
    page.set_viewport_size({"width": 1280, "height": 800})
    ctx.wait(700)
    in_desktop = ctx.evaluate(
        """({
          active: NEWSBLUR.app.mobile.is_active(),
          deactivates: window.__nb_deactivates
        })"""
    )
    ctx.check(
        "a sustained desktop resize deactivates the phone layout",
        not in_desktop["active"] and in_desktop["deactivates"] == 1,
        in_desktop,
    )

    page.set_viewport_size({"width": 390, "height": 844})
    ctx.wait(700)
    restored = ctx.evaluate(
        """({
          active: NEWSBLUR.app.mobile.is_active(),
          screen: NEWSBLUR.app.mobile.screen,
          story_hash: NEWSBLUR.app.mobile.story_pager.story_hash(),
          history_screen: history.state && history.state.nb_mobile && history.state.nb_mobile.screen,
          scroll_y: Math.round(window.scrollY)
        })"""
    )
    ctx.check(
        "returning to phone layout restores the open story screen and scroll offset",
        restored["active"]
        and restored["screen"] == "story"
        and restored["story_hash"] == story_hash
        and restored["history_screen"] == "story"
        and abs(restored["scroll_y"] - 520) <= 5,
        restored,
    )
    ctx.shot("04-story-restored")
