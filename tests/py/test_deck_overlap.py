"""The proof.py text-on-text gate: grid.ink_overlap (drawn word lines of two shapes that intersect
collide; lines stacked, leading touching, do not), grid.ink_collisions (every pair, not neighbours),
grid.paired (a PDF one page short is refused), and build_gate's exit code through .venv's python."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENVPY = ROOT / ".venv/bin/python"
sys.path.insert(0, str(ROOT / "scripts/deck"))

from grid import ink_collisions, ink_overlap, paired  # noqa: E402

# Builds a one-slide deck of two text boxes, B at argv[2]in from the top, feeds build_gate a
# hand-made pdftotext page (argv[3] pages of it), and exits with build_gate's own return code.
GATE = """
import sys
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches
sys.path.insert(0, "scripts/deck")
import proof
d, b_top, n_pages = Path(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
prs = Presentation()
slide = prs.slides.add_slide(prs.slide_layouts[6])
for name, top in (("A", 1.0), ("B", b_top)):
    box = slide.shapes.add_textbox(Inches(1), Inches(top), Inches(3), Inches(1))
    box.name, box.text_frame.text = name, name + "word"
prs.save(d / "x.pptx")
(d / "x.pdf").write_bytes(b"stub")
words = [("Aword", 80, 80, 200, 110), ("Bword", 80, b_top * 72 + 8, 200, b_top * 72 + 38)]
proof.bbox_pages = lambda pdf: [(720.0, 540.0, words)] * n_pages
raise SystemExit(proof.build_gate(d / "x.pptx", 99, d))
"""


def word(y: float) -> list[tuple]:
    return [("w", 10.4, y, 11.0, y + 0.40)]


class InkOverlap(unittest.TestCase):
    def test_two_lines_drawn_over_each_other_collide(self):
        # A footer line at 8.87in over a caption line at 8.80in, same column.
        footer = [("Each", 10.4, 8.87, 11.0, 9.27)]
        caption = [("From", 10.4, 8.80, 11.2, 9.20)]
        self.assertGreater(ink_overlap(footer, caption), 0.02)

    def test_stacked_lines_whose_leading_touches_do_not(self):
        # Line boxes meet at 9.0in and even overlap by 0.03in of leading: no ink collides.
        above = [("Each", 10.4, 8.60, 11.0, 9.03)]
        below = [("From", 10.4, 9.00, 11.2, 9.40)]
        self.assertEqual(ink_overlap(above, below), 0.0)


class InkCollisions(unittest.TestCase):
    def test_two_shapes_drawn_over_each_other_name_both(self):
        hits = ink_collisions({"footer": word(8.87), "caption": word(8.80)})
        self.assertEqual([(a, b) for a, b, _ in hits], [("caption", "footer")])

    def test_first_and_third_of_three_collide(self):
        # b sits clear between them in key order: a neighbour-only pairing never compares a with c.
        hits = ink_collisions({"a": word(1.0), "b": word(5.0), "c": word(1.05)})
        self.assertEqual([(a, b) for a, b, _ in hits], [("a", "c")])

    def test_stacked_shapes_do_not(self):
        self.assertEqual(
            ink_collisions({"a": word(1.0), "b": word(1.40), "c": word(1.80)}), []
        )


class Paired(unittest.TestCase):
    def test_a_pdf_one_page_short_is_refused_naming_both_counts(self):
        with self.assertRaises(SystemExit) as e:
            paired(["s1", "s2", "s3"], ["p1", "p2"], "deck.pdf")
        self.assertIn("2 page(s)", str(e.exception))
        self.assertIn("3 slide(s)", str(e.exception))

    def test_one_page_per_slide_pairs_in_order(self):
        self.assertEqual(
            paired(["s1", "s2"], ["p1", "p2"], "deck.pdf"), [("s1", "p1"), ("s2", "p2")]
        )


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class BuildGate(unittest.TestCase):
    def gate(self, b_top: float, pages: int) -> subprocess.CompletedProcess:
        d = tempfile.mkdtemp(prefix="deck-overlap-")
        return subprocess.run(
            [str(VENVPY), "-c", GATE, d, str(b_top), str(pages)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_text_drawn_over_text_fails_the_build(self):
        p = self.gate(1.0, 1)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("'A' and 'B' draw text over each other", p.stdout)

    def test_stacked_text_passes_the_build(self):
        p = self.gate(2.0, 1)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("0 text-on-text collision(s)", p.stdout)

    def test_a_short_pdf_fails_the_build(self):
        p = self.gate(2.0, 0)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("0 page(s), the deck has 1 slide(s)", p.stderr)


if __name__ == "__main__":
    unittest.main()
