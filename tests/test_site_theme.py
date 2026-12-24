"""The home page's drawn sections and the colour schemes behind them."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import atlas_home  # noqa: E402
import atlas_map  # noqa: E402
from atlas_core import Catalogue, slug  # noqa: E402
from atlas_markup import view_path  # noqa: E402

# Text colour, ground.
PAIRS = [("sky-ink", "sky"), ("sky-muted", "sky"), ("ink", "bg"), ("ink-2", "bg"), ("muted", "bg"), ("muted", "panel"),
         ("ink", "panel-2"), ("ink", "accent-soft"), ("ink-2", "accent-soft"), ("accent", "bg"), ("accent", "panel"),
         ("accent-ink", "accent"), ("accent-ink", "accent-strong"), ("good", "panel"), ("warn", "panel"),
         ("cool", "panel"), ("fail", "bg"), ("band-ink", "band"), ("sand-ink", "sand"), ("sand-muted", "sand"),
         ("foot-ink", "foot"), ("foot-strong", "foot"), ("screen-ink", "screen"), ("screen-pick-ink", "screen-pick"),
         ("sea-ink", "sea")]


def luminance(colour):
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels]
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + .05) / (low + .05)


class SiteTheme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue(ROOT)
        css = (ROOT / "docs/assets/themes.css").read_text(encoding="utf-8")
        blocks = re.findall(r'^:root(?:\[data-(?:scheme|theme)="(\w+)"\])? \{(.*?)^\}', css, re.M | re.S)
        cls.schemes = {name or "chart": dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", body)) for name, body in blocks}

    def test_every_scheme_sets_every_colour_and_stays_readable(self):
        self.assertEqual(set(self.schemes), {"chart", "studio", "tan", "green", "dark"})
        for name, colours in self.schemes.items():
            self.assertEqual(set(colours), set(self.schemes["chart"]), name)
            for text, ground in PAIRS:
                with self.subTest(scheme=name, text=text, ground=ground):
                    self.assertGreaterEqual(contrast(colours[text], colours[ground]), 4.5)

    def test_site_colours_are_only_set_in_the_theme_file(self):
        template = (ROOT / "overrides/main.html").read_text(encoding="utf-8")
        for scheme in set(self.schemes) - {"dark"}:
            self.assertIn(f"'{scheme}': [", template)
        styles = (ROOT / "docs/assets/atlas.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-f]{6}\b", styles), [])

    def test_every_camera_page_is_on_the_map_once_without_overlapping(self):
        cameras = {slug(row["id"]): row for row in self.catalogue.of_type("camera")}
        page = atlas_home.camera_map(self.catalogue)
        for name in cameras:
            self.assertEqual(page.count(f'href="views/cameras/{name}/"'), 1, name)
        generations = atlas_map.generations((ROOT / "docs/truepic-generations.md").read_text(encoding="utf-8"))
        more = dict(generations, **{"new-a": "TruePic VII", "new-b": "TruePic VI", "new-c": "TruePic VIII"})
        for group in (generations, more):
            pins, names, height = atlas_map.layout(group)
            places = list(pins.items())
            self.assertTrue(all(0 < y < height for _, y in [*pins.values(), *names.values()]))
            for i, (name, place) in enumerate(places):
                for other, spot in places[i + 1:]:
                    self.assertFalse(atlas_map.clashes(place, spot), (name, other))

    def test_home_links_and_pictures_exist(self):
        pages = {view_path(row) for row in self.catalogue.records.values()}
        html = "".join(render(self.catalogue, "docs/index.md") for render in atlas_home.BLOCKS.values())
        for href in re.findall(r'href="(views/[^"#]+)', html):
            self.assertIn(href.rstrip("/") + ".md", pages)
        for path in re.findall(r'(?:src|srcset)="(assets/[^"]+)', html):
            self.assertTrue((ROOT / "docs" / path).is_file(), path)

    def test_drawn_screens_say_they_are_drawn(self):
        for screen, project, _, release, note in atlas_home.screens(self.catalogue):
            if "menu-screen" in screen:
                self.assertFalse(project.get("images"))
                self.assertIsNotNone(release)
                self.assertIn("Not a screenshot", note)
            else:
                self.assertIn(project["images"][0]["credit"].split(";")[0], note)


if __name__ == "__main__":
    unittest.main()
