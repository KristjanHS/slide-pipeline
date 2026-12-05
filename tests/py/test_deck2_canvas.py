"""The canvas grammar (scripts/deck2), its drawer, and its isolation
from the old forms path. Render cases spawn .venv's python; the rest is stdlib."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.append(str(ROOT / "scripts/deck2"))  # scripts/deck keeps precedence

import canvas  # noqa: E402
import forms  # noqa: E402
import packs  # noqa: E402

VENVPY = ROOT / ".venv/bin/python"
RENDER = ROOT / "scripts/deck/render.py"
FACE = {"rung": 2, "rung_total": 6, "notes": ["say"]}


def node(nid, col, row, kind=None, label=None):
    """`kind` omitted on the first node: the grammar defaults it to `box`."""
    n = {
        "id": nid,
        "label": label if label is not None else nid.upper(),
        "col": col,
        "row": row,
    }
    return n | ({"kind": kind} if kind else {})


def valid():
    return {
        "nodes": [
            node("a", 0, 0),
            node("b", 1, 1, "ghost"),
            node("c", 3, 2, "verdict"),
        ],
        "edges": [
            {"from": "a", "to": "b", "label": "why"},
            {"from": "b", "to": "c", "dashed": True},
        ],
    }


def visual(params):
    return {
        "kind": "visual",
        "id": "visual-01",
        "title": "T",
        "caption": "c",
        **FACE,
        "visual": {"form": "canvas", "params": params},
    }


def render(slides):
    """(returncode, stderr, receipt rows or None, pptx path): render.py as a subprocess."""
    d = Path(tempfile.mkdtemp(prefix="deck2-canvas-"))
    spec, out, rec = d / "spec.json", d / "x.pptx", d / "x.receipt.json"
    spec.write_text(json.dumps({"slides": slides}), encoding="utf-8")
    run = subprocess.run(
        [str(VENVPY), str(RENDER), str(spec), str(out), f"--receipt={rec}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    rows = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else None
    return run.returncode, run.stderr, rows, out


class Grammar(unittest.TestCase):
    def test_constants(self):
        self.assertEqual((canvas.COLS, canvas.ROWS, canvas.NODES_MAX), (4, 3, 12))
        self.assertEqual(canvas.NODE_KINDS, ("box", "ghost", "verdict"))

    def test_valid_fixture_passes(self):
        self.assertEqual(canvas.params_problems(valid()), [])

    def red(self, mutate, fragment):
        p = valid()
        mutate(p)
        problems = canvas.params_problems(p)
        self.assertTrue(any(fragment in x for x in problems), (fragment, problems))

    def test_edge_naming_no_node(self):
        self.red(
            lambda p: p["edges"][0].update(to="zz"), "edge #0: to 'zz' names no node"
        )

    def test_col_out_of_range(self):
        self.red(lambda p: p["nodes"][0].update(col=4), "node 'a': col 4 outside 0-3")

    def test_row_out_of_range(self):
        self.red(lambda p: p["nodes"][0].update(row=-1), "node 'a': row -1 outside 0-2")

    def test_self_edge(self):
        self.red(
            lambda p: p["edges"][0].update(to="a"),
            "edge #0: from and to are both 'a' (self-edge)",
        )

    def test_two_nodes_same_cell(self):
        self.red(
            lambda p: p["nodes"][1].update(col=0, row=0),
            "node 'b': same cell (0, 0) as node 'a'",
        )

    def test_duplicate_id(self):
        self.red(lambda p: p["nodes"][1].update(id="a"), "node 'a': duplicate id")

    def test_empty_label(self):
        self.red(lambda p: p["nodes"][2].update(label=" "), "node 'c': empty label")

    def test_unknown_kind(self):
        self.red(
            lambda p: p["nodes"][0].update(kind="blob"), "node 'a': unknown kind 'blob'"
        )

    def test_over_nodes_max(self):
        self.red(
            lambda p: p["nodes"].extend(node(f"n{i}", i % 4, i % 3) for i in range(10)),
            "canvas has 13 nodes, cap 12",
        )

    def test_zero_nodes(self):
        self.assertEqual(canvas.params_problems({"nodes": []}), ["canvas has no nodes"])
        self.assertEqual(canvas.params_problems({}), ["canvas has no nodes"])


class Isolation(unittest.TestCase):
    """The old path never learns the form: no registry row, no routing/params line."""

    def test_registries_lack_canvas(self):
        for name in ("DRAWABLE", "WHEN", "REQUIRES", "OPTIONAL", "TOPOLOGY"):
            registry = getattr(forms, name)
            self.assertIn("callout", registry, name)  # the registry is real, not empty
            self.assertNotIn("canvas", registry, name)

    def test_pack_text_lacks_canvas(self):
        text = "\n".join(packs.routing_table() + packs.render_form_params())
        self.assertIn("| `callout` |", text)  # the text is the real table, not empty
        self.assertNotIn("canvas", text)


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class Drawer(unittest.TestCase):
    def test_three_node_canvas_draws_at_least_three_shapes(self):
        code, err, rows, out = render([visual(valid())])
        self.assertEqual(code, 0, err)
        self.assertEqual(rows[0]["form"], "canvas")
        self.assertGreaterEqual(rows[0]["drawer_shapes"], 3)
        self.assertEqual(rows[0]["params"], ["edges", "nodes"])
        probe = subprocess.run(
            [
                str(VENVPY),
                "-c",
                "import sys; sys.path.insert(0, 'scripts/deck'); import render\n"
                "from pptx import Presentation\n"
                f"prs = Presentation({str(out)!r})\n"
                "print(len(render._shapes_outside(prs, ['visual'])))\n"
                "print(sorted(s.name for s in prs.slides[0].shapes if ':canvas:' in s.name))",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        lines = probe.stdout.splitlines()
        self.assertEqual(lines[0], "0", "shapes outside the frame")
        self.assertEqual(
            lines[1],
            str(
                [
                    "chip:canvas:0",
                    "edge:canvas:0",
                    "edge:canvas:1",
                    "node:canvas:a",
                    "node:canvas:b",
                    "node:canvas:c",
                ]
            ),
        )

    def test_bad_params_refuse_naming_the_id(self):
        p = valid()
        p["edges"][0]["to"] = "zz"
        code, err, rows, _ = render([visual(p)])
        self.assertNotEqual(code, 0)
        self.assertIn("visual-01: canvas -- edge #0: to 'zz' names no node", err)
        self.assertIsNone(rows)

    def test_text_visual_dispatches_canvas_too(self):
        e = visual(valid()) | {
            "kind": "text_visual",
            "id": "text_visual-01",
            "body": ["a"],
        }
        e.pop("caption")
        code, err, rows, _ = render([e])
        self.assertEqual(code, 0, err)
        self.assertEqual((rows[0]["kind"], rows[0]["form"]), ("text_visual", "canvas"))
        self.assertGreaterEqual(rows[0]["drawer_shapes"], 3)


if __name__ == "__main__":
    unittest.main()
