"""render's _fit seam reports an overflow at the floor, and pt_diff names a pt change;
spawns .venv's python (python-pptx), so it skips where .venv is absent."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENVPY = ROOT / ".venv/bin/python"
DECK = ROOT / "scripts/deck"
WORDS = "the morning bake decides what the counter offers "
# Prints [pt, tight, ok, start, GRID_MIN_PT] for _fit over argv[1] in a 2.0 x 0.6 in cell.
FIT = """
import json, sys
sys.path[:0] = ["scripts/deck"]
import render as r
print(json.dumps([*r._fit([sys.argv[1]], 2.0, 0.6, False, start=r.T_DIAG), r.T_DIAG, r.GRID_MIN_PT]))
"""
# Writes a one-box deck at argv[2] pt to argv[1].
ONE_BOX = """
import sys
from pptx import Presentation
from pptx.util import Inches, Pt
prs = Presentation()
s = prs.slides.add_slide(prs.slide_layouts[6])
tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
tb.name = "label-a"
tb.text_frame.text = "a label"
tb.text_frame.paragraphs[0].runs[0].font.size = Pt(int(sys.argv[2]))
prs.save(sys.argv[1])
"""


# Prints [run pt, margin_left EMU, misses, T_DIAG] for box(label=argv[1], fit=argv[2]) in 2.0 x 0.6 in.
BOX = """
import json, sys
sys.path[:0] = ["scripts/deck"]
import render as r
s = r._blank_deck().slides.add_slide(r._blank_deck().slide_layouts[6])
b = r.box(s, 0, 0, 2.0, 0.6, sys.argv[1], fit=sys.argv[2] == "1")
run = b.text_frame.paragraphs[0].runs[0]
print(json.dumps([run.font.size.pt, b.text_frame.margin_left, [m[-1] for m in r._FIT_MISSES], r.T_DIAG]))
"""
# Prints [pt, tight, ok] for _fit of argv[1] in 3.0 x 0.5 in at start=float(argv[2]), no margins.
FIT_AT = """
import json, sys
sys.path[:0] = ["scripts/deck"]
import render as r
print(json.dumps(list(r._fit([sys.argv[1]], 3.0, 0.5, False, start=float(sys.argv[2]), margins=False))))
"""
# Prints [[run pt...], start, floor, misses] for text() of one two-run paragraph (argv[1] twice) in 3.0 x 1.0 in.
TEXT = """
import json, sys
sys.path[:0] = ["scripts/deck"]
import render as r
prs = r._blank_deck()
s = prs.slides.add_slide(prs.slide_layouts[6])
st = {"size": r.T_DIAG, "face": r.BODY_FONT}
tb = r.text(s, 0, 0, 3.0, 1.0, [[(sys.argv[1], st), (" " + sys.argv[1], {**st, "bold": True})]])
print(json.dumps([[run.font.size.pt for run in tb.text_frame.paragraphs[0].runs], r.T_DIAG, r.GRID_MIN_PT, len(r._FIT_MISSES)]))
"""
FIXTURE = ROOT / "examples/sample-deck/spec.json"


def box(label: str, fit: bool) -> list:
    p = run(str(VENVPY), "-B", "-c", BOX, label, "1" if fit else "0")
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def render_one(
    field: str, value, kind: str = "text_visual"
) -> tuple[subprocess.CompletedProcess, bool]:
    """render.py over the fixture's first `kind` slide alone, `field` replaced by `value`."""
    spec = json.loads(FIXTURE.read_text(encoding="utf-8"))
    e = next(x for x in spec["slides"] if x["kind"] == kind)
    d = Path(tempfile.mkdtemp(prefix="label-fit-"))
    (d / "spec.json").write_text(
        json.dumps({"tier": spec["tier"], "slides": [{**e, field: value}]}),
        encoding="utf-8",
    )
    p = run(
        str(VENVPY),
        "-B",
        str(DECK / "render.py"),
        str(d / "spec.json"),
        str(d / "x.pptx"),
    )
    return p, (d / "x.pptx").exists()


def run(*argv) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)


def fit(label: str) -> list:
    p = run(str(VENVPY), "-B", "-c", FIT, label)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class Fit(unittest.TestCase):
    def test_fit_ok_false_past_floor(self):
        pt, tight, ok, _, floor = fit(WORDS * 12)
        self.assertEqual((pt, tight, ok), (floor, True, False))

    def test_fit_ok_at_start(self):
        pt, tight, ok, start, _ = fit("short")
        self.assertEqual((pt, tight, ok), (start, False, True))

    def test_fit_below_floor_measures_at_start(self):
        p = run(str(VENVPY), "-B", "-c", FIT_AT, "ok", "10")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), [10, True, True])

    def test_fit_float_start_rounds(self):
        p = run(str(VENVPY), "-B", "-c", FIT_AT, "ok", "22.0")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)[0], 22)

    def test_text_shrinks_runs(self):
        p = run(str(VENVPY), "-B", "-c", TEXT, WORDS)
        self.assertEqual(p.returncode, 0, p.stderr)
        sizes, start, floor, misses = json.loads(p.stdout)
        self.assertEqual(misses, 0)
        self.assertEqual(len(sizes), 2)
        for pt in sizes:
            self.assertTrue(floor <= pt < start, (pt, start, floor))

    def test_pt_diff_names_a_change(self):
        d = Path(tempfile.mkdtemp(prefix="pt-diff-"))
        a, b = d / "a.pptx", d / "b.pptx"
        for path, pt in ((a, 20), (b, 18)):
            p = run(str(VENVPY), "-c", ONE_BOX, str(path), str(pt))
            self.assertEqual(p.returncode, 0, p.stderr)
        p = run(str(VENVPY), "-B", str(DECK / "pt_diff.py"), str(a), str(b))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("slide 0 label-a: 20 → 18 pt", p.stdout)
        self.assertIn("total: 1 shape(s) changed", p.stdout)


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class BoxFit(unittest.TestCase):
    LONG = "the baker reads every order before it bakes"

    def test_long_label_shrinks(self):
        pt, _, misses, start = box(self.LONG, True)
        self.assertLess(pt, start)
        self.assertGreaterEqual(pt, 12)
        self.assertEqual(misses, [])

    def test_fit_false_keeps_size(self):
        pt, _, misses, start = box(self.LONG, False)
        self.assertEqual((pt, misses), (start, ["fixed"]))

    def test_fitting_label_keeps_size(self):
        pt, margin, misses, start = box("short", True)
        self.assertEqual((pt, misses), (start, []))
        self.assertGreater(margin, 0, "a label that fits keeps the default margins")

    def test_floor_overflow_refuses(self):
        p, wrote = render_one("body", [WORDS * 40] * 4)
        self.assertEqual(p.returncode, 1, p.stdout[-600:] + p.stderr[-600:])
        self.assertRegex(
            p.stdout,
            r'label-fit: slide 0 \S+: "the morning bake.*" does not fit .*in at 12pt \(floor\)',
        )
        self.assertFalse(wrote)

    def test_long_title_refuses(self):
        p, wrote = render_one("title", "a title far too long for its line " * 10)
        self.assertEqual(p.returncode, 1, p.stdout[-600:] + p.stderr[-600:])
        self.assertRegex(
            p.stdout, r'label-fit: slide 0 \S+: "a title far too long.*\(fixed\)'
        )
        self.assertFalse(wrote)

    def test_bulleted_statement_overflow_refuses(self):
        p, wrote = render_one("bullets", [(WORDS * 5)[:200]] * 20, kind="statement")
        self.assertEqual(p.returncode, 1, p.stdout[-600:] + p.stderr[-600:])
        self.assertRegex(
            p.stdout,
            r'label-fit: slide 0 q3-headline: "Bread held, pastry grew\..*" '
            r"does not fit .*\(floor\)",
        )
        self.assertFalse(wrote)


# Prints [[top, bottom] in EMU] of each step box d_steps_rail draws for argv[1] steps.
RAIL = """
import json, sys
sys.path[:0] = ["scripts/deck"]
import render as r
prs = r._blank_deck()
s = prs.slides.add_slide(prs.slide_layouts[6])
n = int(sys.argv[1])
p = {"header": "h", "steps": [f"step {i}" for i in range(n)], "outcome": "o", "outcome_label": "l"}
r.d_steps_rail(s, p, r.M, r.CONTENT_Y)
print(json.dumps([[b.top, b.top + b.height] for b in s.shapes
                  if b.name.startswith("node:steps_rail:") and int(b.name.split(":")[2]) < n]))
"""


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class StepsRailSpacing(unittest.TestCase):
    def test_five_and_six_step_rails_leave_air_between_boxes(self):
        for n in (5, 6):
            p = run(str(VENVPY), "-B", "-c", RAIL, str(n))
            self.assertEqual(p.returncode, 0, p.stderr)
            boxes = json.loads(p.stdout)
            self.assertEqual(len(boxes), n)
            for (_, bottom), (top, _) in zip(boxes, boxes[1:]):
                self.assertLess(bottom, top, f"{n}-step rail boxes overlap")


if __name__ == "__main__":
    unittest.main()
