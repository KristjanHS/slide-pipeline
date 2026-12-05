"""receipt.py reconcile on the invented
tests/fixtures/deck-receipt-* pair."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import receipt  # noqa: E402

SPEC = ROOT / "tests/fixtures/deck-receipt-spec.json"
RECEIPT = ROOT / "tests/fixtures/deck-receipt-receipt.json"


def reconcile(spec, rec):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = receipt.reconcile(str(spec), str(rec))
    return code, out.getvalue()


def dump(obj, name):
    path = Path(tempfile.mkdtemp(prefix="deck-receipt-")) / name
    path.write_text(json.dumps(obj))
    return path


def mutated(mutate):
    rec = json.loads(RECEIPT.read_text())
    mutate(rec)
    return dump(rec, "receipt.json")


class Reconcile(unittest.TestCase):
    def test_clean_pair_exits_0(self):
        code, out = reconcile(SPEC, RECEIPT)
        self.assertEqual(code, 0)
        self.assertIn("4 slide(s), every declared form drawn", out)

    def test_drawn_form_left_spec(self):
        code, out = reconcile(SPEC, mutated(lambda r: r[2].update(form="big_stat")))
        self.assertEqual(code, 1)
        self.assertIn(
            "slide 2 (fixture--callout): spec declares 'callout', receipt drew 'big_stat'",
            out,
        )

    def test_drawer_added_zero_shapes(self):
        # The declaration still matches -- only the drawer-added count betrays a no-op drawer.
        code, out = reconcile(SPEC, mutated(lambda r: r[2].update(drawer_shapes=0)))
        self.assertEqual(code, 1)
        self.assertIn(
            "slide 2 (fixture--callout): drawer 'callout' added 0 shapes -- page chrome only",
            out,
        )

    def test_drawer_never_ran(self):
        code, out = reconcile(SPEC, mutated(lambda r: r[3].update(drawn=False)))
        self.assertEqual(code, 1)
        self.assertIn("slide 3 (fixture--big-stat): no drawer ran (drawn false)", out)

    def test_receipt_short_one_slide(self):
        code, out = reconcile(SPEC, mutated(lambda r: r.pop()))
        self.assertEqual(code, 1)
        self.assertIn("slide count: spec has 4, receipt has 3", out)
        self.assertIn(
            "slide 3 (fixture--big-stat): form 'big_stat' missing from receipt", out
        )

    def test_store_mapped_without_source_footer(self):
        # The fixture pair carries no `source`; mutate the spec side so the untouched receipt must red.
        spec = json.loads(SPEC.read_text())
        spec["slides"][3]["source"] = "sessions.json"
        code, out = reconcile(dump(spec, "spec.json"), RECEIPT)
        self.assertEqual(code, 1)
        self.assertIn(
            "slide 3 (fixture--big-stat): store-mapped (sessions.json) but no source footer drawn"
            " (receipt source None)",
            out,
        )


if __name__ == "__main__":
    unittest.main()
