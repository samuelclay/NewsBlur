"""Search titles, descriptions and questions for NewsBlur's public pages (apps/static/manual_copy.py).

Keyed by url name and read by apps/static/manual.py. A page's title and description become its <title>,
meta description and sharing tags. Its questions render as the visible Questions section and as FAQPage
structured data from the same pairs, so the two cannot drift apart. Answers are plain text.
`image` is a path under media/img for the sharing card.
"""

from django.utils.translation import gettext_lazy as _

COPY = {
    "feature-web-feeds": {
        "title": _("Turn Any Website Into an RSS Feed | NewsBlur Web Feeds"),
        "description": _(
            "Follow any website, even ones that don't publish an RSS feed. NewsBlur reads the page, finds "
            "the stories on it and checks back for new ones."
        ),
        "image": "features/web-feeds.png",
        "faq": (
            (
                _("What sites can I follow with Web Feeds?"),
                _(
                    "Any public web page with a list of items that changes over time: company blogs without RSS, "
                    "changelogs, job boards, government announcements, event listings and product pages."
                ),
            ),
            (
                _("How does NewsBlur turn a web page into an RSS feed?"),
                _(
                    "NewsBlur fetches the page, strips out navigation and boilerplate, and analyzes the HTML. It "
                    "typically finds 3 to 5 story patterns, each with a label, a description and three sample "
                    "stories, so you can pick the one that matches what you want to follow."
                ),
            ),
            (
                _("What if none of the story patterns are right?"),
                _(
                    "Describe a story you are looking for, or type a story title you see on the page, then click "
                    "Re-analyze. NewsBlur analyzes the page again with your hint and reorders the patterns."
                ),
            ),
            (
                _("How often are Web Feeds checked?"),
                _(
                    "On the same schedule as regular feeds. Premium Archive gets fast polling, and Premium Pro "
                    "fetches every feed in your account every 5 to 15 minutes."
                ),
            ),
            (
                _("What happens when the website changes its layout?"),
                _(
                    "After 3 consecutive failed checks, NewsBlur flags the feed as needing re-analysis and shows "
                    "a feed exception indicator. Re-analyze the page with one click to generate new extraction rules."
                ),
            ),
            (
                _("What plan do I need for Web Feeds?"),
                _(
                    "Web Feeds require a Premium Archive ($99 a year) or Premium Pro ($29 a month) subscription."
                ),
            ),
        ),
    },
}
