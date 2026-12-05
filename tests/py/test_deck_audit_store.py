"""build_spec.audit admitting a mapped store's numbers: a number the store recomputes passes on a
CHART_ATOMS stem, an unmapped stem still reds on it, a number in neither atom nor store reds
everywhere, and the block's fixed prose is not an admitted fragment. The gate widened by exactly the
store. The store number is single-sourced from packs.reduce_top_decile_overlap (never restated -- a
literal here went stale 27 -> 29 when the scan grew)."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec as b  # noqa: E402
import content_root  # noqa: E402
import packs  # noqa: E402

MAPPED = "watering--the-wettest-week-is-not-the-thirstiest"

STORE = json.loads(
    (content_root.ROOT / "content/measurements/data/sessions.json").read_text(
        encoding="utf-8"
    )
)
STORE_NUM = str(packs.reduce_top_decile_overlap(STORE)["in_both_top_tenths"])


def _atom(stem):
    return {
        "stem": stem,
        "prose": "the top tenth of each list",
        "evidence": "e",
        "frontmatter": {"title": "t", "notes": []},
    }


def _entry(value):
    return {
        "title": "t",
        "evidence": "e",
        "notes": [],
        "body": ["the top tenth of each list"],
        "visual": {"form": "venn", "params": {"overlap": value}},
    }


def _nums(problems):
    return [p for p in problems if p.startswith("number")]


class DeckAuditStore(unittest.TestCase):
    def test_a_store_number_passes_only_on_its_mapped_stem_a_nowhere_number_still_reds(
        self,
    ):
        self.assertNotEqual(
            STORE_NUM,
            "99",
            "the nowhere-number collides with the store's own -- the check cannot establish",
        )
        self.assertEqual(_nums(b.audit(_entry(STORE_NUM), _atom(MAPPED))), [])
        self.assertEqual(
            _nums(b.audit(_entry(STORE_NUM), _atom("governing--some-other-atom"))),
            [f"number {STORE_NUM} not in atom: {STORE_NUM}"],
        )
        self.assertEqual(
            _nums(b.audit(_entry("99"), _atom(MAPPED))), ["number 99 not in atom: 99"]
        )
        # the block's fixed prose ("draw an equivalent...") is not an admitted fragment
        boiler = _entry(STORE_NUM)
        boiler["visual"]["params"]["caption"] = "draw an equivalent from these values"
        frags = [p for p in b.audit(boiler, _atom(MAPPED)) if p.startswith("fragment")]
        self.assertEqual(len(frags), 1)


if __name__ == "__main__":
    unittest.main()
