"""
story_titles_phone.py: screenshots of story title rows (media/css/reader/story_titles.css) on the
phone layout, in each layout the phone offers. Saves nothing: layout requests are answered here.
"""

import json

# story_titles_phone.py: the phone's own layout names (harness.py set_layout).
LAYOUTS = ["list", "page", "grid"]


def run(ctx):
    for pattern in ["**/profile/set_view_setting**", "**/profile/set_preference**", "**/reader/mark_story_hashes_as_read**"]:
        ctx.page.route(
            pattern,
            lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps({"code": 1, "result": "ok"})
            ),
        )
    ctx.login("/")
    ctx.open_feed(ctx.requested_feed or ctx.pick_feed())
    for layout in LAYOUTS:
        ctx.set_layout(layout)
        ctx.wait(1500)
        ctx.shot(f"phone-{layout}")
    ctx.check_no_page_errors()
