"""
story_lists.py: screenshots of every place story rows are drawn outside the main story list: the
dashboard, related stories under a story, the Related sites popover and Add Site. They all take the
Story titles menu's choices (media/css/reader/story_titles.css).

--args: theme=light,dark   set=st_bar:bar,...   feed=<id>
"""

import json

from scenarios.appearance_menus import STUBBED, VIEWPORT, parse_args, shot  # noqa: F401


def run(ctx):
    options = parse_args(ctx.args)
    for pattern in STUBBED:
        ctx.page.route(
            pattern,
            lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps({"code": 1, "result": "ok"})
            ),
        )
    ctx.login("/")
    ctx.page.add_style_tag(url="/media/fonts/818924/C5E93226B259A94D9.css")
    ctx.wait(4000)
    for pair in options.get("set", []):
        pref, value = pair.split(":")
        ctx.evaluate(f"NEWSBLUR.assets.preference('{pref}', '{value}')")
    ctx.evaluate("NEWSBLUR.reader.apply_story_styling()")
    for theme in options.get("theme", ["light"]):
        suffix = "" if theme == "light" else "-" + theme
        ctx.evaluate(f"NEWSBLUR.reader.switch_theme('{theme}')")
        ctx.wait(1500)
        shot(ctx, "dashboard" + suffix)

        feed_id = options.get("feed", [None])[0] or ctx.evaluate(
            "(() => { var f = NEWSBLUR.assets.feeds.find(function (f) { return f.get('active') && f.get('ps') + f.get('nt') > 3; }); return f && f.id; })()"
        )
        ctx.evaluate(f"NEWSBLUR.assets.view_setting({feed_id}, {{read_filter: 'all', layout: 'split'}})")
        ctx.evaluate(f"NEWSBLUR.reader.open_feed({feed_id})")
        ctx.page.wait_for_function("NEWSBLUR.assets.stories.length > 2", timeout=60000)
        ctx.wait(2000)
        ctx.evaluate("(() => { NEWSBLUR.assets.stories.at(0).set('selected', true); })()")
        ctx.wait(2500)
        ctx.page.locator(".NB-feed-story .NB-feed-story-discover >> visible=true").first.click()
        ctx.wait(6000)
        ctx.evaluate("(() => { var el = $('.NB-feed-story .NB-story-titles:visible')[0]; if (el) el.scrollIntoView({block: 'center'}); })()")
        ctx.wait(800)
        shot(ctx, "related-stories" + suffix)

        ctx.page.locator(".NB-feedbar .NB-feedbar-discover-container >> visible=true").first.click()
        ctx.wait(6000)
        shot(ctx, "related-sites" + suffix)
        ctx.page.keyboard.press("Escape")
        ctx.wait(800)

        ctx.evaluate("NEWSBLUR.reader.open_add_site()")
        ctx.wait(7000)
        shot(ctx, "add-site" + suffix)
        ctx.evaluate("NEWSBLUR.reader.open_river_stories()")
        ctx.wait(2000)
        ctx.page.keyboard.press("Escape")
        ctx.wait(2500)
    ctx.check_no_page_errors()
