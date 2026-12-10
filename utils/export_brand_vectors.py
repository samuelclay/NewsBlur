"""Regenerate Window Light SVG variants from media/img/brand/horizontal-light.svg."""

from copy import deepcopy
from pathlib import Path
from shutil import copyfile

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "media/img/brand"
SVG = "{http://www.w3.org/2000/svg}"


def write(svg, name):
    (BRAND / name).write_bytes(etree.tostring(svg, pretty_print=True, encoding="UTF-8"))


def export():
    horizontal = etree.parse(str(BRAND / "horizontal-light.svg")).getroot()
    letters = horizontal.find(".//*[@id='wordmark']")
    badge_letters = deepcopy(letters)
    letters.set("fill", "#F3E8CC")
    write(horizontal, "horizontal-dark.svg")

    horizontal.remove(letters)
    horizontal.set("width", "100")
    horizontal.set("viewBox", "0 0 100 100")
    write(horizontal, "mark.svg")

    badge_letters.set("transform", "translate(33.25 46.41) scale(.102)")
    horizontal.append(badge_letters)
    write(horizontal, "badge-with-type.svg")
    horizontal.remove(badge_letters)

    field = horizontal.find(SVG + "circle")
    field.tag = SVG + "rect"
    for key in ("cx", "cy", "r"):
        del field.attrib[key]
    field.set("width", "100")
    field.set("height", "100")
    write(horizontal, "square-light.svg")

    # Sunrise Gold dark colors follow the original launcher field, rays and folds.
    palettes = {
        "nbsunb": ["#805922", "#664115", "#3E240B", "#2E1B0A", "#18100A"],
        "nbsunr": ["#F8C457", "#F1B345", "#EAA233"],
        "nbsunf": ["#BC913F", "#A36F23"],
    }
    for gradient_id, colors in palettes.items():
        stops = horizontal.find(f".//*[@id='{gradient_id}']").findall(SVG + "stop")
        if len(stops) != len(colors):
            raise ValueError(f"Update the dark palette for {gradient_id}")
        for stop, color in zip(stops, colors):
            stop.set("stop-color", color)
    write(horizontal, "square-dark.svg")

    images = ROOT / "clients/ios/NewsBlur/Images.xcassets"
    for name, art in (
        ("BrandMark", "mark"),
        ("BrandBadge", "badge-with-type"),
        ("BrandWordmark", "horizontal-dark"),
    ):
        copyfile(BRAND / f"{art}.svg", images / f"{name}.imageset" / f"{name}.svg")

    for art, destination in (
        ("mark", "blog/assets/window-light.svg"),
        ("mark", "media/img/favicon.svg"),
        ("badge-with-type", "media/img/logo.svg"),
        ("badge-with-type", "media/img/logo_newsblur.svg"),
        ("monochrome", "media/img/favicon_monochrome.svg"),
        ("monochrome", "media/img/logo_monochrome.svg"),
    ):
        copyfile(BRAND / f"{art}.svg", ROOT / destination)


if __name__ == "__main__":
    export()
