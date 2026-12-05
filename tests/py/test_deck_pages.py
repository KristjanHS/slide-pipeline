"""build_spec.build's page + rung logic: full-vs-partial pages, the slot-keyed rung that moves
at a plot divider, the climb-down refusal, and an authored connective that cannot carry its
own rung."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec as b  # noqa: E402
import packs  # noqa: E402


def _build():
    """One stubbed two-slot pack and a stubbed deck.json, full vs partial scope; mirrors the
    JSON the original `-c` probe emitted, held as native objects."""
    b.load_authored = lambda: ({}, {})
    deck = {
        "talk": {"title": "T", "date": "D"},
        "slots": [{"id": "a", "claim": "ca"}, {"id": "b"}],
    }
    fh = Path(tempfile.mkdtemp()) / "deck.json"
    fh.write_text(json.dumps(deck))
    b.DECK = fh
    # the rung map lives in deck.json: plot-3 repeats plot-2's rung, plot-1 sits below both
    rungs = {
        "slots": [
            {"id": "plot-1", "rung": "asking", "step": "x"},
            {"id": "plot-2", "rung": "suggesting", "step": "y"},
            {"id": "plot-3", "rung": "suggesting", "step": "z"},
        ]
    }
    packs.DECK = fh.with_name("rungs-deck.json")
    packs.DECK.write_text(json.dumps(rungs))
    # a six-rung ladder in the test, so rung_total and the orders never read a content root
    ladder = ["asking", "suggesting", "r3", "r4", "r5", "r6"]
    packs.LADDER = fh.with_name("rungs.json")
    packs.LADDER.write_text(
        json.dumps(
            {"rungs": [{"rung": r, "order": i} for i, r in enumerate(ladder, 1)]}
        )
    )
    slots = [{"id": i, "title": i.upper(), "atoms": [], "sections": []} for i in "ab"]
    out = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for name, full in (("full", True), ("partial", False)):
            spec, _, _, _, holes = b.build(slots, {"a", "b"}, full=full)
            out[name] = {
                "kinds": [s["kind"] for s in spec["slides"]],
                "slides": spec["slides"],
                "holes": holes,
            }
        climb = [
            {"id": i, "title": i, "atoms": [], "sections": []}
            for i in ("a", "plot-2", "b")
        ]
        spec = b.build(climb, {"a", "plot-2", "b"}, full=True)[0]
        out["climb"] = [
            [s["kind"], s["rung"], s["rung_total"], "rung_label" in s]
            for s in spec["slides"]
        ]
        try:
            b.rung_keys([{"id": "plot-2"}, {"id": "plot-1"}])
            out["down"] = None
        except SystemExit as exc:
            out["down"] = str(exc)
        try:
            out["repeat"] = b.rung_keys([{"id": "plot-2"}, {"id": "plot-3"}])
        except SystemExit as exc:
            out["repeat"] = {"refused": {"rung": None, "rung_label": str(exc)}}
        au = {
            "kind": "bridge",
            "title": "t",
            "notes": [],
            "anchors": [],
            "rung": 5,
            "rung_label": "x",
        }
        entry, probs = b.connective(
            {"id": "bridge--plot-2--open", "kind": "bridge"},
            climb[1],
            {"bridge--plot-2--open": au},
            {},
        )
        out["authored_rung"] = {
            "kept": [k for k in b.RUNG_KEYS if k in entry],
            "audited": any("number in bridge" in p for p in probs),
        }
    return out


# Snapshot the shared build_spec globals this suite stubs, then restore after the module-level
# fixture so no stub leaks into a sibling suite (all run in one interpreter under `discover`).
_ORIG = (b.load_authored, b.DECK, packs.DECK, packs.LADDER)
try:
    OUT = _build()
finally:
    (b.load_authored, b.DECK, packs.DECK, packs.LADDER) = _ORIG


class DeckPages(unittest.TestCase):
    def test_a_full_build_opens_with_cover_toc_and_closes_with_summary(self):
        self.assertEqual(
            OUT["full"]["kinds"], ["cover", "toc", "divider", "divider", "summary"]
        )

    def test_a_partial_build_carries_no_pages(self):
        self.assertEqual(OUT["partial"]["kinds"], ["divider", "divider"])

    def test_toc_and_summary_rows_come_from_the_slots_in_order(self):
        self.assertEqual(OUT["full"]["slides"][1]["rows"], [["A"], ["B"]])
        self.assertEqual(OUT["full"]["slides"][4]["rows"], [["A", "ca"], ["B", None]])

    def test_the_rung_is_slot_keyed_moves_at_the_plot_divider_and_rides_after(self):
        self.assertEqual(
            OUT["climb"],
            [
                ["cover", 0, 6, False],
                ["toc", 0, 6, False],
                ["divider", 0, 6, False],
                ["divider", 2, 6, True],
                ["divider", 2, 6, False],
                ["summary", 6, 6, False],
            ],
        )

    def test_a_deck_climbing_down_is_refused_and_a_connective_cannot_carry_its_rung(
        self,
    ):
        self.assertEqual(
            OUT["down"], "deck order climbs down at plot-1: rung 1 after 2"
        )
        self.assertEqual(OUT["authored_rung"], {"kept": [], "audited": True})

    def test_a_repeated_rung_holds_the_bar_and_labels_rung_then_step(self):
        self.assertEqual(
            [(v["rung"], v["rung_label"]) for v in OUT["repeat"].values()],
            [(2, "suggesting · y"), (2, "suggesting · z")],
        )

    def test_every_field_deck_json_lacks_is_a_counted_hole(self):
        self.assertEqual(
            [page for page, _ in OUT["full"]["holes"]], ["cover", "summary"]
        )


if __name__ == "__main__":
    unittest.main()
