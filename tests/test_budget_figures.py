import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import budget_figures as bf
import financials as fin

CHANGES = "LEVY AND RATE CHANGES\nLevy increase: 3.4%\nTax Rate increase: 2.9%\nTax Impact:\n❑Per $217,000 of assessment \n$65.53 increase.\n"
LEVIES = "Municipal Tax Levy\n3,648,676.63\n$ \n3,771,555.00\n$ \n3%\n" + "".join(
    f"{label}\n100.00\n$ \n200.00\n$ \n7%\n" for label in
    ["MPAC Property Assessment", "Policing Services", "Social Services Levy", "Eastholme Levy",
     "Health Unit Levy", "EMS Ambulance Levy", "Library Levy"])


def data(**extra):
    return {"documents": [{"kind": "Budget", "year": 2027, "title": "2027 Budget Draft Presentation",
                           "archived": "x.pdf"}], **extra}


class BudgetFigures(unittest.TestCase):
    def test_reads_a_new_year(self):
        d = data()
        self.assertEqual(bf.update(d, lambda _: [CHANGES, LEVIES]), [])
        self.assertEqual(d["budgets"][0]["levy"], 3771555)
        self.assertEqual(d["budgets"][0]["home_change"], 65.53)
        self.assertEqual(d["bills_from_others"]["year"], 2026)
        self.assertEqual(len(d["bills_from_others"]["items"]), 7)

    def test_hand_entries_are_kept(self):
        d = data(budgets=[{"year": 2027, "levy": 1}], bills_from_others={"year": 2026, "items": []})
        bf.update(d, lambda _: [CHANGES, LEVIES])
        self.assertEqual(d["budgets"], [{"year": 2027, "levy": 1}])
        self.assertEqual(d["bills_from_others"]["items"], [])

    def test_unreadable_changes_nothing_and_warns(self):
        d = data()
        self.assertEqual(len(bf.update(d, lambda _: ["a new layout"])), 2)
        self.assertEqual(d["budgets"], [])
        self.assertNotIn("bills_from_others", d)

    def test_fir_refresh_dates(self):
        self.assertTrue(fin.fir_due(2025, 2026, True, None, "2026-12-04"))
        self.assertFalse(fin.fir_due(2025, 2026, True, "2026-12-01", "2026-12-04"))
        self.assertTrue(fin.fir_due(2025, 2026, True, "2026-11-01", "2026-12-04"))
        self.assertFalse(fin.fir_due(2020, 2026, True, None, "2026-12-04"))


if __name__ == "__main__":
    unittest.main()
