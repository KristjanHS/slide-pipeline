"""validate.py structural arm over the sample deck rendered here, clean and mutated."""

import contextlib
import functools
import io
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENVPY = ROOT / ".venv/bin/python"
sys.path.insert(0, str(ROOT / "scripts/deck"))

import validate  # noqa: E402

SPEC = ROOT / "examples/sample-deck/spec.json"


@functools.cache
def deck():
    out = Path(tempfile.mkdtemp(prefix="deck-validate-")) / "sample.pptx"
    p = subprocess.run(
        [str(VENVPY), "-B", "scripts/deck/render.py", str(SPEC), str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-600:]
    return out


def run(deck):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = validate.validate(str(deck), structural_only=True)
    return code, out.getvalue()


def mutated(part, pattern, replacement):
    # A no-op substitution fails loudly instead of passing as a clean deck.
    out = Path(tempfile.mkdtemp(prefix="deck-validate-")) / "mutated.pptx"
    with zipfile.ZipFile(deck()) as zi, zipfile.ZipFile(out, "w") as zo:
        for n in zi.namelist():
            d = zi.read(n)
            if n == part:
                new = re.sub(pattern.encode(), replacement.encode(), d, count=1)
                assert new != d, "mutation was a no-op: " + part
                d = new
            zo.writestr(n, d)
    return out


class Structural(unittest.TestCase):
    def test_sample_deck_clean(self):
        code, out = run(deck())
        self.assertEqual(code, 0)
        self.assertRegex(out, r"validate: \d+ XML part\(s\) clean \(structural\)")

    def test_dangling_rid(self):
        code, out = run(mutated("ppt/presentation.xml", 'r:id="rId7"', 'r:id="rId999"'))
        self.assertEqual(code, 1)
        self.assertIn("ppt/presentation.xml: dangling id='rId999' on <sldId>", out)

    def test_duplicate_layout_id(self):
        code, out = run(
            mutated(
                "ppt/slideMasters/slideMaster1.xml",
                'id="2147483650"',
                'id="2147483649"',
            )
        )
        self.assertEqual(code, 1)
        self.assertIn("duplicate sldLayoutId id=2147483649", out)

    def test_relationship_target_missing(self):
        code, out = run(
            mutated(
                "ppt/slides/_rels/slide1.xml.rels",
                r"slideLayout\d+\.xml",
                "slideLayout99.xml",
            )
        )
        self.assertEqual(code, 1)
        self.assertIn(
            "rId1 targets missing part ppt/slideLayouts/slideLayout99.xml", out
        )

    def test_corrupted_root_namespace(self):
        # Before the fix, an unmapped root xmlns was silently skipped and validated clean.
        code, out = run(
            mutated(
                "ppt/slides/slide3.xml",
                "presentationml/2006/main",
                "presentationml/2006/mainX",
            )
        )
        self.assertEqual(code, 1)
        self.assertIn(
            "ppt/slides/slide3.xml: no vendored schema for root namespace "
            "http://schemas.openxmlformats.org/presentationml/2006/mainX",
            out,
        )

    def test_dropped_content_types_override(self):
        # The generic xml Default does not cover a slide part.
        code, out = run(
            mutated(
                "[Content_Types].xml",
                r'<Override [^>]*/ppt/slides/slide1\.xml"[^>]*/>',
                "",
            )
        )
        self.assertEqual(code, 1)
        self.assertIn("ppt/slides/slide1.xml: no [Content_Types] Override", out)


if __name__ == "__main__":
    unittest.main()
