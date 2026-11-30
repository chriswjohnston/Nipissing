#!/usr/bin/env python3
"""
stamp_chrome.py — one source for the site header (with the main navigation)
and footer, written into every page.

The pages are plain static HTML on GitHub Pages, so the header and footer
are real markup in each file (works without JavaScript, nothing flashes in
late). To keep eleven copies from drifting, the single source lives in
scripts/chrome/header.html and footer.html, and this script writes it
between marker comments in each page:

    <!-- chrome:header nav=decisions -->
    ...generated, do not edit...
    <!-- /chrome:header -->

`nav=` names the main-navigation entry to mark as the current page (the
data-nav value of its link); leave it out on a page that belongs to none,
like the home page. To change the navigation or footer, edit the files in
scripts/chrome/ and run this script. A page with no markers is left alone.

    python scripts/stamp_chrome.py          # rewrite the pages
    python scripts/stamp_chrome.py --check  # exit 1 if any page is stale
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = ROOT / "scripts" / "chrome"
PARTS = ("header", "footer")


def render(part: str, nav: str | None) -> str:
    html = (CHROME / f"{part}.html").read_text(encoding="utf-8").rstrip("\n")
    if part == "header" and nav:
        html, n = re.subn(rf'(<a href="[^"]*" data-nav="{re.escape(nav)}")',
                          r'\1 aria-current="page"', html)
        if n != 1:
            raise SystemExit(f"stamp_chrome: nav={nav!r} matches {n} links in header.html")
    return html


def stamp(text: str) -> str:
    for part in PARTS:
        pat = re.compile(
            rf'<!-- chrome:{part}(?: nav=([\w-]+))? -->.*?<!-- /chrome:{part} -->', re.S)

        def sub(m: re.Match) -> str:
            nav = m.group(1)
            tag = f"<!-- chrome:{part}" + (f" nav={nav}" if nav else "") + " -->"
            return f"{tag}\n{render(part, nav)}\n<!-- /chrome:{part} -->"

        text = pat.sub(sub, text)
    return text


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for page in sorted(ROOT.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        new = stamp(text)
        if new != text:
            stale.append(page.name)
            if not check:
                page.write_text(new, encoding="utf-8")
    if check and stale:
        print(f"Out-of-date header/footer in: {', '.join(stale)}. "
              "Run: python scripts/stamp_chrome.py")
        return 1
    print(f"  chrome: {'updated ' + ', '.join(stale) if stale else 'all current'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
