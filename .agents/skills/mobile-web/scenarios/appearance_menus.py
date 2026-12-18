"""
appearance_menus.py: screenshots of the Feeds, Story titles and Style menus
(media/js/newsblur/views/appearance_popover.js) open over the reader, and of a few of their choices.

Saves nothing: the requests that would store a preference or a read story are answered here.

--args is a semicolon list, all optional:
    theme=light,dark     themes (default: light)
    folder=Tech          folder to open
    set=st_bar:none,fl_counts:round   preferences to change before shooting (named <name>-set.png)
    detail=reader,cover  Story presets to shoot the story pane in (named detail-<preset>.png)
    presets=reader,cover Story titles presets to shoot (named preset-<layout>-<preset>.png), with
                         layouts=split,list,grid,magazine (default list,split), closed=1 to leave no
                         story open, and site=<feed title> to shoot a single site instead of the folder
    feeds=airy,cards     Feeds presets to shoot the feed list in (named feeds-<preset>.png); with it,
                         view=focus picks the feed list filter (all, unread or focus), hover=folder or
                         hover=site rests the pointer on a row, and set= still applies
"""

import json

DESKTOP_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36"
)
VIEWPORT = {"width": 1440, "height": 900, "mobile": False, "touch": False, "user_agent": DESKTOP_UA}
STUBBED = [
    "**/profile/set_view_setting**",
    "**/profile/clear_view_setting**",
    "**/profile/set_collapsed_folders**",
    "**/profile/set_preference**",
    "**/reader/mark_story_hashes_as_read**",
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
    path = ctx.out / f"{name}.png"
    ctx.page.screenshot(path=str(path))
    print(f"shot {path.name}")


def close_popover(ctx):
    # Escape with no menu open would close the folder, so only press it when one is showing.
    if ctx.evaluate("$('.NB-popover').length"):
        ctx.page.keyboard.press("Escape")
    ctx.wait(500)


def check_story_metadata(ctx, theme):
    # story_detail_view.js may put the date in a banner or calendar and the first tag above the title.
    failures = ctx.evaluate(
        """(() => {
            const story = NEWSBLUR.reader.active_story;
            const original = story.pick("story_authors", "story_tags");
            story.set({story_authors: "Ada", story_tags: ["Design"]}, {silent: true});
            story.story_view.render_header();
            const pieces = {
                sd_date: ".NB-feed-story-date, .NB-feed-story-site-ago, .NB-feed-story-leaf, .NB-feed-story-feed-date",
                sd_author: ".NB-feed-story-author",
                sd_showtags: ".NB-feed-story-tag, .NB-feed-story-kicker"
            };
            const failures = [];
            for (const preset of NEWSBLUR.Appearance.areas().detail.presets) {
                NEWSBLUR.Appearance.choose_preset("detail", preset.name);
                for (const [setting, selector] of Object.entries(pieces)) {
                    for (const state of ["off", "on"]) {
                        NEWSBLUR.Appearance.change("detail", setting, state);
                        if (story.story_view.$(selector).is(":visible") !== (state === "on")) {
                            failures.push([preset.name, setting, state]);
                        }
                    }
                }
            }
            story.set(original, {silent: true});
            story.story_view.render_header();
            return failures;
        })()"""
    )
    ctx.check(f"every {theme} story header can hide and restore dates, authors and tags", not failures, failures)


def check_story_actions(ctx, theme):
    # appearance_popover.js must not rebuild an open story and discard a draft for a button change.
    retained = ctx.evaluate(
        """(() => {
            const {Appearance, Preferences, reader} = NEWSBLUR;
            const share = Preferences.show_sideoption_share;
            const email = Preferences.show_sideoption_email;
            Appearance.change("detail", "show_sideoption_share", "on");
            const story = reader.active_story, view = story.story_view;
            view.$(".NB-feed-story-share").click();
            const pane = reader.$s.$feed_scroll[0], start = pane.scrollTop;
            pane.scrollTop += 100;
            const position = pane.scrollTop;
            const draft = view.$(".NB-sideoption-share-comments");
            const previous = draft.val();
            draft.val("Unsent comment");
            Appearance.change("detail", "show_sideoption_email", email ? "off" : "on");
            const retained = reader.active_story === story && story.story_view === view && view.el.isConnected &&
                pane.scrollTop === position && view.$(".NB-sideoption-share-comments").val() === "Unsent comment" &&
                view.$(".NB-feed-story-share").hasClass("NB-active") &&
                Boolean(view.$(".NB-feed-story-email").length) !== Boolean(email);
            draft.val(previous);
            view.$(".NB-feed-story-share").click();
            Appearance.change("detail", "show_sideoption_email", email ? "on" : "off");
            Appearance.change("detail", "show_sideoption_share", share ? "on" : "off");
            pane.scrollTop = start;
            return retained;
        })()"""
    )
    ctx.check(f"changing a {theme} story button preserves the open story, position and draft", retained)


def check_story_modes(ctx, theme):
    # story_list_view.js selects the story under the pointer on scroll. A mode change
    # must not briefly scroll to and select the first article, even on a repeated click.
    ctx.evaluate("void NEWSBLUR.assets.stories.at(1).set('selected', true)")
    ctx.wait(600)
    ctx.evaluate("NEWSBLUR.reader.$s.$feed_scroll[0].scrollTop = 180")
    position = """(() => {
        const {reader, assets} = NEWSBLUR;
        const story = reader.active_story;
        const top = reader.$s.$feed_scroll[0].getBoundingClientRect().top;
        const offset = story.story_view.el.getBoundingClientRect().top - top;
        return [story.get("story_hash"), assets.stories.previous_stories_stack.length, offset];
    })()"""
    start = ctx.evaluate(position)
    for value, label in (("0", "All stories"), ("0", "All stories again"), ("1", "Single story")):
        ctx.page.locator(f".NB-appearance-detail [data-pref=feed_view_single_story][data-value='{value}']").click()
        ctx.wait(650)
        current = ctx.evaluate(position)
        ctx.check(
            f"choosing {theme} {label} keeps the article, history and reading position",
            current[:2] == start[:2] and abs(current[2] - start[2]) < 2,
        )


def check_last_story_position(ctx, theme):
    # On a wide pane the buttons beside a short story can set its height.
    # Remeasuring them in story_detail_view.js must not pull the reader up.
    at_end = ctx.evaluate(
        """(() => {
            const pane = NEWSBLUR.reader.$s.$feed_scroll[0];
            const last = $(pane).find(".NB-feed-story:visible").last()[0].nb_story_detail_view.model;
            const content = last.get("story_content");
            const anchor = pane.style.overflowAnchor, start = pane.scrollTop;
            last.set("story_content", "<p>Short update</p>");
            pane.style.overflowAnchor = "none";
            pane.scrollTop = pane.scrollHeight;
            const bottom = pane.scrollTop;
            last.trigger("change:images_loaded", last, true);
            const stayed = pane.scrollTop === bottom;
            pane.style.overflowAnchor = anchor;
            last.set("story_content", content);
            pane.scrollTop = start;
            return stayed;
        })()"""
    )
    ctx.check(f"{theme} image completion keeps the final story at the bottom", at_end)


def check_margin_tags(ctx, theme):
    # headers.css folds Margin below the title where reader.css also fills the available story width.
    page = ctx.page
    original = page.viewport_size
    anchor = ctx.evaluate("NEWSBLUR.assets.preference('story_pane_anchor')")
    if anchor != "west":
        ctx.evaluate("NEWSBLUR.Appearance.change('detail', 'story_pane_anchor', 'west')")
    ctx.evaluate("NEWSBLUR.Appearance.choose_preset('detail', 'margin')")
    ctx.evaluate("NEWSBLUR.Appearance.change('detail', 'sd_showtags', 'on')")
    offset = ctx.evaluate("window.innerWidth - $('#story_pane').width()")
    page.set_viewport_size(dict(original, width=offset + 400))
    ctx.wait(900)
    page.locator(".NB-taskbar-options:visible").first.click()
    inline = page.locator(".NB-appearance-detail [data-pref=sd_tagsat][data-value=inline]")
    inline.click()
    page.set_viewport_size(dict(original, width=offset + 1100))
    ctx.wait(1100)
    ctx.check(f"the {theme} Margin column fixes tag placement", not inline.is_visible())
    check_last_story_position(ctx, theme)
    position = ctx.evaluate("NEWSBLUR.assets.preference('story_position')")
    right = page.locator(".NB-appearance-detail [data-pref=story_position][data-value=right]")
    right.click()
    # reader.css frees up the space beside the story when the buttons move below it.
    page.set_viewport_size(dict(original, width=offset + 900))
    ctx.wait(1100)
    ctx.check(f"{theme} Position stays available when the story padding shrinks", right.is_visible())
    page.set_viewport_size(dict(original, width=offset + 400))
    ctx.wait(900)
    ctx.check(
        f"narrowing {theme} Margin restores inline tags",
        inline.is_visible() and inline.get_attribute("aria-pressed") == "true",
    )
    ctx.check(f"{theme} Position hides when every alignment fills the pane", not right.is_visible())
    page.set_viewport_size(dict(original, width=offset + 900))
    ctx.wait(900)
    ctx.check(
        f"widening the {theme} pane restores the selected story alignment",
        right.is_visible() and right.get_attribute("aria-pressed") == "true",
    )
    page.evaluate("value => NEWSBLUR.Appearance.change('detail', 'story_position', value)", position)
    close_popover(ctx)
    page.set_viewport_size(original)
    if anchor != "west":
        page.evaluate("value => NEWSBLUR.Appearance.change('detail', 'story_pane_anchor', value)", anchor)


def check_title_metadata(ctx, layout, preset, theme):
    # story_title_view.js can render the date as a clock and the site as a section label or emblem.
    result = ctx.evaluate(
        """(() => {
            const appearance = NEWSBLUR.Appearance;
            const area = appearance.active_titles_area();
            const prefix = appearance.areas()[area].prefix;
            const rows = $("#story_titles .NB-story-title:visible").not(".NB-story-title-cluster");
            if (!rows.length) return "no rows";
            const pieces = {
                time: ".story_date, .NB-storytitles-clock",
                site: ".NB-story-feed, .NB-storytitles-kicker-site, .NB-storytitles-emblem",
                author: ".NB-storytitles-author",
                tag: ".NB-storytitles-tag, .NB-sg-fallback-tag, .NB-sm-seam-pill"
            };
            const failures = [];
            for (const setting of appearance.settings(area)) {
                const selector = pieces[setting.key];
                if (!selector || !setting.pref.startsWith(prefix + "_")) continue;
                const original = appearance.value(setting);
                const visible = () => rows.find(selector).filter(":visible").length;
                const before = visible();
                appearance.change(area, setting.pref, "off");
                if (visible()) failures.push(setting.pref + " stayed visible");
                appearance.change(area, setting.pref, original);
                if (visible() !== before) failures.push(setting.pref + " failed to restore");
            }
            return failures;
        })()"""
    )
    ctx.check(f"{theme} {layout} {preset} can hide and restore row metadata", not result, result)


def shoot_feed_list(ctx, options):
    # Each Feeds preset over a feed list that shows every kind of row: a site with focus and hidden
    # counts, a muted site, one that fails to fetch, one never fetched, and a collapsed folder.
    # The rows are chosen with every site showing, then the filter that was asked for is put on.
    ctx.evaluate("NEWSBLUR.reader.slide_intelligence_slider(-1)")
    ctx.wait(1500)
    ctx.evaluate(
        "(() => { var $list = $('#feed_list ul.folder:not(.NB-root):visible').filter(function () { return $(this).children('.feed:visible').length > 7; }).first();"
        " var feeds = $list.children('.feed:visible').map(function () { return NEWSBLUR.assets.get_feed($(this).data('id')); }).get();"
        " feeds[1].set({ ps: 2, nt: 7 }); feeds[2].set({ ps: 0, nt: 0, ng: 3 }); feeds[3].set({ active: false });"
        " feeds[4].set({ has_exception: true, exception_type: 'feed' }); feeds[5].set({ fetched_once: false, has_exception: false });"
        " feeds[6].set({ ps: 4, nt: 0 }); $list.children('.feed:visible').first().addClass('selected'); $list.parent().addClass('NB-test-folder'); })()"
    )
    view = options.get("view", ["all"])[0]
    if view != "all":
        ctx.evaluate("NEWSBLUR.reader.slide_intelligence_slider(%d)" % {"unread": 0, "focus": 1}[view])
        ctx.wait(1500)
    # Layouts differ in height, so the folder is brought back to the same place for every shot.
    scroll = (
        "(() => { var $scroll = $('.NB-feedlists'); $scroll.scrollTop($scroll.scrollTop() + $('.NB-test-folder').offset().top - $scroll.offset().top - %s); })()"
        % options.get("scroll", ["260"])[0]
    )
    for pair in options.get("set", []):
        pref, value = pair.split(":")
        ctx.evaluate(f"NEWSBLUR.assets.preference('{pref}', '{value}')")
    for theme in options.get("theme", ["light"]):
        suffix = "" if theme == "light" else "-" + theme
        ctx.evaluate(f"NEWSBLUR.reader.switch_theme('{theme}')")
        ctx.wait(800)
        for preset in options["feeds"]:
            ctx.evaluate(f"NEWSBLUR.Appearance.choose_preset('feeds', '{preset}')")
            ctx.evaluate(scroll)
            if "hover" in options:
                kind = ".folder_title" if options["hover"][0] == "folder" else "ul.folder > .feed"
                ctx.page.locator(f".NB-test-folder > {kind} >> visible=true").nth(0 if kind == ".folder_title" else 3).hover()
            ctx.wait(900)
            ctx.check(f"the {preset} feed list is no wider than its pane", ctx.evaluate("$('.NB-feedlists')[0].scrollWidth <= $('.NB-feedlists')[0].clientWidth + 1"))
            path = ctx.out / f"feeds-{preset}{suffix}.png"
            ctx.page.locator(".left-pane >> visible=true").first.screenshot(path=str(path))
            print(f"shot {path.name}")
    ctx.evaluate("NEWSBLUR.Appearance.choose_preset('feeds', 'standard')")
    ctx.check_no_page_errors()


def run(ctx):
    options = parse_args(ctx.args)
    folder = options.get("folder", ["Tech"])[0]
    for pattern in STUBBED:
        ctx.page.route(
            pattern,
            lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps({"code": 1, "result": "ok"})
            ),
        )
    ctx.login("/")
    # typography.com serves the reader's webfonts to newsblur.com only; load the repo's own copy.
    ctx.page.add_style_tag(url="/media/fonts/818924/C5E93226B259A94D9.css")
    ctx.wait(1500)
    ctx.evaluate(f"NEWSBLUR.assets.view_setting('river:{folder}', {{read_filter: 'all'}})")
    ctx.page.locator(f".NB-feedlist .folder_title:has-text('{folder}') >> visible=true").first.click()
    ctx.page.wait_for_function("NEWSBLUR.assets.stories.length > 3", timeout=60000)
    ctx.evaluate("NEWSBLUR.reader.switch_story_layout('split')")
    ctx.wait(2500)
    ctx.evaluate("(() => { var s = NEWSBLUR.assets.stories.at(1); if (s) s.set('selected', true); })()")
    ctx.wait(2500)

    if "presets" in options:
        # Each Story titles preset in Split and in List (or the layouts named), in each theme.
        if "site" in options:
            # A single site's list, where rows carry no site name.
            feed_id = ctx.evaluate("(() => { var f = NEWSBLUR.assets.feeds.find(function (f) { return f.get('active') && f.get('feed_title') == %s; }) || NEWSBLUR.assets.feeds.find(function (f) { return f.get('active') && f.get('ps') + f.get('nt') > 3; }); return f && f.id; })()" % json.dumps(options["site"][0]))
            ctx.evaluate(f"NEWSBLUR.assets.view_setting('feed:{feed_id}', {{read_filter: 'all'}})")
            ctx.evaluate(f"NEWSBLUR.reader.open_feed({feed_id})")
            ctx.wait(4000)
        for theme in options.get("theme", ["light"]):
            suffix = "" if theme == "light" else "-" + theme
            ctx.evaluate(f"NEWSBLUR.reader.switch_theme('{theme}')")
            ctx.wait(800)
            for layout in options.get("layouts", ["list", "split"]):
                ctx.evaluate(f"NEWSBLUR.reader.switch_story_layout('{layout}')")
                ctx.wait(2500)
                if "closed" in options:
                    # No story open, so a full width layout shows its rows instead of one story.
                    ctx.evaluate("NEWSBLUR.assets.stories.each(function (s) { s.set('selected', false); })")
                    ctx.wait(800)
                area = ctx.evaluate("NEWSBLUR.Appearance.active_titles_area()")
                for preset in options["presets"]:
                    ctx.evaluate(f"NEWSBLUR.Appearance.choose_preset('{area}', '{preset}')")
                    ctx.wait(1500)
                    ctx.evaluate("(() => { $('#story_titles').scrollTop(0); $('.NB-feed-story-view, .NB-feed-stories-container, #story_pane .right-pane').scrollTop(0); })()")
                    shot(ctx, f"preset-{layout}-{preset}{suffix}")
                    check_title_metadata(ctx, layout, preset, theme)
                ctx.evaluate(f"NEWSBLUR.Appearance.choose_preset('{area}', 'standard')")
        ctx.check_no_page_errors()
        return

    if "detail" in options:
        # Each Story preset, on a story that has an image and tags when the folder holds one.
        ctx.evaluate(
            "(() => { var s = NEWSBLUR.assets.stories.find(function (s) { return s.image_url(0) && (s.get('story_tags') || []).length; })"
            " || NEWSBLUR.assets.stories.at(1); NEWSBLUR.assets.stories.each(function (o) { o.set('selected', false); }); s.set('selected', true); })()"
        )
        ctx.wait(2500)
        for theme in options.get("theme", ["light"]):
            suffix = "" if theme == "light" else "-" + theme
            ctx.evaluate(f"NEWSBLUR.reader.switch_theme('{theme}')")
            ctx.wait(800)
            for preset in options["detail"]:
                ctx.evaluate(f"NEWSBLUR.Appearance.choose_preset('detail', '{preset}')")
                ctx.wait(1200)
                path = ctx.out / f"detail-{preset}{suffix}.png"
                ctx.page.locator("#story_pane >> visible=true").first.screenshot(path=str(path))
                print(f"shot {path.name}")
            check_story_metadata(ctx, theme)
            check_story_actions(ctx, theme)
            check_margin_tags(ctx, theme)
        ctx.evaluate("NEWSBLUR.Appearance.choose_preset('detail', 'standard')")
        ctx.check_no_page_errors()
        return

    if "feeds" in options:
        shoot_feed_list(ctx, options)
        return

    if "dashboard" in options:
        # On the dashboard only the Feeds button is showing; the tabs still reach the other two.
        ctx.page.keyboard.press("Escape")
        ctx.wait(1500)
        ctx.page.locator(".NB-appearance-trigger-feeds >> visible=true").first.click()
        ctx.wait(700)
        for area in ("titles", "detail", "feeds"):
            ctx.page.locator(f".NB-appearance-tab[data-area={area}]").first.click()
            ctx.wait(1500)
            ctx.check(f"the {area} tab opens on the dashboard", ctx.evaluate(f"$('.NB-popover:visible .NB-appearance-{area}').length == 1"))
        shot(ctx, "dashboard-tabs")
        ctx.check_no_page_errors()
        return

    for theme in options.get("theme", ["light"]):
        suffix = "" if theme == "light" else "-" + theme
        ctx.evaluate(f"NEWSBLUR.reader.switch_theme('{theme}')")
        ctx.wait(800)
        shot(ctx, "reader" + suffix)
        for area, selector in (
            ("feeds", ".NB-appearance-trigger-feeds"),
            ("titles", ".NB-appearance-trigger-titles"),
            ("style", ".NB-taskbar-options"),
        ):
            trigger = ctx.page.locator(f"{selector} >> visible=true").first
            trigger.press("Space" if area == "titles" else "Enter")
            ctx.wait(900)
            ctx.check(
                f"the keyboard enters the {area} menu",
                ctx.evaluate("!!document.activeElement.closest('.NB-appearance-popover')"),
            )
            gap = ctx.evaluate("(() => { var p = $('.NB-popover:visible')[0].getBoundingClientRect(); var b = $('%s:visible')[0].getBoundingClientRect(); return Math.round(Math.min(Math.abs(p.top - b.bottom), Math.abs(b.top - p.bottom))); })()" % selector)
            ctx.check(f"the {area} menu hangs from its button", gap < 30, f"{gap}px away")
            wrapped = ctx.evaluate("(() => $('.NB-popover:visible .NB-appearance-control:not(.NB-appearance-control-wraps) .NB-appearance-options, .NB-popover:visible .NB-appearance-heading').filter(function () { var mids = $(this).children(':visible').map(function () { var r = this.getBoundingClientRect(); return Math.round((r.top + r.bottom) / 2); }).get(); return _.max(mids) - _.min(mids) > 6; }).map(function () { return $(this).prev().text() || 'heading'; }).get().join(', '))()")
            ctx.check(f"no row wraps in the {area} menu", wrapped == "", wrapped)
            shot(ctx, f"menu-{area}{suffix}")
            # The menus scroll; a second shot shows the rest.
            ctx.evaluate("(() => { $('.NB-appearance-popover').scrollTop(9999); })()")
            ctx.wait(300)
            shot(ctx, f"menu-{area}{suffix}-end")
            close_popover(ctx)
            ctx.check(f"Escape returns focus to {area}", trigger.evaluate("el => el === document.activeElement"))
        # The tabs at the top of a menu move between the three.
        ctx.page.locator(".NB-appearance-trigger-feeds >> visible=true").first.click()
        ctx.wait(700)
        ctx.page.locator(".NB-appearance-tab[data-area=detail]").first.click()
        ctx.wait(1500)
        ctx.check("the Story tab opens the Story menu", ctx.evaluate("$('.NB-style-popover:visible .NB-appearance-detail').length == 1"))
        shot(ctx, "tabs-story" + suffix)
        ctx.page.locator(".NB-appearance-tab[data-area=titles]").first.click()
        ctx.wait(1500)
        ctx.check("the Story titles tab opens that menu", ctx.evaluate("$('.NB-appearance-popover:visible .NB-appearance-titles').length == 1"))
        shot(ctx, "tabs-titles" + suffix)
        close_popover(ctx)
        # The header's title redraws itself (counts changing); the Story titles button must survive,
        # in a folder and in a single site.
        ctx.evaluate("(() => { var v = NEWSBLUR.app.story_titles_header.view; if (v && v.render) v.render(); })()")
        ctx.wait(400)
        ctx.check("the Story titles button survives a folder title redraw", ctx.evaluate("$('.NB-appearance-trigger-titles:visible').length == 1"))
        feed_id = ctx.evaluate("(() => { var f = NEWSBLUR.assets.feeds.find(function (f) { return f.get('active') && f.get('ps') + f.get('nt') > 0; }); return f && f.id; })()")
        if feed_id:
            ctx.evaluate(f"NEWSBLUR.reader.open_feed({feed_id})")
            ctx.wait(4000)
            ctx.check("the Story titles button shows for a single site", ctx.evaluate("$('.NB-appearance-trigger-titles:visible').length == 1"))
            ctx.evaluate(f"(() => {{ var f = NEWSBLUR.assets.get_feed({feed_id}); f.set('nt', f.get('nt') + 1); f.trigger('change:nt'); var v = NEWSBLUR.app.story_titles_header.view; if (v && v.render) v.render(); }})()")
            ctx.wait(500)
            ctx.check("the Story titles button survives a site title redraw", ctx.evaluate("$('.NB-appearance-trigger-titles:visible').length == 1"))
            shot(ctx, "single-site" + suffix)
            ctx.page.locator(f".NB-feedlist .folder_title:has-text('{folder}') >> visible=true").first.click()
            ctx.wait(4000)

        # Feed list spacing must not move story titles, even before story titles have their own.
        ctx.evaluate("(() => { delete NEWSBLUR.Preferences.story_title_density; delete NEWSBLUR.Preferences.story_title_size; NEWSBLUR.reader.apply_story_styling(); })()")
        row_before = ctx.evaluate("$('#story_titles .NB-story-title:visible').eq(2).outerHeight()")
        feed_before = ctx.evaluate("$('.NB-feedlist .feed:visible').first().outerHeight()")
        other = "comfortable" if ctx.evaluate("NEWSBLUR.Preferences.density") == "compact" else "compact"
        ctx.page.locator(".NB-appearance-trigger-feeds >> visible=true").first.click()
        ctx.wait(700)
        ctx.page.locator(f".NB-appearance-popover [data-pref=density][data-value={other}]").first.click()
        ctx.wait(600)
        ctx.check("feed list spacing leaves unset story titles alone", row_before == ctx.evaluate("$('#story_titles .NB-story-title:visible').eq(2).outerHeight()"))
        ctx.check("the feed list took the new spacing", feed_before != ctx.evaluate("$('.NB-feedlist .feed:visible').first().outerHeight()"))
        ctx.page.locator(f".NB-appearance-popover [data-pref=density]:not([data-value={other}])").first.click()
        close_popover(ctx)

        # Size and spacing are separate for the feed list and for story titles.
        before = ctx.evaluate("[$('.NB-feedlist .feed_title:visible').first().css('font-size'), $('.NB-feedlist .feed:visible').first().outerHeight()]")
        ctx.page.locator(".NB-appearance-trigger-titles >> visible=true").first.click()
        ctx.wait(700)
        ctx.page.locator(".NB-appearance-popover [data-pref=story_title_size][data-value=xl]").first.click()
        ctx.page.locator(".NB-appearance-popover [data-pref=story_title_density][data-value=comfortable]").first.click()
        ctx.wait(600)
        after = ctx.evaluate("[$('.NB-feedlist .feed_title:visible').first().css('font-size'), $('.NB-feedlist .feed:visible').first().outerHeight()]")
        ctx.check("story title size and spacing leave the feed list alone", before == after, f"{before} -> {after}")
        ctx.check("story titles took the new size", ctx.evaluate("$('body').hasClass('NB-theme-feed-size-xl') && $('body').hasClass('NB-density-comfortable')"))
        shot(ctx, "separate-size" + suffix)
        ctx.page.locator(".NB-appearance-popover [data-pref=story_title_size][data-value=m]").first.click()
        ctx.page.locator(".NB-appearance-popover [data-pref=story_title_density][data-value=compact]").first.click()
        close_popover(ctx)
        title_before = ctx.evaluate("$('#story_titles .NB-storytitles-title:visible').first().css('font-size')")
        ctx.page.locator(".NB-appearance-trigger-feeds >> visible=true").first.click()
        ctx.wait(700)
        ctx.page.locator(".NB-appearance-popover [data-pref=feed_size][data-value=xl]").first.click()
        ctx.wait(600)
        ctx.check("feed list size leaves story titles alone", title_before == ctx.evaluate("$('#story_titles .NB-storytitles-title:visible').first().css('font-size')"))
        ctx.check("the feed list took the new size", ctx.evaluate("$('.NB-feedlist .feed_title:visible').first().css('font-size')") != before[0])
        shot(ctx, "separate-feeds" + suffix)
        ctx.page.locator(".NB-appearance-popover [data-pref=feed_size][data-value=m]").first.click()
        close_popover(ctx)

        # The preview's default S is drawn smaller than M: its rule is nested under the row's own selector
        # (css/reader/story_titles_options.css), which only works while the browser resolves that nesting.
        preview_scale = "getComputedStyle($('#story_titles .NB-story-title:visible')[2]).getPropertyValue('--st-preview-scale').trim()"
        preview_size = "$('#story_titles .NB-story-title:visible .NB-storytitles-content-preview').first().css('font-size')"
        ctx.evaluate("(() => { delete NEWSBLUR.Preferences.st_psize; delete NEWSBLUR.Preferences.st_preview; NEWSBLUR.reader.apply_story_styling(); })()")
        small = [ctx.evaluate(preview_scale), ctx.evaluate(preview_size)]
        ctx.page.locator(".NB-appearance-trigger-titles >> visible=true").first.click()
        ctx.wait(700)
        ctx.page.locator(".NB-appearance-popover [data-pref=st_psize][data-value=m]").first.click()
        ctx.wait(600)
        medium = [ctx.evaluate(preview_scale), ctx.evaluate(preview_size)]
        ctx.check("the preview's default S is drawn smaller than M", small[0] == "0.91" and medium[0] == "1" and small[1] != medium[1], f"{small} -> {medium}")
        ctx.page.locator(".NB-appearance-popover [data-pref=st_psize][data-value=s]").first.click()
        close_popover(ctx)
        # Click through real controls: an option, a switch, an older setting and a preset.
        ctx.page.locator(".NB-appearance-trigger-titles >> visible=true").first.click()
        ctx.wait(700)
        saves = []

        def count_save(request, saves=saves):
            if "set_preference" in request.url:
                saves.append(request.url)

        for selector in (
            "[data-pref=st_bar][data-value=none]",
            "[data-pref=st_author]",
            "[data-pref=story_title_density][data-value=comfortable]",
            "[data-preset=headline]",
        ):
            if "preset" in selector:
                shot(ctx, "custom-titles" + suffix)
                ctx.page.on("request", count_save)
            ctx.page.locator(f".NB-appearance-popover {selector}").first.click()
            ctx.wait(400)
        ctx.check(
            "clicking a preset applies it",
            ctx.evaluate("$('body').hasClass('NB-st-title-bold') && $('body').hasClass('NB-st-size-xl') && $('body').hasClass('NB-st-bar-bar')"),
        )
        # A page closed mid-preset must not come back half changed, so the preset is one save.
        ctx.check("a preset is saved in one request", len(saves) == 1, f"{len(saves)} requests")
        ctx.page.remove_listener("request", count_save)
        # reader.js binds Enter and Space on the document; count the keydowns that get that far.
        ctx.evaluate("window.nb_test_keys = 0; $(document).on('keydown.nb_test', function () { window.nb_test_keys += 1; })")
        ctx.page.locator(".NB-appearance-popover [data-pref=st_bar][data-value=none]").first.focus()
        ctx.page.keyboard.press("Enter")
        ctx.wait(400)
        ctx.check("Enter chooses the focused option", ctx.evaluate("$('body').hasClass('NB-st-bar-none')"))
        ctx.page.locator(".NB-appearance-popover [data-preset=headline]").first.focus()
        ctx.page.keyboard.press("Space")
        ctx.wait(400)
        ctx.check("Space chooses the focused preset", ctx.evaluate("$('body').hasClass('NB-st-bar-bar')"))
        ctx.check("Enter and Space never reach the reader's shortcuts", ctx.evaluate("window.nb_test_keys") == 0)
        ctx.evaluate("$(document).off('keydown.nb_test')")
        shot(ctx, "clicked-titles" + suffix)
        close_popover(ctx)
        ctx.page.locator(".NB-taskbar-options >> visible=true").first.click()
        ctx.wait(700)
        for selector in ("[data-pref=story_size][data-value=m]", "[data-pref=sd_tags][data-value=hash]", "[data-pref=feed_view_single_story][data-value='1']"):
            ctx.page.locator(f".NB-appearance-popover {selector}").first.click()
            ctx.wait(500)
        ctx.check("clicking a story option applies it", ctx.evaluate("$('body').hasClass('NB-sd-tags-hash')"))
        check_story_modes(ctx, theme)
        close_popover(ctx)
        if "set" in options:
            for pair in options["set"]:
                pref, value = pair.split(":")
                ctx.evaluate(f"NEWSBLUR.assets.preference('{pref}', '{value}')")
            ctx.evaluate("NEWSBLUR.reader.apply_story_styling()")
            # The clicks above may have left no story open; the audit needs one with tags and an author.
            ctx.evaluate("(() => { NEWSBLUR.StoryOptionsPopover.prototype.update_single_story(0); var s = NEWSBLUR.assets.stories.find(function (s) { return (s.get('story_tags') || []).length && s.get('story_authors'); }) || NEWSBLUR.assets.stories.at(0); NEWSBLUR.assets.stories.each(function (o) { o.set('selected', false); }); s.set('selected', true); })()")
            ctx.wait(2500)
            shot(ctx, "reader-set" + suffix)
    ctx.check_no_page_errors()
