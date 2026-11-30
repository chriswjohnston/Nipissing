"""
Checks for stamp_chrome.py, which writes the shared header and footer into
every page. Run: python -m unittest discover tests
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import stamp_chrome  # noqa: E402

PAGE = ("<body>\n<!-- chrome:header nav=laws -->\nold\n<!-- /chrome:header -->\n"
        "<main>x</main>\n<!-- chrome:footer -->\nold\n<!-- /chrome:footer -->\n</body>")


class Chrome(unittest.TestCase):
    def test_marks_only_the_named_link_as_current(self):
        out = stamp_chrome.stamp(PAGE)
        self.assertEqual(out.count('aria-current="page"'), 1)
        self.assertRegex(out, r'data-nav="laws" aria-current="page"')

    def test_page_without_nav_marks_nothing(self):
        out = stamp_chrome.stamp(PAGE.replace(" nav=laws", ""))
        self.assertNotIn("aria-current", out)

    def test_idempotent_and_keeps_page_content(self):
        once = stamp_chrome.stamp(PAGE)
        self.assertEqual(stamp_chrome.stamp(once), once)
        self.assertIn("<main>x</main>", once)

    def test_unknown_nav_is_an_error(self):
        with self.assertRaises(SystemExit):
            stamp_chrome.stamp(PAGE.replace("nav=laws", "nav=nope"))

    def test_every_page_is_current(self):
        for page in sorted(ROOT.glob("*.html")):
            text = page.read_text(encoding="utf-8")
            self.assertEqual(stamp_chrome.stamp(text), text, page.name)


if __name__ == "__main__":
    unittest.main()
