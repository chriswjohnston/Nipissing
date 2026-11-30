#!/usr/bin/env python3
"""
update_notices.py — keep every notice the Township posts to its news page.

The Township's site is WordPress, and its public REST API lists every
published post with its full text:

    https://nipissingtownship.com/wp-json/wp/v2/posts

The Township removes news posts from its site (including some posted since
its June 2026 relaunch), so this saves each one as it appears and never lets
one go. Meant to run often (every few hours): notices are short-lived.

Records, in data/canonical/notices.json, are carry-forward:
  * A post that disappears from the site stays here, untouched.
  * A post that is edited keeps its earlier text in revisions[], newest
    last, so a quietly changed date or deadline is part of the record.
  * Documents and images a notice links to are copied into
    docs/files/archive/notices/<year>/ (PDFs go through archive.py so its
    404 tombstones apply). Nothing mirrored is ever deleted.
  * If the site or API is unreachable, or returns nothing, stored data is
    kept as it is.

Records written by hand before the first capture (seed: true) have a title,
date and link but no text. The first capture replaces them with the real
thing without logging a revision.

Stored per notice:
  id, slug, title, url, date (YYYY-MM-DD, local), published, modified,
  author, categories, content_html (cleaned), image ({url, alt, archived}:
  the post's featured image, the thumbnail on the township's news page),
  attachments[{label, url, archived}], revisions[], first_captured, last_seen
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Comment

import archive

ROOT = Path(__file__).resolve().parents[1]
NOTICES_FILE = ROOT / "data" / "canonical" / "notices.json"
ARCHIVE_DIR = ROOT / "docs" / "files" / "archive" / "notices"
API = "https://nipissingtownship.com/wp-json/wp/v2/posts"
NEWS_URL = "https://nipissingtownship.com/news/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; NipissingPublicRecord/1.0; +https://nipissing.news)"}
TODAY = date.today().isoformat()

# Files other than PDFs that are worth keeping, and a size ceiling for them.
KEEP_EXT = (".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".gif", ".webp")
MAX_FILE_BYTES = 20 * 1024 * 1024

ALLOWED = {"p", "br", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "a", "strong", "b", "em", "i",
           "u", "blockquote", "table", "thead", "tbody", "tfoot", "tr", "th", "td", "img", "hr",
           "figure", "figcaption", "sup", "sub", "span", "div"}
DROP = {"script", "style", "iframe", "form", "input", "button", "select", "textarea", "svg",
        "noscript", "object", "embed", "link", "meta"}
KEEP_ATTRS = {"a": {"href"}, "img": {"src", "alt"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}}


# ── cleaning ──────────────────────────────────────────────────────────────────

def plain(text_html: str) -> str:
    """Plain text of an HTML fragment, entities decoded, whitespace collapsed."""
    return re.sub(r"\s+", " ", BeautifulSoup(text_html or "", "html.parser").get_text(" ")).strip()


def clean_html(raw: str, base: str) -> str:
    """Reduce a post's HTML to plain, safe markup: known tags only, no
    scripts, styles or event handlers, links made absolute."""
    soup = BeautifulSoup(raw or "", "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for t in soup.find_all(DROP):
        t.decompose()
    for t in soup.find_all(True):
        if t.name not in ALLOWED:
            t.unwrap()
            continue
        keep = KEEP_ATTRS.get(t.name, set())
        t.attrs = {k: v for k, v in t.attrs.items() if k in keep}
        for attr in ("href", "src"):
            if t.has_attr(attr):
                url = urljoin(base, t[attr])
                if urlparse(url).scheme not in ("http", "https", "mailto", "tel"):
                    del t[attr]
                else:
                    t[attr] = url
    # Empty paragraphs and spans (WordPress leaves &nbsp; behind).
    for t in soup.find_all(["p", "span", "div"]):
        if not t.get_text(strip=True) and not t.find(["img", "table", "hr"]):
            t.decompose()
    out = str(soup)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def same(a: Optional[str], b: Optional[str]) -> bool:
    return re.sub(r"\s+", " ", a or "").strip() == re.sub(r"\s+", " ", b or "").strip()


# ── fetching ──────────────────────────────────────────────────────────────────

def fetch_posts() -> Optional[List[Dict[str, Any]]]:
    """Every published post, newest first. None when the site can't be read."""
    out: List[Dict[str, Any]] = []
    page = 1
    while page <= 20:
        try:
            r = requests.get(API, params={"per_page": 100, "page": page, "_embed": "author,wp:term,wp:featuredmedia",
                                          "orderby": "date", "order": "desc"},
                             headers=HEADERS, timeout=60)
        except requests.RequestException as e:
            print(f"  Warning: could not reach the township API: {e}")
            return None
        if r.status_code == 400 and page > 1:
            break  # past the last page
        if r.status_code != 200:
            print(f"  Warning: township API answered HTTP {r.status_code}")
            return None
        try:
            batch = r.json()
        except ValueError:
            print("  Warning: township API did not return JSON")
            return None
        if not isinstance(batch, list):
            print("  Warning: township API returned an unexpected shape")
            return None
        out.extend(batch)
        pages = int(r.headers.get("X-WP-TotalPages", "1") or 1)
        if page >= pages or not batch:
            break
        page += 1
    return out


def to_record(post: Dict[str, Any]) -> Dict[str, Any]:
    url = post.get("link") or ""
    emb = post.get("_embedded") or {}
    authors = emb.get("author") or []
    terms = [t for group in (emb.get("wp:term") or []) for t in (group or [])
             if t.get("taxonomy") == "category"]
    published = post.get("date") or ""
    image = None
    media = (emb.get("wp:featuredmedia") or [None])[0]
    if isinstance(media, dict) and media.get("source_url"):
        image = {"url": media["source_url"], "alt": plain(media.get("alt_text") or ""), "archived": None}
    return {
        "id": post.get("id"),
        "slug": post.get("slug") or urlparse(url).path.strip("/").split("/")[-1],
        "title": plain((post.get("title") or {}).get("rendered", "")),
        "url": url,
        "date": published[:10],
        "published": published,
        "modified": post.get("modified") or "",
        "author": (authors[0].get("name") if authors and isinstance(authors[0], dict) else None),
        "categories": [t.get("name") for t in terms if t.get("name")],
        "content_html": clean_html((post.get("content") or {}).get("rendered", ""), url),
        "image": image,
    }


# ── keeping the documents ─────────────────────────────────────────────────────

def is_township_upload(url: str) -> bool:
    p = urlparse(url)
    return archive.TOWNSHIP_HOST in p.netloc and "/wp-content/uploads/" in p.path


def wanted(url: str) -> bool:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    path = p.path.lower()
    if path.endswith(".pdf"):
        return archive.is_archivable(url)
    return is_township_upload(url) and path.endswith(KEEP_EXT)


def save_file(url: str, year: str) -> Optional[str]:
    """Copy a non-PDF file into the notices archive; return its docs/-relative
    path. Never overwrites. A 404 is not retried (archive.py's tombstones)."""
    if url in archive._MISSES:
        return None
    name = re.sub(r"[^\w.\-]", "_", Path(unquote(urlparse(url).path)).name) or "file"
    stem, dot, ext = name.rpartition(".")
    name = f"{stem or name}__{hashlib.sha1(url.encode()).hexdigest()[:8]}{dot}{ext}"
    target = ARCHIVE_DIR / (year or "undated") / name
    rel = target.relative_to(archive.DOCS_DIR).as_posix()
    if target.exists() and target.stat().st_size:
        return rel
    try:
        r = requests.get(url, headers=HEADERS, timeout=120)
        if r.status_code == 404:
            archive._MISSES.add(url)
            archive._save_misses()
            print(f"  notices: 404, won't retry {url}")
            return None
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"  notices: download failed {url}: {e}")
        return None
    if not r.content or len(r.content) > MAX_FILE_BYTES:
        print(f"  notices: skipped (empty or over {MAX_FILE_BYTES // 1024 // 1024} MB) {url}")
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(r.content)
    print(f"  notices: kept docs/{rel} ({len(r.content) // 1024} KB)")
    return rel


def keep_attachments(rec: Dict[str, Any]) -> None:
    """List and copy the documents and images a notice links to."""
    soup = BeautifulSoup(rec.get("content_html") or "", "html.parser")
    year = (rec.get("date") or "")[:4]
    found: Dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        if wanted(a["href"]):
            found.setdefault(a["href"], a.get_text(" ", strip=True))
    for im in soup.find_all("img", src=True):
        if wanted(im["src"]):
            found.setdefault(im["src"], im.get("alt") or "")
    have = {x["url"]: x for x in rec.get("attachments") or []}
    out = []
    for url, label in found.items():
        item = have.get(url) or {"url": url, "label": label or Path(unquote(urlparse(url).path)).name,
                                 "archived": None}
        if not item.get("archived") or not (archive.DOCS_DIR / item["archived"]).exists():
            if urlparse(url).path.lower().endswith(".pdf"):
                item["archived"] = archive.mirror(url, "notices", year)
            else:
                item["archived"] = save_file(url, year)
        out.append(item)
    # Documents seen on an earlier version stay listed.
    out += [x for u, x in have.items() if u not in found]
    rec["attachments"] = out


def keep_image(rec: Dict[str, Any]) -> None:
    """Copy a notice's featured image (its thumbnail on the news page)."""
    img = rec.get("image")
    if not img or not img.get("url"):
        return
    if not img.get("archived") or not (archive.DOCS_DIR / img["archived"]).exists():
        img["archived"] = save_file(img["url"], (rec.get("date") or "")[:4])


# ── merging ───────────────────────────────────────────────────────────────────

def merge(stored: List[Dict[str, Any]], fresh: List[Dict[str, Any]]) -> Dict[str, int]:
    by_id = {n["id"]: n for n in stored if n.get("id") is not None}
    by_slug = {n["slug"]: n for n in stored if n.get("slug")}
    stats = {"new": 0, "edited": 0, "seeded": 0, "unchanged": 0}
    for rec in fresh:
        old = by_id.get(rec["id"]) or by_slug.get(rec["slug"])
        if old is None:
            rec.update(first_captured=TODAY, last_seen=TODAY, revisions=[], attachments=[])
            stored.append(rec)
            by_id[rec["id"]] = by_slug[rec["slug"]] = rec
            stats["new"] += 1
            print(f"  + {rec['date']}  {rec['title']}")
            continue
        old["last_seen"] = TODAY
        if old.pop("seed", False):
            old.update(rec)
            old.setdefault("revisions", [])
            stats["seeded"] += 1
            print(f"  = filled in {rec['date']}  {rec['title']}")
            continue
        if not same(old.get("content_html"), rec["content_html"]) or not same(old.get("title"), rec["title"]):
            old.setdefault("revisions", []).append({
                "captured": TODAY, "modified": old.get("modified"),
                "title": old.get("title"), "content_html": old.get("content_html")})
            stats["edited"] += 1
            print(f"  ~ edited {rec['date']}  {rec['title']}  (earlier version kept)")
        else:
            stats["unchanged"] += 1
        for k in ("id", "title", "url", "date", "published", "modified", "content_html"):
            old[k] = rec[k]
        # The thumbnail is not part of the wording, so changing it is not an edit.
        if rec["image"] and not (old.get("image") and old["image"].get("url") == rec["image"]["url"]):
            old["image"] = rec["image"]
        old["author"] = rec["author"] or old.get("author")
        old["categories"] = rec["categories"] or old.get("categories") or []
    return stats


def load() -> Dict[str, Any]:
    try:
        data = json.loads(NOTICES_FILE.read_text(encoding="utf-8"))
        if isinstance(data.get("notices"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"notices": []}


def save(data: Dict[str, Any]) -> None:
    data["updated"] = TODAY
    data["source"] = NEWS_URL
    data["notices"].sort(key=lambda n: (n.get("published") or n.get("date") or "", n.get("slug") or ""),
                         reverse=True)
    NOTICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    NOTICES_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    print("=" * 60)
    print("Nipissing update_notices.py")
    print("=" * 60)
    data = load()
    print(f"  {len(data['notices'])} notice(s) stored")
    posts = fetch_posts()
    if posts is None:
        print("  Stored notices kept; nothing changed.")
        return 0
    if not posts:
        print("  The township's news is empty right now; stored notices kept.")
        return 0
    try:
        fresh = [to_record(p) for p in posts]
    except (AttributeError, TypeError, KeyError) as e:
        print(f"ERROR: the API's shape changed ({type(e).__name__}: {e}); stored notices kept.")
        return 1
    stats = merge(data["notices"], fresh)
    live = {r["slug"] for r in fresh}
    for n in data["notices"]:
        if n.get("slug") in live or n.get("seed"):
            keep_attachments(n)
            keep_image(n)
    save(data)
    gone = sum(1 for n in data["notices"] if n.get("slug") not in live)
    print(f"  {len(fresh)} on the township site: {stats['new']} new, {stats['edited']} edited, "
          f"{stats['seeded']} filled in, {stats['unchanged']} unchanged. "
          f"{len(data['notices'])} kept in all ({gone} no longer on the site).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
