#!/usr/bin/env python3
"""
budget_figures.py — read the Finances page's budget numbers from the township's
budget presentations. No AI.

Takes the kept "Budget presentation" for each year (the final one if there is
one, else the one presented last) and reads:
  - page "Levy and rate changes": levy %, tax rate %, the typical home
  - the General Government levies page: the levy in dollars, and last year's
    actual bills from others (OPP, DNSSAB, Eastholme, ...)

Entries entered by hand are never changed: only missing years, and entries
this script made itself ("auto": true), are written. A presentation it can't
read completely changes nothing and raises a warning on the run.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "canonical" / "financials.json"

BILLS = [("OPP policing", r"Policing Services"),
         ("District social services (DNSSAB)", r"Social Services Levy"),
         ("Eastholme long-term care", r"Eastholme Levy"),
         ("Ambulance (EMS)", r"(?:EMS )?Ambulance Levy"),
         ("Health unit", r"Health Unit Levy"),
         ("MPAC assessment", r"MPAC Property Assessment"),
         ("Library", r"Library Levy")]


def amounts_after(text: str, label: str) -> List[float]:
    """The money columns following a row label (percentages and "$" skipped)."""
    m = re.search(label, text, re.I)
    if not m:
        return []
    out: List[float] = []
    for line in text[m.end():].split("\n"):
        s = line.replace("$", "").strip()
        if not s or s.endswith("%"):
            continue
        if not re.fullmatch(r"\d{1,3}(?:,\d{3})*\.\d{2}", s):
            break
        out.append(float(s.replace(",", "")))
    return out


def parse(pages: List[str]) -> Dict[str, Any]:
    """{"budget": {...}, "bills": [...]}; a part that isn't fully readable is left out."""
    found: Dict[str, Any] = {}
    changes = levies = None
    for i, text in enumerate(pages, 1):
        if changes is None and re.search(r"levy and rate changes", text, re.I):
            changes = (i, re.sub(r"\s+", " ", text))
        if levies is None and re.search(r"Municipal Tax Levy", text, re.I):
            levies = (i, text)
    if changes and levies:
        t = changes[1]
        pct = re.search(r"Levy increase:? ?(\d+(?:\.\d+)?) ?%", t, re.I)
        rate = re.search(r"Tax Rate increase:? ?(\d+(?:\.\d+)?) ?%", t, re.I)
        home = re.search(r"Per \$([\d,]+) of assessment \W*\$([\d,]+\.\d{2}) increase", t, re.I)
        levy = amounts_after(levies[1], r"Municipal Tax Levy")
        if pct and home and len(levy) == 2:          # last year's actual, this year's budget
            found["budget"] = {"levy": round(levy[1]), "levy_change_pct": float(pct.group(1)),
                               "home_assessment": int(home.group(1).replace(",", "")),
                               "home_change": float(home.group(2).replace(",", "")), "page": changes[0]}
            if rate:
                found["budget"]["rate_change_pct"] = float(rate.group(1))
    if levies:
        rows = [(name, amounts_after(levies[1], label)) for name, label in BILLS]
        if all(len(a) == 2 for _, a in rows):
            found["bills"] = [[name, round(a[0])] for name, a in rows]
            found["bills_page"] = levies[0]
    return found


def presentations(docs: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """One budget presentation a year: final over draft, then the latest meeting."""
    best: Dict[int, Dict[str, Any]] = {}
    def rank(d):
        return ("final" in d["title"].lower(), max(d.get("meetings") or [""]), d.get("first_seen", ""))
    for d in docs:
        if (d.get("kind") == "Budget" and d.get("year") and d.get("archived")
                and re.search(r"presentation", d.get("title") or "", re.I)):
            if d["year"] not in best or rank(d) > rank(best[d["year"]]):
                best[d["year"]] = d
    return best


def update(data: Dict[str, Any], read_pages) -> List[str]:
    """Apply what the presentations say to data; returns warnings."""
    warnings: List[str] = []
    budgets = {b["year"]: b for b in data.get("budgets", [])}
    for year, d in sorted(presentations(data.get("documents", [])).items()):
        bills = data.get("bills_from_others") or {}
        need_budget = year not in budgets or budgets[year].get("auto")
        need_bills = year - 1 > bills.get("year", 0) or (year - 1 == bills.get("year") and bills.get("auto"))
        if not (need_budget or need_bills):
            continue
        got = parse(read_pages(d["archived"]))
        title = d["title"]
        if need_budget:
            if "budget" in got:
                b = got["budget"]
                page = b.pop("page")
                budgets[year] = {"year": year, **b, "auto": True,
                                 "source": {"label": f"{title}, p. {page}", "doc": d["archived"], "page": page}}
                print(f"  {year} budget: levy ${b['levy']:,} (+{b['levy_change_pct']}%)")
            else:
                warnings.append(f"{year}: couldn't read the levy figures in {title}; enter them by hand")
        if need_bills:
            if "bills" in got:
                page = got["bills_page"]
                data["bills_from_others"] = {"year": year - 1, "auto": True, "items": got["bills"],
                                             "source": {"label": f"{title}, p. {page} ({year - 1} actuals)",
                                                        "doc": d["archived"], "page": page}}
                print(f"  bills from others: {year - 1} actuals")
            else:
                warnings.append(f"{year - 1}: couldn't read the bills from others in {title}")
    data["budgets"] = [budgets[y] for y in sorted(budgets, reverse=True)]
    return warnings


def main() -> None:
    import pymupdf
    data = json.loads(OUT.read_text(encoding="utf-8"))
    def read_pages(rel: str) -> List[str]:
        with pymupdf.open(ROOT / "docs" / rel) as doc:
            return [p.get_text() for p in doc]
    for w in update(data, read_pages):
        print(f"::warning title=Budget figures need a look::{w}")
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
