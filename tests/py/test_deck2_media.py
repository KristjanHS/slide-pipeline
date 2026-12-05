"""The pinned media slide (sample-root content/deck/media.json) — never an
outline kind, inserted after its `after` slide (else its slot's last), refused on a bad field."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/deck"), str(ROOT / "scripts/deck2")]

import kinds  # noqa: E402
import outline  # noqa: E402
import receipt  # noqa: E402
import spec2  # noqa: E402

MEDIA = json.loads(spec2.MEDIA_JSON.read_text(encoding="utf-8"))


def todo(slot: str, n: int) -> dict:
    return {
        "id": f"{slot}-0{n}",
        "slot": slot,
        "kind": "statement",
        "title": "T",
        "cites": [],
    }


class MediaSpec(unittest.TestCase):
    def test_media_not_outline_kind(self):
        self.assertIn("media", kinds.KINDS)
        self.assertNotIn("media", outline.KINDS)

    def test_media_after_slot_last_slide(self):
        doc = {"slides": [todo("bed-2", 1), todo("bed-2", 2), todo("qa", 1)]}
        unpinned = {k: v for k, v in MEDIA.items() if k != "after"}
        slides, _ = spec2.assemble(
            doc, {}, {"sections": []}, [], {}, {}, None, unpinned
        )
        ids = [s.get("id") for s in slides]
        at = ids.index("bed-2-media")
        self.assertEqual(ids[at - 1], "bed-2-02")
        self.assertEqual(slides[at + 1]["kind"], "divider")
        self.assertIn("rung", slides[at])

    def test_media_after_key_places_it_and_refuses_a_dangling_id(self):
        atom = MEDIA["cites"][0]
        doc = {"slides": [todo("bed-2", 1), todo("bed-2", 2), todo("qa", 1)]}
        for s in doc["slides"]:
            s["cites"] = [atom]
        pinned = {**MEDIA, "after": "bed-2-01"}
        slides, _ = spec2.assemble(doc, {}, {"sections": []}, [], {}, {}, None, pinned)
        ids = [s.get("id") for s in slides]
        at = ids.index("bed-2-media")
        self.assertEqual(
            ids[at - 1 : at + 2], ["bed-2-01", "bed-2-media", "bed-2-02"]
        )
        self.assertNotIn("after", slides[at])  # a slide id, never face text
        y = spec2.yield_md(doc, {}, {"sections": [{"id": atom}]}, {}, pinned)
        self.assertIn(f"| `{atom}` | bed-2-01 bed-2-media bed-2-02 qa-01 |", y)
        ok = spec2.media_refusals(pinned, {}, 0, doc["slides"])
        self.assertNotIn("after", "".join(ok))
        for dangling in ("bed-2-09", "qa-01"):
            bad = spec2.media_refusals(
                {**pinned, "after": dangling}, {}, 0, doc["slides"]
            )
            want = (
                f"bed-2-media · after {dangling!r} names no outline slide in its slot"
            )
            self.assertIn(want, bad)
        # A non-string `after` is refused by message, not a TypeError (a list is unhashable).
        bad = spec2.media_refusals(
            {**pinned, "after": ["bed-2-01"]}, {}, 0, doc["slides"]
        )
        self.assertIn(
            "bed-2-media · after ['bed-2-01'] must be a slide id string", bad
        )

    def test_media_skipped_without_slot_slides(self):
        doc = {"slides": [todo("bed-1", 1)]}
        slides, _ = spec2.assemble(doc, {}, {"sections": []}, [], {}, {}, None, MEDIA)
        self.assertNotIn("media", [s["kind"] for s in slides])

    def test_media_figure_untraced_reds(self):
        bad = {**MEDIA, "description": ["The bar fills to 777k."]}
        doc = {"slides": [todo("bed-2", 1)]}
        _, problems = spec2.assemble(doc, {}, {"sections": []}, [], {}, {}, None, bad)
        self.assertTrue(
            any(p.startswith("bed-2-media · ") and "777" in p for p in problems)
        )

    def test_media_refuses_a_date(self):
        dated = {**MEDIA, "cites": [], "date": "2026-04-11"}
        bad = spec2.media_refusals(dated, {}, 0)
        self.assertEqual(len([p for p in bad if " · date " in p]), 1)

    def test_media_subtitle_is_validated(self):
        long = {**MEDIA, "subtitle": "x" * 81}
        self.assertTrue(any("subtitle" in p for p in spec2.media_refusals(long, {}, 0)))

    def test_media_receipt_no_picture_reds(self):
        d = Path(tempfile.mkdtemp(prefix="deck2-media-"))
        spec, rec = d / "spec.json", d / "receipt.json"
        spec.write_text(json.dumps({"slides": [MEDIA]}), encoding="utf-8")
        for shapes, want in ((0, 1), (1, 0)):
            rec.write_text(json.dumps([{"form": "media", "drawer_shapes": shapes}]))
            out = io.StringIO()  # keep the planted red out of the gate log
            with contextlib.redirect_stdout(out):
                got = receipt.reconcile(str(spec), str(rec))
            self.assertEqual(got, want, (shapes, out.getvalue()))
            if not shapes:
                self.assertIn("media slide drew no picture", out.getvalue())


if __name__ == "__main__":
    unittest.main()
