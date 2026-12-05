"""merge2.py files a pass-2 return as-is, prints what the outline still owes."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import merge2  # noqa: E402

FRAGMENT = {"id": "plot-1-03", "kind": "compare", "title": "t", "left": {"head": "x"}}


class Merge2Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "slides"
        self.outline = self.tmp / "outline.json"
        ids = ("plot-1-01", "plot-1-02", "plot-1-03")
        self.outline.write_text(json.dumps({"slides": [{"id": i} for i in ids]}))

    def run_merge(self, ret) -> tuple[int, str]:
        src = self.tmp / "ret.json"
        src.write_text(ret if isinstance(ret, str) else json.dumps(ret))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = merge2.main(
                [str(src), "--outline", str(self.outline), "--out", str(self.out)]
            )
        return code, buf.getvalue()

    def test_fragment_filed_verbatim(self):
        code, _ = self.run_merge({"slot": "plot-1", "slides": [FRAGMENT]})
        self.assertEqual(code, 0)
        self.assertEqual(
            (self.out / "plot-1-03.json").read_text(encoding="utf-8"),
            json.dumps(FRAGMENT, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        )

    def test_owed_prints(self):
        slides = [{"id": "plot-1-01"}, {"id": "plot-1-02"}]
        code, out = self.run_merge({"slot": "plot-1", "slides": slides})
        self.assertEqual(code, 0)
        self.assertIn("filed 2 -> ", out)
        self.assertIn("owed: plot-1-03\n", out)
        _, out = self.run_merge({"slot": "plot-1", "slides": [FRAGMENT]})
        self.assertIn("owed: none\n", out)

    def test_no_id_not_filed(self):
        code, out = self.run_merge({"slot": "plot-1", "slides": [{"kind": "quote"}]})
        self.assertEqual(code, 0)
        self.assertIn("entry 1 · no id, not filed", out)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_bad_json_writes_nothing(self):
        code, out = self.run_merge('{"slot": "plot-1", "slides": [')
        self.assertEqual(code, 1)
        self.assertIn("nothing filed", out)
        self.assertFalse(self.out.exists())

    def test_refile_overwrites(self):
        self.run_merge({"slot": "plot-1", "slides": [FRAGMENT]})
        second = {**FRAGMENT, "title": "t2"}
        self.run_merge({"slot": "plot-1", "slides": [second]})
        filed = json.loads((self.out / "plot-1-03.json").read_text(encoding="utf-8"))
        self.assertEqual(filed["title"], "t2")


if __name__ == "__main__":
    unittest.main()
