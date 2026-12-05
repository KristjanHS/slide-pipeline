"""build_spec.build_reveals: an authored tape atom becomes N cumulative build slides, each carrying
the run so far, nothing removed."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

from build_spec import build_reveals  # noqa: E402

ENTRY = {
    "kind": "atom",
    "stem": "x",
    "title": "T",
    "evidence": "E",
    "notes": ["n"],
    "reveals": 3,
    "body": ["b"],
    "visual": {"form": "callout"},
}
STEPS = [
    [["say", "a"], ["exit", "0"]],
    [["cmd", "b"], ["exit", "1"]],
    [["say", "c"]],
]

OUT = build_reveals(ENTRY, STEPS)


class TapeRevealsBecomeCumulativeBuildSlides(unittest.TestCase):
    def test_n_reveal_steps_yield_n_build_slides_each_carrying_the_run_so_far(self):
        # one slide per reveal; the beats grow by one step and never shrink
        self.assertEqual([len(s["beats"]) for s in OUT], [2, 4, 5])
        # the last slide holds every earlier beat in order -- the whole run, nothing dropped
        self.assertEqual(
            OUT[-1]["beats"],
            [["say", "a"], ["exit", "0"], ["cmd", "b"], ["exit", "1"], ["say", "c"]],
        )
        # each is a single build slide with the atom's own title carried through
        self.assertTrue(
            all(
                s["kind"] == "build" and s["reveals"] == 1 and s["title"] == "T"
                for s in OUT
            )
        )


if __name__ == "__main__":
    unittest.main()
