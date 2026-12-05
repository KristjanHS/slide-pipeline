"""The sample deck covers every composed kind, the canvas form and a divider line; the render +
reconcile half spawns .venv's python, the coverage half is stdlib."""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import receipt  # noqa: E402

VENVPY = ROOT / ".venv/bin/python"
RENDER = ROOT / "scripts/deck/render.py"
FIXTURE = ROOT / "examples/sample-deck/spec.json"
NEW = ("statement", "text_visual", "quote", "visual", "compare")


def load():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class Coverage(unittest.TestCase):
    def test_tier_is_s_and_every_new_kind_appears(self):
        spec = load()
        self.assertEqual(spec["tier"], "S")
        kinds = {e["kind"] for e in spec["slides"]}
        self.assertTrue(set(NEW) <= kinds, sorted(set(NEW) - kinds))

    def test_one_canvas_form_and_one_divider_with_line(self):
        slides = load()["slides"]
        forms = [e["visual"]["form"] for e in slides if "visual" in e]
        self.assertIn("canvas", forms)
        self.assertTrue(
            any(e["kind"] == "divider" and e.get("line") for e in slides),
            "divider line",
        )

    def test_every_slide_carries_rung_and_id(self):
        for e in load()["slides"]:
            self.assertIsInstance(e.get("rung"), int, e.get("id"))
            self.assertIsInstance(e.get("rung_total"), int, e.get("id"))
            self.assertTrue(e.get("id"), e)

    def test_plain_line_small_lines_appear(self):
        # A PLAIN LINE's two small grey lines, so render-fit and overlap gate them here.
        slides = load()["slides"]
        self.assertTrue(any(e.get("subtitle") for e in slides), "subtitle")
        self.assertTrue(
            any(e["kind"] == "statement" and e.get("closing_note") for e in slides),
            "statement closing_note",
        )


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class Render(unittest.TestCase):
    def test_fixture_renders_and_its_receipt_reconciles(self):
        d = Path(tempfile.mkdtemp(prefix="deck2-smoke-"))
        out, rec = d / "x.pptx", d / "x.receipt.json"
        run = subprocess.run(
            [str(VENVPY), str(RENDER), str(FIXTURE), str(out), f"--receipt={rec}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        rows = json.loads(rec.read_text(encoding="utf-8"))
        self.assertEqual(len(rows), len(load()["slides"]))
        for r in rows:
            self.assertGreaterEqual(r["drawer_shapes"], 1, r["kind"])
        self.assertEqual(
            [r["form"] for r in rows if r["kind"] == "visual"], ["callout", "canvas"]
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = receipt.reconcile(str(FIXTURE), str(rec))
        self.assertEqual(code, 0, buf.getvalue())


if __name__ == "__main__":
    unittest.main()
