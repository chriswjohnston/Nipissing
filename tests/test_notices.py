"""
Checks for update_notices.py, which keeps every notice from the Township's
news page. Run: python -m unittest discover tests

No network: posts are built by hand in the shape of the WordPress REST API.
"""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_notices as un  # noqa: E402


def post(id_=1, slug="road-closure", title="Road closure", date="2026-11-01T09:00:00",
         modified="2026-11-01T09:00:00", content="<p>Hart Road is closed.</p>", image=None):
    extra = {"wp:featuredmedia": [image]} if image else {}
    return {"id": id_, "slug": slug, "link": f"https://nipissingtownship.com/{slug}/", "date": date,
            "modified": modified, "title": {"rendered": title}, "content": {"rendered": content},
            "_embedded": {"author": [{"name": "Clerk"}],
                          "wp:term": [[{"taxonomy": "category", "name": "Notices"}]], **extra}}


def rec(**kw):
    return un.to_record(post(**kw))


def merged(stored, *posts):
    stats = un.merge(stored, [un.to_record(p) for p in posts])
    return stats


class Cleaning(unittest.TestCase):
    def test_title_entities_are_decoded(self):
        self.assertEqual(rec(title="Hart Road &#8211; Half-Load &amp; Closure")["title"],
                         "Hart Road – Half-Load & Closure")

    def test_scripts_styles_and_handlers_are_removed(self):
        html = ('<p onclick="x()" style="color:red">Hello <a href="/doc.pdf" target="_blank">doc</a></p>'
                '<script>alert(1)</script><style>p{}</style><iframe src="x"></iframe>')
        out = un.clean_html(html, "https://nipissingtownship.com/a/")
        self.assertNotIn("script", out)
        self.assertNotIn("onclick", out)
        self.assertNotIn("style", out)
        self.assertNotIn("iframe", out)
        self.assertIn('href="https://nipissingtownship.com/doc.pdf"', out)
        self.assertNotIn("target", out)

    def test_javascript_links_are_dropped_and_empty_paragraphs_go(self):
        out = un.clean_html('<p><a href="javascript:alert(1)">x</a></p><p>&nbsp;</p><p>Text</p>',
                            "https://nipissingtownship.com/a/")
        self.assertNotIn("javascript", out)
        self.assertEqual(out.count("<p>"), 2)

    def test_dates_and_fields(self):
        r = rec()
        self.assertEqual((r["date"], r["author"], r["categories"]), ("2026-11-01", "Clerk", ["Notices"]))


class Keeping(unittest.TestCase):
    def test_new_post_is_added(self):
        stored = []
        self.assertEqual(merged(stored, post())["new"], 1)
        self.assertEqual(stored[0]["revisions"], [])

    def test_a_post_the_township_removes_is_kept(self):
        stored = []
        merged(stored, post(1, "a"), post(2, "b"))
        before = copy.deepcopy([n for n in stored if n["slug"] == "b"][0])
        merged(stored, post(1, "a"))           # "b" is gone from the site
        after = [n for n in stored if n["slug"] == "b"][0]
        self.assertEqual(len(stored), 2)
        self.assertEqual(after, before)

    def test_an_edit_keeps_the_earlier_text(self):
        stored = []
        merged(stored, post(content="<p>Meeting on December 8.</p>"))
        stats = merged(stored, post(content="<p>Meeting on December 15.</p>", modified="2026-11-02T10:00:00"))
        n = stored[0]
        self.assertEqual(stats["edited"], 1)
        self.assertIn("December 15", n["content_html"])
        self.assertEqual(len(n["revisions"]), 1)
        self.assertIn("December 8", n["revisions"][0]["content_html"])

    def test_same_text_is_not_a_revision_even_if_modified_changes(self):
        stored = []
        merged(stored, post())
        stats = merged(stored, post(modified="2026-11-03T08:00:00"))
        self.assertEqual((stats["unchanged"], len(stored[0]["revisions"])), (1, 0))
        self.assertEqual(stored[0]["modified"], "2026-11-03T08:00:00")

    def test_rerun_is_a_no_op(self):
        stored = []
        merged(stored, post())
        snap = copy.deepcopy(stored)
        merged(stored, post())
        self.assertEqual(stored, snap)

    def test_seed_is_filled_in_by_slug_without_a_revision(self):
        stored = [{"id": None, "slug": "road-closure", "title": "Road closure", "url": "u",
                   "date": "2026-11-01", "content_html": None, "attachments": [], "revisions": [],
                   "seed": True}]
        stats = merged(stored, post())
        self.assertEqual((len(stored), stats["seeded"]), (1, 1))
        self.assertNotIn("seed", stored[0])
        self.assertEqual(stored[0]["id"], 1)
        self.assertIn("Hart Road", stored[0]["content_html"])
        self.assertEqual(stored[0]["revisions"], [])


PINES = {"source_url": "https://nipissingtownship.com/wp-content/uploads/2026/11/Pines.png", "alt_text": "The Pines"}


class Thumbnails(unittest.TestCase):
    def test_featured_image_is_read(self):
        r = rec(image=PINES)
        self.assertEqual(r["image"], {"url": PINES["source_url"], "alt": "The Pines", "archived": None})

    def test_no_image_or_an_error_object_means_none(self):
        self.assertIsNone(rec()["image"])
        self.assertIsNone(rec(image={"code": "rest_forbidden", "message": "no"})["image"])

    def test_adding_a_thumbnail_later_is_not_an_edit(self):
        stored = []
        merged(stored, post())
        stats = merged(stored, post(image=PINES))
        self.assertEqual((stats["edited"], len(stored[0]["revisions"])), (0, 0))
        self.assertEqual(stored[0]["image"]["url"], PINES["source_url"])

    def test_saved_copy_is_not_lost_on_the_next_run(self):
        stored = []
        merged(stored, post(image=PINES))
        stored[0]["image"]["archived"] = "files/archive/notices/2026/Pines.png"
        merged(stored, post(image=PINES))
        self.assertEqual(stored[0]["image"]["archived"], "files/archive/notices/2026/Pines.png")

    def test_a_notice_keeps_its_thumbnail_after_the_township_drops_it(self):
        stored = []
        merged(stored, post(image=PINES))
        merged(stored, post())
        self.assertEqual(stored[0]["image"]["url"], PINES["source_url"])


class Documents(unittest.TestCase):
    def test_which_links_are_kept(self):
        self.assertTrue(un.wanted("https://nipissingtownship.com/wp-content/uploads/2026/11/Notice.pdf"))
        self.assertTrue(un.wanted("https://nipissingtownship.com/wp-content/uploads/2026/11/map.png"))
        self.assertFalse(un.wanted("https://example.com/page.html"))
        self.assertFalse(un.wanted("mailto:clerk@example.com"))


class FakeResponse:
    def __init__(self, status=200, body=None, pages=1):
        self.status_code, self._body = status, body
        self.headers = {"X-WP-TotalPages": str(pages)}

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class Run(unittest.TestCase):
    """The whole run, with the township API and file copying faked."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (un.NOTICES_FILE, un.requests.get, un.archive.mirror, un.save_file)
        un.NOTICES_FILE = self.tmp / "notices.json"
        un.archive.mirror = lambda url, cat, year=None, **k: f"files/archive/{cat}/{year}/x.pdf"
        un.save_file = lambda url, year: None

    def tearDown(self):
        un.NOTICES_FILE, un.requests.get, un.archive.mirror, un.save_file = self.saved

    def stored(self):
        import json
        return json.loads(un.NOTICES_FILE.read_text(encoding="utf-8"))["notices"]

    def test_pages_are_followed_and_a_pdf_link_is_kept(self):
        pdf = "https://nipissingtownship.com/wp-content/uploads/2026/11/Notice.pdf"
        pages = {1: FakeResponse(200, [post(1, "a", content=f'<p><a href="{pdf}">Notice</a></p>')], pages=2),
                 2: FakeResponse(200, [post(2, "b")], pages=2),
                 3: FakeResponse(400, {"code": "rest_post_invalid_page_number"}, pages=2)}
        un.requests.get = lambda url, params=None, **k: pages[params["page"]]
        self.assertEqual(un.main(), 0)
        notes = {n["slug"]: n for n in self.stored()}
        self.assertEqual(set(notes), {"a", "b"})
        self.assertEqual(notes["a"]["attachments"][0]["url"], pdf)
        self.assertTrue(notes["a"]["attachments"][0]["archived"])

    def test_featured_image_is_copied(self):
        un.save_file = lambda url, year: f"files/archive/notices/{year}/thumb.png"
        un.requests.get = lambda *a, **k: FakeResponse(200, [post(1, "a", image=PINES)])
        un.main()
        self.assertEqual(self.stored()[0]["image"]["archived"], "files/archive/notices/2026/thumb.png")

    def test_unreachable_site_keeps_everything(self):
        un.requests.get = lambda *a, **k: FakeResponse(200, [post(1, "a")])
        un.main()
        before = un.NOTICES_FILE.read_text(encoding="utf-8")

        def down(*a, **k):
            raise un.requests.ConnectionError("down")
        un.requests.get = down
        self.assertEqual(un.main(), 0)
        self.assertEqual(un.NOTICES_FILE.read_text(encoding="utf-8"), before)

    def test_empty_or_error_answers_keep_everything(self):
        un.requests.get = lambda *a, **k: FakeResponse(200, [post(1, "a")])
        un.main()
        for resp in (FakeResponse(200, []), FakeResponse(500, {}), FakeResponse(200, ValueError("html"))):
            un.requests.get = lambda *a, r=resp, **k: r
            self.assertEqual(un.main(), 0)
            self.assertEqual([n["slug"] for n in self.stored()], ["a"])

    def test_a_removed_notice_stays_in_the_file(self):
        un.requests.get = lambda *a, **k: FakeResponse(200, [post(1, "a"), post(2, "b")])
        un.main()
        un.requests.get = lambda *a, **k: FakeResponse(200, [post(1, "a")])
        un.main()
        self.assertEqual({n["slug"] for n in self.stored()}, {"a", "b"})


if __name__ == "__main__":
    unittest.main()
