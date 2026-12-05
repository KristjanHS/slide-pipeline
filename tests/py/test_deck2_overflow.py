"""spec2.split measured with render's own fit predicate at GRID_MIN_PT, and proof.py --render: four
renders of one deck at once all land. Spawns .venv's python (python-pptx); the render cases need
soffice."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENVPY = ROOT / ".venv/bin/python"
DECK = ROOT / "scripts/deck"
FIXTURE = ROOT / "examples/sample-deck/spec.json"
LINE = "The agent reads the whole repo before it writes a line of code, so the brief sets the scope. "
# Prints [pieces, the pt draw_body picks for the whole body, T_BODY] for the entry on argv[1].
SPLIT = """
import json, sys
sys.path[:0] = ["scripts/deck", "scripts/deck2"]
import spec2
entry, tier = json.loads(sys.argv[1]), sys.argv[2]
pieces, problems = spec2.split(entry, spec2.floor_fits(tier))
r = spec2._render(tier)
_, _, w, h = r.body_box()
b = entry["body"]
pt, _ = r._grid_fit(b, w, r._body_h(b, h), False, start=r.T_BODY, stacked=True)
print(json.dumps([pieces, problems, pt, r.T_BODY]))
"""


def text_visual(reps: int) -> tuple[dict, str]:
    spec = json.loads(FIXTURE.read_text(encoding="utf-8"))
    base = next(e for e in spec["slides"] if e["kind"] == "text_visual")
    return {**base, "body": [LINE * reps] * 4}, spec["tier"]


def run(*argv) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)


def split(entry: dict, tier: str):
    p = run(str(VENVPY), "-c", SPLIT, json.dumps(entry), tier)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class Overflow(unittest.TestCase):
    def test_shrink_before_split(self):
        pieces, problems, pt, t_body = split(*text_visual(2))
        self.assertLess(pt, t_body, "fixture must need a shrink")
        self.assertEqual((len(pieces), problems), (1, []))

    def test_subtitle_shrinks_the_fit_box(self):
        # The longest body that fits plain must not fit once a subtitle pushes the box down.
        entry, tier = text_visual(1)
        probe = """
import json, sys
sys.path[:0] = ["scripts/deck", "scripts/deck2"]
import spec2
e, tier, line = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3]
fits, sub = spec2.floor_fits(tier), {**e, "subtitle": "s"}
n = 1
while fits([line * (n + 1)], e):
    n += 1
print(json.dumps([fits([line * n], e), fits([line * n], sub)]))
"""
        p = run(str(VENVPY), "-c", probe, json.dumps(entry), tier, LINE)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), [True, False])

    def test_overflow_builds(self):
        entry, tier = text_visual(8)
        pieces, problems, _, _ = split(entry, tier)
        d = Path(tempfile.mkdtemp(prefix="deck2-overflow-"))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        spec, pptx = d / "spec.json", d / "x.pptx"
        spec.write_text(json.dumps({"tier": tier, "slides": pieces}), encoding="utf-8")
        for argv in (
            (DECK / "render.py", spec, pptx),
            (DECK / "proof.py", "--render", pptx, d / "render"),
            (DECK / "proof.py", "--build", pptx, "0", d / "render"),
        ):
            p = run(str(VENVPY), *map(str, argv))
            self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-800:])
        self.assertEqual(([len(x["body"]) for x in pieces], problems), ([3, 1], []))



@unittest.skipUnless(
    VENVPY.exists() and shutil.which("soffice"), "needs .venv and soffice"
)
class ConcurrentRender(unittest.TestCase):
    def test_four_renders_at_once_all_land(self):
        d = Path(tempfile.mkdtemp(prefix="deck2-concurrent-"))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        pptx = d / "one.pptx"
        make = "from pptx import Presentation; import sys; p = Presentation(); "
        make += "p.slides.add_slide(p.slide_layouts[6]); p.save(sys.argv[1])"
        self.assertEqual(run(str(VENVPY), "-c", make, str(pptx)).returncode, 0)
        procs = [
            subprocess.Popen(
                [
                    str(VENVPY),
                    str(DECK / "proof.py"),
                    "--render",
                    str(pptx),
                    str(d / f"r{i}"),
                ],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            for i in range(4)
        ]
        outs = [p.communicate()[0] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0] * 4, "\n".join(outs))


if __name__ == "__main__":
    unittest.main()
