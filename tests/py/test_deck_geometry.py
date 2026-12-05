"""geometry.verify over a deck of the four whiteboard forms rendered here: clean exits 0; a shifted
column node, or renamed stamps under --min-slides=4, exit 1 naming what broke."""

import contextlib
import functools
import io
import json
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

import geometry  # noqa: E402

FORMS = ("steps_rail", "loop_split", "two_paths", "flow_verdict")


@functools.cache
def fixture():
    """One `visual` slide per whiteboard form, params from examples/forms-smoke.json."""
    d = Path(tempfile.mkdtemp(prefix="deck-geometry-"))
    params = json.loads(
        (ROOT / "examples/forms-smoke.json").read_text(encoding="utf-8")
    )
    face = {"rung": 1, "rung_total": 4, "notes": ["say"]}
    slides = [
        {
            "kind": "visual",
            "id": f"board-{i}",
            "title": "T",
            **face,
            "visual": {"form": f, "params": params[f]},
        }
        for i, f in enumerate(FORMS, 1)
    ]
    (d / "spec.json").write_text(
        json.dumps({"tier": "S", "slides": slides}), encoding="utf-8"
    )
    p = subprocess.run(
        [
            str(VENVPY),
            "-B",
            "scripts/deck/render.py",
            str(d / "spec.json"),
            str(d / "deck.pptx"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-600:]
    return d / "deck.pptx"


def run(deck, min_slides=1):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = geometry.verify(str(deck), min_slides)
    return code, out.getvalue()


def shifted():
    """Shift one column node's <a:off> x by +20 grid px (228600 EMU) inside the zip. Asserts
    the substitution changed bytes, so a renamed shape or a moved anchor fails HERE rather than
    greening the test vacuously."""
    out = Path(tempfile.mkdtemp(prefix="deck-geometry-")) / "shifted.pptx"
    target = "node:two_paths:1:c1of3"
    with zipfile.ZipFile(fixture()) as z:
        names = z.namelist()
        datas = {n: z.read(n) for n in names}
    hit = next(
        (
            n
            for n in names
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)
            and target.encode() in datas[n]
        ),
        None,
    )
    assert hit, f"no slide carries {target}"
    xml = datas[hit].decode("utf-8")
    m = re.compile(r'<a:off x="(\d+)"').search(xml, xml.index(target))
    assert m, "no <a:off> after the shape name"
    new = xml[: m.start(1)] + str(int(m.group(1)) + 228600) + xml[m.end(1) :]
    assert new != xml, "mutation changed nothing"
    datas[hit] = new.encode("utf-8")
    with zipfile.ZipFile(out, "w") as z:
        for n in names:
            z.writestr(n, datas[n])
    return out


def unstamped():
    """Rename every stamp prefix (node: -> nodx:, edge: -> edgx:) in every slide, so the
    verifier sees zero stamped slides. Asserts bytes actually changed, so a fixture that lost
    its stamps fails HERE instead of greening the min-slides test."""
    out = Path(tempfile.mkdtemp(prefix="deck-geometry-")) / "unstamped.pptx"
    changed = False
    with zipfile.ZipFile(fixture()) as zi, zipfile.ZipFile(out, "w") as zo:
        for n in zi.namelist():
            d = zi.read(n)
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", n):
                nd = d.replace(b"node:", b"nodx:").replace(b"edge:", b"edgx:")
                changed = changed or nd != d
                d = nd
            zo.writestr(n, d)
    assert changed, "mutation was a no-op: no stamps found to rename"
    return out


class DeckGeometryVerify(unittest.TestCase):
    def test_clean_fixture_exits_0_and_counts_all_four_forms(self):
        code, out = run(fixture())
        self.assertEqual(code, 0, out)
        self.assertIn("4 slide(s)", out)
        self.assertIn("columns on the formula", out)

    def test_a_node_shifted_off_its_column_exits_1_naming_slide_and_shape(self):
        code, out = run(shifted())
        self.assertEqual(code, 1, out)
        self.assertIn(
            "slide 3 shape node:two_paths:1:c1of3: column left off the formula", out
        )
        # The same shift also strands the edge that landed on the node.
        self.assertIn(
            "slide 3 shape edge:two_paths:0:1: endpoint misses node:two_paths:1", out
        )

    def test_the_fixture_clears_min_slides_4(self):
        code, out = run(fixture(), min_slides=4)
        self.assertEqual(code, 0, out)
        self.assertIn("4 slide(s)", out)

    def test_a_deck_whose_stamps_were_renamed_exits_1_on_the_vacuity_floor(self):
        code, out = run(unstamped(), min_slides=4)
        self.assertEqual(code, 1, out)
        self.assertIn("geometry: only 0 stamped slide(s), expected >= 4", out)


if __name__ == "__main__":
    unittest.main()
