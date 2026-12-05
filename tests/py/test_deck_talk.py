"""build_spec.talk_track: a drawn atom owes spoken
notes, the other kinds do not; a line sample-root's MACHINE_NOTE matches reds on any kind, a divider's
via build()'s own sweep."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec as b  # noqa: E402
import content_root  # noqa: E402

DECK_PATH = content_root.ROOT / "content" / "deck.json"

SLIDES = [
    {"kind": "atom", "stem": "x", "notes": []},
    {"kind": "atom", "stem": "x", "notes": ["  "]},
    {"kind": "atom", "stem": "x", "notes": ["say this"]},
    *({"kind": k, "stem": "x", "notes": []} for k in ("divider", "todo", "hole")),
    {"kind": "divider", "stem": "x", "notes": ["sample-machine: state_rows"]},
    {"kind": "atom", "stem": "x", "notes": ["sample-machine: from bed-2.json"]},
    {
        "kind": "atom",
        "stem": "x",
        "notes": [
            "The note said the beans went in on the third.",
            "Not a sample-machine: line, it only names one.",
        ],
    },
]


def _run():
    # Sibling test modules reassign these shared build_spec globals to their own fixtures at import;
    # pin every one this suite reads (build() reads DECK for its deck_src) so the result is
    # discovery-order-independent.
    b.DECK = DECK_PATH
    b.load_authored = lambda: (
        {
            "drawn": {
                "kind": "atom",
                "body": [],
                "visual": {
                    "form": "callout",
                    "params": {"line": "alpha", "tag": "beta", "supports": ["alpha"]},
                },
            },
            "hole": {
                "kind": "atom",
                "body": [],
                "visual": {"form": "no_such_form", "params": {}},
            },
        },
        {},
    )

    def fm(t):
        return {"title": t, "level": 1, "minutes": 1, "notes": []}

    def atom(s):
        return {
            "stem": s,
            "frontmatter": fm("t"),
            "prose": "alpha beta",
            "evidence": "",
        }

    slot = {
        "id": "s",
        "title": "t",
        "atoms": [atom("drawn"), atom("hole")],
        "sections": [],
    }
    talk = [b.talk_track(s) for s in SLIDES]
    built = sorted(b.build([slot], {"s"})[2])
    # talk_track never sees a divider (build assembles it after the per-atom loop): only the
    # post-assembly sweep can red this one. Restore head so the stub never bleeds into a sibling.
    orig_head = b.head
    b.head = lambda container, atoms: {
        "kind": "divider",
        "title": "t",
        "notes": ["sample-machine: x"],
    }
    try:
        divider = b.build([slot], {"s"})[2].get("divider", [])
    finally:
        b.head = orig_head
    return {"build": built, "talk": talk, "divider": divider}


# Snapshot the shared build_spec globals this suite stubs, then restore after the module-level
# fixture so no stub leaks into a sibling suite (all run in one interpreter under `discover`).
_ORIG = (b.DECK, b.load_authored)
try:
    OUT = _run()
finally:
    (b.DECK, b.load_authored) = _ORIG


class DeckTalkTrack(unittest.TestCase):
    def test_build_folds_the_finding_for_a_drawn_atom_never_for_a_hole(self):
        self.assertEqual(OUT["build"], ["drawn"])

    def test_an_atom_slide_with_no_spoken_notes_is_a_problem(self):
        self.assertEqual(OUT["talk"][0], ["no talk track: x"])
        self.assertEqual(OUT["talk"][1], ["no talk track: x"])

    def test_an_atom_slide_with_notes_passes(self):
        self.assertEqual(OUT["talk"][2], [])

    def test_divider_todo_and_hole_slides_are_exempt(self):
        self.assertEqual(OUT["talk"][3:6], [[], [], []])

    def test_a_machine_tag_line_is_a_problem_on_any_kind(self):
        self.assertEqual(
            OUT["talk"][6], ["machine line in notes: x: sample-machine: state_rows"]
        )
        self.assertEqual(
            OUT["talk"][7],
            ["machine line in notes: x: sample-machine: from bed-2.json"],
        )

    def test_a_machine_tag_on_a_dividers_notes_reds_the_build_named_for_divider(self):
        self.assertEqual(
            OUT["divider"], ["machine line in notes: divider: sample-machine: x"]
        )

    def test_an_atom_whose_notes_are_two_spoken_lines_stays_green(self):
        self.assertEqual(OUT["talk"][8], [])


if __name__ == "__main__":
    unittest.main()
