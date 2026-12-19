"""
signup_intent.py: a new account's first load opens what it signed up for
(media/js/newsblur/reader/reader_signup_intent.js), at desktop width and on a phone.

It needs three local accounts, made once in the web container (never samuel):

    from django.contrib.auth.models import User
    for name in ["intent_new", "intent_sites", "intent_plain"]:
        User.objects.get_or_create(username=name, defaults={"email": name + "@example.com"})

intent_sites also follows a few local feeds with stories and has has_setup_feeds set. intent_new
and intent_plain follow nothing. Before each case the scenario sets the account's preferences over
/profile/set_preference (signup_intent, and has_setup_feeds false for intent_new), so every run
starts the same. intent_plain never gets a signup_intent.

Runs as intent_new whatever --user says. Shots are signup_intent-<case>.png.
"""

from harness import BASE_URL, IPHONE_UA
from scenarios.desktop import VIEWPORT  # noqa: F401

NOTE = ".NB-growth-prompt-welcome"
INTRO_OPEN = "!!(NEWSBLUR.intro && NEWSBLUR.intro.flags.open && $('.NB-modal-intro:visible').length)"


def sign_in(page, user, prefs=None):
    """Signs in on a page that doesn't run the reader, then saves the account's preferences, so
    the next reader load is the one under test."""
    page.goto(f"{BASE_URL}/reader/dev/autologin/{user}/?next=/reader/feeds", wait_until="load", timeout=90000)
    if prefs:
        response = page.request.post(f"{BASE_URL}/profile/set_preference", form=prefs)
        assert response.ok, response.status


def load_reader(ctx, path="/"):
    ctx.page.goto(f"{BASE_URL}{path}", wait_until="load", timeout=90000)
    ctx.page.wait_for_function(
        "window.NEWSBLUR && NEWSBLUR.reader && NEWSBLUR.assets && NEWSBLUR.assets.feed_list_subscriptions",
        timeout=60000,
    )


def wait_for(ctx, js, timeout=15000):
    try:
        ctx.page.wait_for_function(js, timeout=timeout)
        return True
    except Exception:
        return False


def note(ctx):
    return ctx.evaluate(
        f"""(() => {{
        var $note = $('{NOTE}:visible');
        if (!$note.length) return null;
        var r = $note[0].getBoundingClientRect();
        return {{
            title: $note.find('.NB-growth-prompt-title').text(),
            body: $note.find('.NB-growth-prompt-body').text(),
            cta: $note.find('.NB-growth-prompt-cta').text(),
            sites_first: $note.hasClass('NB-growth-prompt-welcome-sites-first'),
            box: {{x: r.left, y: r.top, width: r.width, height: r.height}}
        }};
    }})()"""
    )


def saved_intent(ctx):
    """The signup_intent the server rendered into this page (templates/base.html)."""
    return ctx.evaluate("NEWSBLUR.Preferences.signup_intent")


def on_top(ctx, selector):
    """The element at the center of `selector` belongs to it, so nothing covers it."""
    return ctx.evaluate(
        f"""(() => {{
        var el = document.querySelector('{selector}');
        if (!el) return false;
        var r = el.getBoundingClientRect();
        var hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return !!hit && el.contains(hit);
    }})()"""
    )


def run(ctx):
    page = ctx.page
    new_account = {"has_setup_feeds": "false", "intro_page": ""}

    # Web Feeds on a new account: the Web Feed tab opens with the note and the intro waits.
    sign_in(page, "intent_new", dict(new_account, signup_intent="web_feeds"))
    load_reader(ctx)
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(2500)
    shown = note(ctx)
    ctx.check("web_feeds: the note shows", shown and shown["title"] == "Start with Web Feeds", shown)
    ctx.check(
        "web_feeds: its button continues setting up", shown and shown["cta"] == "Continue setting up", shown
    )
    ctx.check(
        "web_feeds: the Web Feed tab is open",
        ctx.evaluate(
            "NEWSBLUR.reader.active_feed == 'add-site' && NEWSBLUR.reader.add_site_view.active_tab == 'web-feed'"
        ),
    )
    ctx.check("web_feeds: the intro waits while the note is up", not ctx.evaluate(INTRO_OPEN))
    ctx.check(
        "web_feeds: the preference is cleared",
        ctx.evaluate("NEWSBLUR.assets.preference('signup_intent')") == "",
    )
    ctx.shot("web-feeds-light")
    page.locator(f"{NOTE} .NB-growth-prompt-cta").click()
    ctx.check("web_feeds: Continue setting up opens the intro", wait_for(ctx, INTRO_OPEN))
    ctx.check("web_feeds: the note is gone", wait_for(ctx, f"!$('{NOTE}').length", 3000))
    load_reader(ctx)
    ctx.check("web_feeds: the intro opens on the next load", wait_for(ctx, INTRO_OPEN))
    ctx.check("web_feeds: the server kept the cleared preference", saved_intent(ctx) == "", saved_intent(ctx))
    ctx.check("web_feeds: no note on the next load", not note(ctx))

    # Email Newsletters: the dialog opens with the note above it. Tab reaches the note from the
    # dialog, Escape closes only the note, and the intro waits for the next load.
    sign_in(page, "intent_new", dict(new_account, signup_intent="newsletters"))
    load_reader(ctx)
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(1500)
    shown = note(ctx)
    ctx.check(
        "newsletters: the note shows", shown and shown["title"] == "Start with Email Newsletters", shown
    )
    ctx.check(
        "newsletters: the dialog is open", ctx.evaluate("$('.NB-modal-newsletters:visible').length == 1")
    )
    ctx.check(
        "newsletters: the note is above the dialog's overlay", on_top(ctx, f"{NOTE} .NB-growth-prompt-cta")
    )
    ctx.check(
        "newsletters: the dialog's address stays uncovered",
        on_top(ctx, ".NB-modal-newsletters .NB-newsletters-email"),
    )
    ctx.shot("newsletters-light")
    for theme in ["dark", "gray", "sepia"]:
        ctx.evaluate(f"(() => {{ NEWSBLUR.Preferences.theme = '{theme}'; NEWSBLUR.reader.load_theme(); }})()")
        ctx.wait(1200)
        ctx.shot(f"newsletters-{theme}")
    ctx.evaluate("(() => { NEWSBLUR.Preferences.theme = 'light'; NEWSBLUR.reader.load_theme(); })()")
    ctx.wait(800)
    reached = False
    for _ in range(12):
        page.keyboard.press("Tab")
        if ctx.evaluate(f"!!$(document.activeElement).closest('{NOTE}').length"):
            reached = True
            break
    ctx.check("newsletters: Tab reaches the note from the dialog", reached)
    page.keyboard.press("Escape")
    ctx.check("newsletters: Escape closes the note", wait_for(ctx, f"!$('{NOTE}').length", 3000))
    ctx.wait(1000)
    ctx.check(
        "newsletters: Escape left the dialog open",
        ctx.evaluate("$('.NB-modal-newsletters:visible').length == 1"),
    )
    ctx.evaluate("$.modal.close()")
    ctx.wait(2500)
    ctx.check(
        "newsletters: the intro waits for the next load after the note's ×", not ctx.evaluate(INTRO_OPEN)
    )

    # Intelligence Training needs stories: with no sites the note asks for sites, the intro opens,
    # and the preference stays for a later load.
    sign_in(page, "intent_new", dict(new_account, signup_intent="training"))
    load_reader(ctx)
    ctx.check("training, no sites: the intro opens", wait_for(ctx, INTRO_OPEN))
    ctx.wait(1000)
    shown = note(ctx)
    ctx.check(
        "training, no sites: the note asks for sites first",
        shown
        and shown["sites_first"]
        and shown["title"] == "Start with Intelligence Training"
        and not shown["cta"],
        shown,
    )
    ctx.check(
        "training, no sites: the trainer stays closed", not ctx.evaluate("$('.NB-modal-trainer').length")
    )
    ctx.shot("training-sites-first")
    load_reader(ctx)
    ctx.check(
        "training, no sites: the server kept the preference",
        saved_intent(ctx) == "training",
        saved_intent(ctx),
    )

    # With sites, the trainer opens with the note, and an account that is set up gets Got it.
    sign_in(page, "intent_sites", {"signup_intent": "training"})
    load_reader(ctx)
    ctx.check(
        "training, with sites: the trainer opens", wait_for(ctx, "$('.NB-modal-trainer:visible').length")
    )
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(1500)
    shown = note(ctx)
    ctx.check(
        "training, with sites: the note shows with Got it",
        shown and shown["title"] == "Start with Intelligence Training" and shown["cta"] == "Got it",
        shown,
    )
    ctx.check(
        "training, with sites: the trainer's main button stays uncovered",
        on_top(ctx, ".NB-modal-trainer .NB-modal-submit-begin"),
    )
    ctx.shot("training-with-sites")
    page.locator(f"{NOTE} .NB-growth-prompt-cta").click()
    ctx.check("training, with sites: Got it closes the note", wait_for(ctx, f"!$('{NOTE}').length", 3000))
    ctx.check(
        "training, with sites: the trainer stays open",
        ctx.evaluate("$('.NB-modal-trainer:visible').length == 1"),
    )
    load_reader(ctx)
    ctx.check(
        "training, with sites: the server cleared the preference", saved_intent(ctx) == "", saved_intent(ctx)
    )
    ctx.wait(3000)
    ctx.check(
        "training, with sites: no note or trainer on the next load",
        not note(ctx) and not ctx.evaluate("$('.NB-modal-trainer').length"),
    )

    # A story feature on an account with sites: All Site Stories opens and the note names the
    # story list's options menu by its label.
    sign_in(page, "intent_sites", {"signup_intent": "archive"})
    load_reader(ctx)
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(1500)
    shown = note(ctx)
    label = ctx.evaluate("$('.NB-feedbar-options:visible').first().text().replace(/\\s+/g, ' ').trim()")
    ctx.check("archive: All Site Stories opens", ctx.evaluate("NEWSBLUR.reader.active_feed == 'river:'"))
    ctx.check(
        "archive: the note names the options menu", shown and label and label in shown["body"], (label, shown)
    )
    ctx.shot("archive")

    # An intent the reader doesn't know: nothing shows, the intro opens as before, the value goes.
    sign_in(page, "intent_new", dict(new_account, signup_intent="nonsense"))
    load_reader(ctx)
    ctx.check("nonsense: the intro opens", wait_for(ctx, INTRO_OPEN))
    ctx.wait(1500)
    ctx.check("nonsense: no note", not note(ctx))
    ctx.check(
        "nonsense: the value is cleared", ctx.evaluate("NEWSBLUR.assets.preference('signup_intent')") == ""
    )
    load_reader(ctx)
    ctx.check("nonsense: the server kept it cleared", saved_intent(ctx) == "", saved_intent(ctx))

    # No signup_intent at all: the first load is what it always was.
    sign_in(page, "intent_plain", {"has_setup_feeds": "false"})
    load_reader(ctx)
    ctx.check("no intent: the intro opens", wait_for(ctx, INTRO_OPEN))
    ctx.wait(1500)
    ctx.check("no intent: no note", not note(ctx))

    # The ?test=intent_<name> knob runs an intent without reading or clearing the preference.
    sign_in(page, "intent_sites", {"signup_intent": "training"})
    load_reader(ctx, "/?test=intent_reorganize")
    ctx.check("knob: Reorganize with AI opens", wait_for(ctx, "$('.NB-modal-organizer:visible').length"))
    wait_for(ctx, f"$('{NOTE}:visible').length")
    shown = note(ctx)
    ctx.check(
        "knob: the note names Reorganize with AI",
        shown and shown["title"] == "Start with Reorganize with AI",
        shown,
    )
    ctx.check(
        "knob: the trainer the preference asks for stays closed",
        not ctx.evaluate("$('.NB-modal-trainer').length"),
    )
    ctx.check(
        "knob: the preference is untouched",
        ctx.evaluate("NEWSBLUR.assets.preference('signup_intent')") == "training",
    )
    ctx.wait(1000)
    ctx.check("knob: Propose changes stays uncovered", on_top(ctx, ".NB-organizer-ai-propose"))
    ctx.shot("knob-reorganize")

    load_reader(ctx, "/?test=intent_integrations")
    ctx.check(
        "knob: Integrations opens the Goodies dialog's apps",
        wait_for(ctx, "$('.NB-modal-goodies:visible').length"),
    )
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(1000)
    shown = note(ctx)
    ctx.check(
        "knob: the note names Integrations", shown and shown["title"] == "Start with Integrations", shown
    )
    ctx.shot("knob-integrations")

    load_reader(ctx, "/?test=intent_mcp")
    ctx.check(
        "knob: MCP Server opens Features & Tips on its page",
        wait_for(
            ctx, "$('.NB-modal-features:visible').length && $('.NB-features-rail-item-mcp.NB-active').length"
        ),
    )
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(1000)
    shown = note(ctx)
    ctx.check(
        "knob: the note names the MCP Server", shown and shown["title"] == "Start with MCP Server", shown
    )
    ctx.shot("knob-mcp")

    load_reader(ctx, "/?test=intent_briefing")
    ctx.check(
        "knob: Daily Briefing opens", wait_for(ctx, "NEWSBLUR.reader.active_feed == 'river:daily-briefing'")
    )
    wait_for(ctx, f"$('{NOTE}:visible').length")
    ctx.wait(2500)
    shown = note(ctx)
    ctx.check(
        "knob: the note names Daily Briefing", shown and shown["title"] == "Start with Daily Briefing", shown
    )
    ctx.shot("knob-briefing")
    sign_in(page, "intent_sites", {"signup_intent": ""})

    # Plans: the premium dialog with no note, and the intro once it closes.
    sign_in(page, "intent_new", dict(new_account, signup_intent="premium_archive"))
    load_reader(ctx)
    ctx.check(
        "premium_archive: the premium dialog opens",
        wait_for(ctx, "$('.NB-modal-premium-upgrade:visible').length"),
    )
    ctx.wait(1500)
    ctx.check("premium_archive: no note", not note(ctx))
    ctx.check("premium_archive: the intro waits", not ctx.evaluate(INTRO_OPEN))
    ctx.evaluate("$.modal.close()")
    ctx.check("premium_archive: the intro opens once the dialog closes", wait_for(ctx, INTRO_OPEN))

    # Import: the intro opens on its upload page, with no note.
    sign_in(page, "intent_new", dict(new_account, signup_intent="import"))
    load_reader(ctx)
    ctx.check(
        "import: the intro opens on its upload page",
        wait_for(ctx, INTRO_OPEN + " && NEWSBLUR.intro.page_number == 2"),
    )
    ctx.wait(1500)
    ctx.check("import: no note", not note(ctx))
    ctx.check(
        "import: the preference is cleared", ctx.evaluate("NEWSBLUR.assets.preference('signup_intent')") == ""
    )
    ctx.check_no_page_errors()

    # A phone: the note sits over the Web Feed tab without filling the screen, and the phone
    # layout keeps working under it.
    sign_in(page, "intent_new", dict(new_account, signup_intent="web_feeds"))
    phone_context = page.context.browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=2,
        is_mobile=True,
        has_touch=True,
        user_agent=IPHONE_UA,
        locale="en-US",
        ignore_https_errors=True,
    )
    phone_context.add_cookies(page.context.cookies())
    phone = phone_context.new_page()
    phone_errors = []
    phone.on("pageerror", lambda error: phone_errors.append(str(error)))
    phone.goto(f"{BASE_URL}/", wait_until="load", timeout=90000)
    phone.wait_for_function(
        "window.NEWSBLUR && NEWSBLUR.assets && NEWSBLUR.assets.feed_list_subscriptions", timeout=60000
    )
    try:
        phone.wait_for_function(f"$('{NOTE}:visible').length", timeout=15000)
    except Exception:
        pass
    phone.wait_for_timeout(2500)
    box = phone.evaluate(
        f"""(() => {{
        var el = document.querySelector('{NOTE}');
        if (!el) return null;
        var r = el.getBoundingClientRect();
        return {{left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height,
                 mobile: !!(NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active()),
                 add_site: NEWSBLUR.reader.active_feed == 'add-site',
                 intro: !!$('.NB-modal-intro:visible').length}};
    }})()"""
    )
    phone.screenshot(path=str(ctx.out / f"{ctx.scenario}-phone.png"))
    ctx.check("phone: the note shows in the phone layout", box and box["mobile"], box)
    ctx.check(
        "phone: the note fits the width and leaves most of the screen",
        box and box["left"] >= 0 and box["right"] <= 390 and box["height"] < 844 * 0.6,
        box,
    )
    ctx.check("phone: the Web Feed tab is open under it", box and box["add_site"], box)
    ctx.check("phone: the intro waits", box and not box["intro"], box)
    ctx.check("phone: no page errors", not phone_errors, phone_errors[:3])
    phone_context.close()
