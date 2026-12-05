"""packs.py — the routing table and the chart/replay/series reducers over sample-root's
CHART_ATOMS."""

import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import forms  # noqa: E402
import packs  # noqa: E402


def _routing():
    """Every forms.catalog() row is printed by an empty fused pack's routing table, and a WHEN
    entry mutated in-process reaches the next render. Restores WHEN so the shared module is
    left as found for every later test in this interpreter."""
    with contextlib.redirect_stdout(io.StringIO()):
        before = packs.render_skeleton([], packs.skeleton_context([]))
        rows = [f"| {w} | `{f}` | {p} |" for f, w, p in forms.catalog()]
        saved = forms.WHEN["callout"]
        forms.WHEN["callout"] = ("MUTANT when", 80)
        try:
            after = packs.render_skeleton([], packs.skeleton_context([]))
        finally:
            forms.WHEN["callout"] = saved
    return {
        "n": len(rows),
        "missing": [r for r in rows if r not in before],
        "mutant": "| MUTANT when | `callout` | 80 |" in after,
    }


def _chart():
    """chart_describe reduces a committed store: a fixture store with a known overlap
    reproduces it, a shifted row moves it, and a mapped stem replaces the SVG block."""
    rows = [{"date": "d", "share": 0.001, "turns": 10} for _ in range(20)]
    rows[0].update(share=0.9, turns=900)  # top by both
    rows[1].update(share=0.5, turns=10)  # top by share only
    rows[2].update(share=0.001, turns=500)  # top by turns only
    stem = "watering--the-wettest-week-is-not-the-thirstiest"
    with contextlib.redirect_stdout(io.StringIO()):
        before = packs.chart_describe({"stem": stem}, {"sessions": rows})
        rows[2].update(share=0.5)
        rows[1].update(share=0.001)  # now rows 0 and 2 top both lists
        after = packs.chart_describe({"stem": stem}, {"sessions": rows})
        atom = {
            "stem": "watering--the-wettest-week-is-not-the-thirstiest",
            "prose": "p",
            "evidence": "e",
            "images": [{"alt": "a", "src": "../media/charts/rain-and-watering.svg"}],
            "frontmatter": {
                "title": "t",
                "level": "show",
                "evidence": "number",
                "rung": "watering",
                "minutes": 2,
                "question": "q",
            },
        }
        pack = "\n".join(packs.render_atoms([atom]))
    return {
        "before": before,
        "after": after,
        "chart": "### Chart source" in pack,
        "svg": "### Visual source" in pack,
    }


def _chart2():
    """The replay and series reducers reproduce a fixture store's values and move with it."""
    replay = {
        "steps": [
            {"label": "A", "turns": 1},
            {"label": "B", "turns": 7},
            {"label": "C", "turns": 3},
        ]
    }
    hist = {
        packs.content_root.policy("SERIES_KEY"): {
            "series": [
                {"date": "d1", "lines": 5},
                {"date": "d2", "lines": 9},
                {"date": "d3", "lines": 9},
                {"date": "d4", "lines": 6},
            ]
        }
    }
    with contextlib.redirect_stdout(io.StringIO()):
        rail = packs.chart_describe(
            {"stem": "sowing--one-bed-sown-step-by-step"}, replay
        )
        bars = packs.chart_describe(
            {"stem": "watering--the-schedule-was-cut-back"}, hist
        )
        replay["steps"][0]["turns"] = 20
        rail2 = packs.chart_describe(
            {"stem": "sowing--one-bed-sown-step-by-step"}, replay
        )
    return {"rail": rail, "bars": bars, "rail2": rail2}


PK = _routing()
CH = _chart()
CH2 = _chart2()


class RoutingTable(unittest.TestCase):
    def test_every_catalog_row_is_printed_and_a_mutated_when_reaches_the_pack(self):
        self.assertGreater(PK["n"], 0)
        self.assertEqual(PK["missing"], [])
        self.assertTrue(PK["mutant"])


class ChartSource(unittest.TestCase):
    def test_reduces_a_fixture_store_moves_with_it_and_replaces_the_svg_block(self):
        self.assertIn("  - in both top tenths: `1`", CH["before"])
        self.assertIn("  - top tenth: `2`", CH["before"])
        self.assertIn("  - in both top tenths: `2`", CH["after"])
        self.assertTrue(CH["chart"])
        self.assertFalse(CH["svg"])


class ReplayAndSeriesReducers(unittest.TestCase):
    def test_rail_and_milestones_come_from_the_store_and_a_shifted_row_moves_them(self):
        self.assertIn("  - rail: `A 1 turn · B 7 turns · C 3 turns`", CH2["rail"])
        self.assertIn("  - longest step: `B`", CH2["rail"])
        self.assertIn("  - peak: `9 lines on d2`", CH2["bars"])  # the FIRST maximum
        self.assertIn("  - cut: `3`", CH2["bars"])
        self.assertIn("  - longest step: `A`", CH2["rail2"])


if __name__ == "__main__":
    unittest.main()
