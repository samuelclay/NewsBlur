"""
story_titles_study.py: screenshots of story title rows (media/css/reader/story_titles.css).

Takes every layout in each requested state without reloading, and saves nothing: the requests that
would store a layout, a preference or a read story are answered here instead of by the server.

--args is a semicolon list, all optional:
    variants=stacked,single,left,large  row states: List style, image on the leading side, large image
    theme=light,dark            themes (default: light)
    layouts=split,list          layouts (default: split,list,grid,magazine)
    ctx=river,feed              a folder river and a single site (default: river)
    density=compact,comfortable densities (default: the account's own)
    folder=Tech                 folder to open for the river
Shots are named <ctx>-<layout>-<density>-<variant>.png and show the content area only.
"""

import json

DESKTOP_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36"
)
VIEWPORT = {"width": 1440, "height": 900, "mobile": False, "touch": False, "user_agent": DESKTOP_UA}

# story_titles_study.py: sites the sample river is mixed from, so one screen shows many sites, authors
# and images. Their stories are read from the server; only the mix is made here.
SAMPLE_FEEDS = [42, 66, 170, 88, 92, 136, 7, 145, 64, 68, 184, 93]
# Sites shown without images, since plenty of real feeds have none.
TEXT_ONLY_FEEDS = [68, 64]
SAMPLE_FEED = 42

MIX_RIVER = """async () => {
    var feeds = %s, text_only = %s, stories = [], classifiers = {};
    for (var feed_id of feeds) {
        var response = await fetch('/reader/feed/' + feed_id + '?read_filter=all&page=1');
        var data = await response.json();
        classifiers[feed_id] = data.classifiers;
        (data.stories || []).slice(0, 5).forEach(function (story) {
            if (text_only.indexOf(feed_id) != -1) story.image_urls = [];
            stories.push(story);
        });
    }
    // Interleave sites the way a busy river does, then give the mix a spread of states.
    var by_feed = feeds.map(function (id) { return stories.filter(function (s) { return s.story_feed_id == id; }); });
    var mixed = [];
    for (var i = 0; i < 5; i++) by_feed.forEach(function (list, n) { if (list[(i + n) %% 5]) mixed.push(list[(i + n) %% 5]); });
    mixed.forEach(function (story, i) {
        story.read_status = (i %% 5 == 2 || i %% 7 == 4) ? 1 : 0;
        story.intelligence = {feed: 0, author: 0, tags: 0, title: (i == 1 || i == 6) ? 1 : 0};
        story.score = story.intelligence.title;
        story.starred = i == 4;
    });
    return {stories: mixed, classifiers: classifiers};
}""" % (json.dumps(SAMPLE_FEEDS), json.dumps(TEXT_ONLY_FEEDS))

ALL_VARIANTS = ["stacked"]
# story_titles_study.py: each state is the body classes it turns on; the rest are turned off.
STATE_CLASSES = {
    "stacked": "NB-image-preview-small-right",
    "single": "NB-image-preview-small-right NB-list-style-single",
    "left": "NB-image-preview-small-left",
    "large": "NB-image-preview-large-right",
}
ALL_STATE_CLASSES = (
    "NB-list-style-single NB-image-preview-none NB-image-preview-small-left NB-image-preview-small-right "
    "NB-image-preview-large-left NB-image-preview-large-right"
)
STUBBED = [
    "**/profile/set_view_setting**",
    "**/profile/set_preference**",
    "**/profile/clear_view_setting**",
    "**/reader/mark_story_hashes_as_read**",
    "**/reader/mark_story_hash_as_unread**",
    "**/reader/mark_feed_stories_as_read**",
]


def parse_args(raw):
    options = {}
    for part in (raw or "").split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            options[key.strip()] = [item.strip() for item in value.split(",") if item.strip()]
    return options


def shot(ctx, name):
    left = ctx.evaluate("Math.round(document.querySelector('.right-pane').getBoundingClientRect().left)")
    path = ctx.out / f"{name}.png"
    ctx.page.screenshot(
        path=str(path),
        clip={"x": left, "y": 0, "width": ctx.viewport["width"] - left, "height": ctx.viewport["height"]},
    )
    print(f"shot {path.name}")


def run(ctx):
    options = parse_args(ctx.args)
    variants = options.get("variants", ALL_VARIANTS)
    layouts = options.get("layouts", ["list", "grid", "magazine", "split"])
    # Split selects a story, which List would then open inline, so Split always goes last.
    layouts = [l for l in layouts if l != "split"] + [l for l in layouts if l == "split"]
    contexts = options.get("ctx", ["river"])
    folder = options.get("folder", ["Tech"])[0]

    for pattern in STUBBED:
        ctx.page.route(
            pattern,
            lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps({"code": 1, "result": "ok"})
            ),
        )

    ctx.login("/")
    # typography.com serves the reader's webfonts to newsblur.com only, so a dev stack draws them in a
    # fallback face. The repo's own copy (media/fonts/818924) is loaded so the shots show Whitney.
    ctx.page.add_style_tag(url="/media/fonts/818924/C5E93226B259A94D9.css")
    ctx.wait(1500)
    mix = ctx.page.evaluate(MIX_RIVER)

    def answer_river(route):
        # The folder's own answer keeps its shape; only its stories are swapped for the mix.
        response = route.fetch()
        body = response.json()
        url = route.request.url
        first_page = "page=1&" in url + "&" or "page=" not in url
        body["stories"] = mix["stories"] if first_page else []
        body["classifiers"] = mix["classifiers"]
        route.fulfill(response=response, body=json.dumps(body))

    ctx.page.route("**/reader/river_stories**", answer_river)
    densities = options.get("density", [ctx.evaluate("NEWSBLUR.Preferences.density")])

    themes = options.get("theme", ["light"])
    for context in [c + ":" + t for t in themes for c in contexts]:
        context, theme = context.split(":")
        ctx.evaluate(f"$('body').toggleClass('NB-dark', {str(theme == 'dark').lower()})")
        if context == "river":
            ctx.evaluate(f"NEWSBLUR.assets.view_setting('river:{folder}', {{read_filter: 'all'}})")
            ctx.page.locator(f".NB-feedlist .folder_title:has-text('{folder}') >> visible=true").first.click()
        else:
            feed_id = ctx.requested_feed or SAMPLE_FEED
            ctx.evaluate(f"NEWSBLUR.assets.view_setting({feed_id}, {{read_filter: 'all'}})")
            ctx.evaluate(f"NEWSBLUR.reader.open_feed({feed_id})")
        ctx.page.wait_for_function("NEWSBLUR.assets.stories.length > 3", timeout=60000)
        ctx.wait(2500)

        for layout in layouts:
            ctx.evaluate(f"NEWSBLUR.reader.switch_story_layout('{layout}')")
            ctx.wait(3000)
            if layout == "split":
                # A selected row shows the selected state; the story pane opens beside it.
                ctx.evaluate(
                    "(() => { var s = NEWSBLUR.assets.stories.at(3); if (s) s.set('selected', true); "
                    "$('#story_titles').scrollTop(0); })()"
                )
                ctx.wait(2000)
                ctx.evaluate("$('#story_titles').scrollTop(0)")
            for density in densities:
                ctx.evaluate(
                    "(() => { $('body').removeClass('NB-density-compact NB-density-comfortable')"
                    f".addClass('NB-density-{density}'); }})()"
                )
                for variant in variants:
                    ctx.evaluate(
                        f"$('body').removeClass('{ALL_STATE_CLASSES}').addClass('{STATE_CLASSES[variant]}')"
                    )
                    ctx.evaluate("$('#story_titles').scrollTop(0)")
                    ctx.wait(700)
                    shot(ctx, f"{context}-{layout}-{density}-{variant}" + ("" if theme == "light" else "-" + theme))
    ctx.check_no_page_errors()
