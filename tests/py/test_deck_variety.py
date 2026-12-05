"""build_spec.same_form_runs: a run of adjacent
same-form atoms is counted; a divider, todo or hole breaks it."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

from build_spec import same_form_runs  # noqa: E402


def atom(form):
    return {"kind": "atom", "visual": {"form": form}}


class DeckLayoutVariety(unittest.TestCase):
    def test_counts_run_of_adjacent_same_form(self):
        slides = [
            atom("fan"),
            atom("callout"),
            atom("callout"),
            atom("callout"),
            atom("fan"),
        ]
        self.assertEqual(same_form_runs(slides), [(2, "callout", 3)])

    def test_divider_todo_hole_breaks_run(self):
        for kind in ("divider", "todo", "hole"):
            slides = [
                atom("fan"),
                {"kind": kind, "visual": {"form": "fan"}},
                atom("fan"),
            ]
            self.assertEqual(same_form_runs(slides), [])


if __name__ == "__main__":
    unittest.main()
