"""
static_pages_phone.py: no public page on the manual layout (templates/static/manual_base.xhtml,
media/css/pages/manual.css) scrolls sideways on a phone.

Signed out, it reads the page list from the sidebar of /features, which lists every page in
apps/static/manual.py, adds the homepage their sign-up buttons lead to, then loads each one at 320
pixels wide (the first iPhone SE, the narrowest phone still in use) and at 375 (the later iPhone
SE). A page passes when its document is no wider than the screen and nothing on it reaches past
the screen's right edge, except inside a box that scrolls sideways on its own, such as a wide
table or a command. The second half matters because a page that clips what sticks out no longer
scrolls, but the reader can't reach the part that was cut off. A page that fails names the
elements sticking out, which is usually a long address or command that doesn't wrap.

One shot is kept for each failing page: static_pages_phone-<width>-<page>.png, scrolled to the
first element that sticks out.
"""

from harness import BASE_URL

WIDTHS = [320, 375]
HEIGHT = 667

# static_pages_phone.py: the elements whose right edge passes the screen's. An element inside a box
# that scrolls sideways on its own and fits the screen (a wide table in its scroller) can be reached,
# so it is skipped, and so is an element whose child sticks out as far, to name the innermost one.
# Text is checked on its own too: the comma after a long <code> address can't wrap away from it and
# sticks out of a paragraph whose box fits, which only the document's width would otherwise show.
OFFENDERS_JS = """
(width) => {
    function inside_scroller(el) {
        for (var node = el.parentElement; node && node !== document.body; node = node.parentElement) {
            var overflow_x = getComputedStyle(node).overflowX;
            var scrolls = overflow_x === 'auto' || overflow_x === 'scroll';
            if (scrolls && node.getBoundingClientRect().right <= width + 0.5) return true;
        }
        return false;
    }
    var found = [];
    document.querySelectorAll('body *').forEach(function (el) {
        var rect = el.getBoundingClientRect();
        if (!rect.width || rect.right <= width + 0.5 || inside_scroller(el)) return;
        var child_sticks_out = Array.from(el.children).some(function (child) {
            return child.getBoundingClientRect().right >= rect.right - 0.5;
        });
        if (child_sticks_out) return;
        found.push({
            tag: el.tagName.toLowerCase(),
            cls: (el.className && el.className.baseVal === undefined ? el.className : '').toString().slice(0, 60),
            text: (el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 60),
            over: Math.round(rect.right - width),
            top: Math.round(rect.top + window.scrollY),
        });
    });
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (var text = walker.nextNode(); text; text = walker.nextNode()) {
        if (!text.textContent.trim()) continue;
        var range = document.createRange();
        range.selectNodeContents(text);
        var rect = range.getBoundingClientRect();
        if (!rect.width || rect.right <= width + 0.5 || inside_scroller(text)) continue;
        var parent = text.parentElement;
        if (parent.getBoundingClientRect().right >= rect.right - 0.5) continue;
        found.push({
            tag: 'text in ' + parent.tagName.toLowerCase(),
            cls: (parent.className && parent.className.baseVal === undefined ? parent.className : '').toString().slice(0, 60),
            text: text.textContent.trim().replace(/\\s+/g, ' ').slice(0, 60),
            over: Math.round(rect.right - width),
            top: Math.round(rect.top + window.scrollY),
        });
    }
    return found.slice(0, 6);
}
"""


def page_paths(ctx):
    ctx.page.goto(f"{BASE_URL}/features", wait_until="load", timeout=90000)
    paths = ctx.page.evaluate(
        "Array.from(document.querySelectorAll('.NB-manual-side a[href^=\"/\"]')).map(function (a) {"
        " return a.getAttribute('href'); })"
    )
    return list(dict.fromkeys(["/"] + paths))


def run(ctx):
    paths = page_paths(ctx)
    ctx.check("the sidebar lists the public pages", len(paths) >= 40, len(paths))

    for width in WIDTHS:
        ctx.page.set_viewport_size({"width": width, "height": HEIGHT})
        wide = []
        for path in paths:
            ctx.page.goto(f"{BASE_URL}{path}", wait_until="load", timeout=90000)
            ctx.wait(250)
            document_width = ctx.page.evaluate("document.documentElement.scrollWidth")
            offenders = ctx.page.evaluate(OFFENDERS_JS, width)
            if document_width <= width and not offenders:
                continue
            wide.append((path, document_width, offenders))
            if offenders:
                ctx.page.evaluate(f"window.scrollTo(0, {max(offenders[0]['top'] - 200, 0)})")
                ctx.wait(200)
            ctx.shot(f"{width}-{path.strip('/').replace('/', '_') or 'home'}")

        for path, document_width, offenders in wide:
            named = "; ".join(f"<{o['tag']}> {o['cls']} +{o['over']}px \"{o['text']}\"" for o in offenders)
            print(f"WIDE {width}px {path}: document is {document_width}px  [{named}]")
        ctx.check(
            f"no page scrolls sideways or reaches past the screen at {width}px",
            not wide,
            ", ".join(f"{path} ({document_width}px)" for path, document_width, _ in wide),
        )
    ctx.check_no_page_errors()
