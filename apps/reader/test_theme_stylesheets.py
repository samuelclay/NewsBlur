"""Tests for where the Gray and Warm theme stylesheets sit in the CSS bundle."""

import re

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase
from pipeline.packager import Packager


class Test_ThemeStylesheetOrder(SimpleTestCase):
    def test_gray_and_warm_load_after_every_stylesheet_they_answer(self):
        # test_theme_stylesheets.py: graymode.css and sepiamode.css restate dark and light rules at
        # those rules' own specificity, so they only win by coming later. A stylesheet listed after
        # them in newsblur_web/assets.yml would keep its light or slate colors in Gray and Warm.
        stylesheets = [path.rsplit("/", 1)[-1] for path in Packager().package_for("css", "common").paths]

        self.assertEqual(stylesheets[-2:], ["graymode.css", "sepiamode.css"])


class Test_BundledStylesheetBraces(SimpleTestCase):
    def test_every_bundled_stylesheet_closes_the_rules_it_opens(self):
        # test_theme_stylesheets.py: production serves each bundle in newsblur_web/assets.yml as one
        # minified file, so a rule left open at the end of one stylesheet nests every stylesheet
        # after it inside that rule's selector. A brace lost from css/reader/darkmode.css in a merge
        # did that to graymode.css and sepiamode.css, and Gray and Warm looked like Dark and Light
        # (forum #13976). Development serves the files one by one, so it only shows in production.
        comments_and_strings = re.compile(r"/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
        unbalanced = {}
        for bundle in settings.PIPELINE["STYLESHEETS"]:
            for path in Packager().package_for("css", bundle).paths:
                with open(finders.find(path), encoding="utf-8") as stylesheet:
                    css = comments_and_strings.sub("", stylesheet.read())
                if css.count("{") != css.count("}"):
                    unbalanced[path] = (css.count("{"), css.count("}"))

        self.assertEqual(unbalanced, {})
