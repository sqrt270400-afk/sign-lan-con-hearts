"""Static UI contract guards: catch copy, navigation and accessibility regressions without a browser."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")


class UiContract(unittest.TestCase):
    def test_ids_are_unique(self):
        ids = re.findall(r'\bid="([^"]+)"', HTML)
        self.assertEqual([i for i in set(ids) if ids.count(i) > 1], [])

    def test_every_view_has_nav_item(self):
        views = set(re.findall(r'<section class="view-section[^"]*" id="view-([^"]+)"', HTML))
        navs = set(re.findall(r'class="nav-item[^"]*" data-view="([^"]+)"', HTML))
        self.assertEqual(views, navs)

    def test_every_range_input_is_named(self):
        for tag in re.findall(r"<input[^>]*type=\"range\"[^>]*>", HTML):
            self.assertIn("aria-label=", tag)

    def test_heading_copy_has_no_repeated_suffix(self):
        for heading in re.findall(r"<h1[^>]*>(.*?)</h1>", HTML):
            self.assertNotRegex(heading, r"([\u4e00-\u9fff]{2,6})\1$")

    def test_head_metadata_present(self):
        self.assertIn('name="description"', HTML)
        self.assertIn('rel="icon"', HTML)

    def test_theme_tokens_used_for_display(self):
        self.assertIn("--font-display", CSS)
        self.assertIn("Noto Serif SC", CSS)


if __name__ == "__main__":
    unittest.main()
