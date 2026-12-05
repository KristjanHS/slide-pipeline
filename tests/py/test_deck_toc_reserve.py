"""v3 eyeball item 1: the toc built from deck.json drops the reserve slot and ends at Q&A."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import build_spec  # noqa: E402
import outline  # noqa: E402

SLOTS = outline._slots(outline.DECK_JSON)
TITLE = {s["id"]: s["title"] for s in SLOTS}


class TocDropsReserve(unittest.TestCase):
    def setUp(self):
        self.rows = build_spec.pages(SLOTS, [])[0][1]["rows"]

    def test_fixture_carries_both_pinned_last_slots(self):
        pinned = [s["id"] for s in SLOTS if s.get("pin") == "last"]
        self.assertEqual(pinned, ["qa", build_spec.RESERVE_SLOT])

    def test_no_row_is_the_reserve_slot(self):
        titles = [r[2][0] for r in self.rows]
        self.assertNotIn(TITLE[build_spec.RESERVE_SLOT], titles)
        self.assertEqual(len(self.rows), len(SLOTS) - 1)

    def test_qa_row_is_last(self):
        self.assertEqual(self.rows[-1][2], [TITLE["qa"]])


if __name__ == "__main__":
    unittest.main()
