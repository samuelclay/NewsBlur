"""
welcome_page.py: screenshots of the signed-out welcome page (templates/reader/welcome.xhtml,
media/css/pages/welcome.css) at desktop width, in the light and dark themes.

Shots are welcome-<theme>.png (the hero) and welcome-<theme>-platforms.png (the platform rows) and
welcome-<theme>-pricing.png.
"""

from harness import BASE_URL
from scenarios.appearance_menus import VIEWPORT  # noqa: F401


def run(ctx):
    for theme in ["light", "dark"]:
        ctx.page.emulate_media(color_scheme=theme)
        ctx.page.goto(f"{BASE_URL}/welcome", wait_until="load", timeout=90000)
        ctx.wait(2500)
        ctx.page.evaluate(f"document.body.classList.toggle('NB-dark', {str(theme == 'dark').lower()})")
        ctx.wait(500)
        ctx.page.screenshot(path=str(ctx.out / f"welcome-{theme}.png"))
        ctx.page.evaluate("document.querySelector('.NB-welcome-platforms').scrollIntoView()")
        ctx.wait(1200)
        ctx.page.screenshot(path=str(ctx.out / f"welcome-{theme}-platforms.png"))
        ctx.page.evaluate("document.querySelector('.NB-welcome-pricing').scrollIntoView()")
        ctx.wait(1200)
        ctx.page.screenshot(path=str(ctx.out / f"welcome-{theme}-pricing.png"))
        logo = ctx.page.evaluate(
            "Array.from(document.querySelectorAll('.NB-welcome-header-logo img')).filter(function (i) { return i.offsetWidth; }).map(function (i) { return i.className + ':' + i.naturalWidth; })"
        )
        ctx.check(f"one logo is shown in {theme} and it loaded", len(logo) == 1 and theme in logo[0] and not logo[0].endswith(":0"), str(logo))
    ctx.check_no_page_errors()
