"""The Summary-slide rows and rung chip over sample-root content/deck.json (build_spec.pages,
packs.slot_rungs), plus render.summary_row_pt spawned in .venv (python-pptx + PIL live there only)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec  # noqa: E402
import content_root  # noqa: E402
import packs  # noqa: E402

VENVPY = ROOT / ".venv/bin/python"
# Prints [summary_row_pt(rows), T_BODY, GRID_MIN_PT] for the JSON rows on stdin.
ROW_PT = """
import json, sys
sys.path[:0] = ["scripts/deck"]
import render as r
print(json.dumps([r.summary_row_pt(json.load(sys.stdin)), r.T_BODY, r.GRID_MIN_PT]))
"""

DECK_PATH = content_root.ROOT / "content" / "deck.json"
DECK = json.loads(DECK_PATH.read_text(encoding="utf-8"))
SLOTS = DECK["slots"]


def _rows():
    # Sibling test modules reassign the shared build_spec.DECK to their own temp fixtures at import;
    # pin it back to DECK_PATH so pages() reads it regardless of discovery order.
    build_spec.DECK = DECK_PATH
    parsed = [
        {"id": s["id"], "title": s["title"]} for s in SLOTS
    ]
    holes: list = []
    _, closing = build_spec.pages(parsed, holes)
    return closing[0]["rows"]


# Snapshot the shared build_spec.DECK this suite re-pins, then restore after the module-level
# fixture so no stub leaks into a sibling suite (all run in one interpreter under `discover`).
_ORIG_DECK = build_spec.DECK
try:
    ROWS = _rows()
finally:
    build_spec.DECK = _ORIG_DECK


class TheSummarySlideRow(unittest.TestCase):
    def test_prefers_a_slot_short_summary_over_its_claim_falls_back_without_one(self):
        open_slot = next(s for s in SLOTS if s["id"] == "open")
        self.assertRegex(
            open_slot.get("summary") or "",
            r"\S",
            "the open slot has no short summary -- the check cannot establish",
        )
        open_row = next(r for r in ROWS if r[0].endswith(open_slot["title"]))
        self.assertEqual(
            open_row[1],
            open_slot["summary"],
            "the summary row did not take the slot summary",
        )
        self.assertNotEqual(
            open_row[1],
            open_slot["claim"],
            "the summary row still carries the long claim",
        )

        plain = next(
            (s for s in SLOTS if s["id"] != "open" and not s.get("summary")), None
        )
        self.assertIsNotNone(
            plain, "every slot carries a summary -- the fallback arm cannot establish"
        )
        plain_row = next(r for r in ROWS if r[0].endswith(plain["title"]))
        self.assertEqual(
            plain_row[1],
            plain["claim"],
            "a slot with no summary did not fall back to its claim",
        )

    def test_a_row_leads_with_its_slot_topic(self):
        topic = {s["id"]: s.get("topic") for s in SLOTS}
        for slot, (title, _) in zip(SLOTS, ROWS):
            want = f"{topic[slot['id']]} · {slot['title']}" if topic[slot["id"]] else slot["title"]
            self.assertEqual(title, want)


def row_pt(rows: list) -> list:
    p = subprocess.run(
        [str(VENVPY), "-B", "-c", ROW_PT], cwd=ROOT, input=json.dumps(rows),
        capture_output=True, text=True,
    )
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class TheSummaryRowSize(unittest.TestCase):
    def test_a_row_that_wraps_steps_down_a_row_that_fits_keeps_t_body(self):
        sizes, body, floor = row_pt([["Q&A", "short"], ["x " * 40, "y " * 40]])
        self.assertEqual(sizes[0], body)
        self.assertLess(sizes[1], body)
        self.assertGreater(sizes[1], floor)


def rung_labels(deck_path: Path) -> dict:
    # packs.DECK is a shared module global sibling suites re-point; pin it for the call, restore.
    orig, packs.DECK = packs.DECK, deck_path
    try:
        return {k: build_spec.rung_label(r) for k, r in packs.slot_rungs().items()}
    finally:
        packs.DECK = orig


class TheRungChip(unittest.TestCase):
    def test_a_topic_chip_shows_the_slot_topic_a_chipless_slot_its_rung_and_step(self):
        p4, p5 = (next(s for s in SLOTS if s["id"] == i) for i in ("bed-1", "bed-2"))
        self.assertEqual(p5.get("chip"), "topic", "bed-2 re-types its chip -- the topic arm cannot establish")
        self.assertIsNone(p4.get("chip"), "bed-1 carries a chip -- the fallback arm cannot establish")
        labels = rung_labels(DECK_PATH)
        self.assertEqual(labels["bed-2"], p5["topic"])
        self.assertEqual(labels["bed-1"], f"{p4['rung']} · {p4['step']}")

    def test_a_chip_that_re_types_the_topic_is_refused(self):
        deck = json.loads(DECK_PATH.read_text(encoding="utf-8"))
        p5 = next(s for s in deck["slots"] if s["id"] == "bed-2")
        p5["chip"] = p5["topic"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "deck.json"
            path.write_text(json.dumps(deck), encoding="utf-8")
            with self.assertRaises(SystemExit) as caught:
                rung_labels(path)
        self.assertIn('is not "topic"', str(caught.exception))

if __name__ == "__main__":
    unittest.main()
