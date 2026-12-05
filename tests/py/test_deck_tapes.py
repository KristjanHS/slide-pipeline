"""build_spec.build with `tapes`: a sample-root atom, authored drawable and given reveal steps,
becomes one build slide per step via build_reveals; the same atom untaped stays one atom slide."""

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import content_root  # noqa: E402
import packs  # noqa: E402
import parse_deck  # noqa: E402

STEM = "watering--the-wettest-week-is-not-the-thirstiest"
AUTHORED = {
    "kind": "atom",
    "body": ["Two logs, two rankings"],
    "visual": {
        "form": "callout",
        "params": {"tag": "rain", "line": "two lists", "supports": ["few overlap"]},
    },
}
STEPS = [
    [["say", "rain first"]],
    [["cmd", "log"], ["exit", "0"]],
    [["say", "then water"]],
]


def _build(tapes):
    # A freshly executed build_spec: siblings stub the shared module's load_authored at import.
    spec = importlib.util.spec_from_file_location(
        "build_spec_pristine_tapes", ROOT / "scripts/deck/build_spec.py"
    )
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    # sample-root's own entry for STEM is a venn hole, so the atom is authored drawable here
    b.load_authored = lambda: ({STEM: AUTHORED}, {STEM: "test"})
    md = content_root.ROOT / f"content/atoms/{STEM}.md"
    atom = parse_deck.parse_atom(STEM, md.read_text(encoding="utf-8").splitlines())
    parsed = [
        {"id": "bed-2", "title": "Water, then look", "atoms": [atom], "sections": []}
    ]
    content = content_root.ROOT / "content"
    with (
        mock.patch.object(packs, "DECK", content / "deck.json"),
        mock.patch.object(packs, "LADDER", content / "rungs.json"),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        slides = b.build(parsed, {"bed-2"}, tapes=tapes)[0]["slides"]
    return [s for s in slides if s.get("stem") == STEM], atom


class TapedAtomBecomesBuildSlides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.taped, cls.atom = _build({STEM: STEPS})
        cls.plain, _ = _build(None)

    def test_one_build_slide_per_reveal_step(self):
        self.assertEqual([s["kind"] for s in self.taped], ["build"] * len(STEPS))
        self.assertEqual([s["reveal"] for s in self.taped], [1, 2, 3])

    def test_beats_accumulate_and_the_atom_title_rides_every_slide(self):
        self.assertEqual([len(s["beats"]) for s in self.taped], [1, 3, 4])
        self.assertEqual(self.taped[-1]["beats"], [b for step in STEPS for b in step])
        title = self.atom["frontmatter"]["title"]
        self.assertTrue(all(s["title"] == title for s in self.taped))

    def test_untaped_the_same_atom_is_one_atom_slide(self):
        self.assertEqual([s["kind"] for s in self.plain], ["atom"])


if __name__ == "__main__":
    unittest.main()
