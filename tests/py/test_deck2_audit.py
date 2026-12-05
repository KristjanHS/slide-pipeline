"""The prose audit lives in scripts/deck/audit.py and build_spec re-exports it.

The identity checks are the seam's guard: a re-implementation inside build_spec would fork the
rules silently, and the v2 path would audit by a different ruler than the old one."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "deck"))

import audit  # noqa: E402
import build_spec as b  # noqa: E402

SHARED = (
    "LEAK",
    "ISO_DATE",
    "MONTH",
    "banned",
    "_words",
    "_unsourced",
    "_licence",
)


class ReExport(unittest.TestCase):
    def test_every_shared_name_is_the_audit_object(self):
        for name in SHARED:
            with self.subTest(name=name):
                self.assertIs(getattr(b, name), getattr(audit, name))


class Unsourced(unittest.TestCase):
    """The per-section semantics spec2 relies on: only `src` counts, never the wider pack."""

    def test_a_number_absent_from_src_reds_and_a_present_one_passes(self):
        self.assertEqual(audit._unsourced("it took 12 runs", "12 runs in all", "S"), [])
        self.assertEqual(
            audit._unsourced("it took 12 runs", "the pack says 13", "S"),
            ["number 12 not in S: it took 12 runs"],
        )

    def test_a_date_absent_from_src_reds(self):
        probs = audit._unsourced("on 2026-09-24", "nothing dated", "S")
        self.assertIn("date 2026-09-24 not in S: on 2026-09-24", probs)
        self.assertEqual(audit._unsourced("on 2026-09-24", "dated 2026-09-24", "S"), [])

    def test_a_number_word_passes_on_word_or_digit_and_reds_on_neither(self):
        self.assertEqual(audit._unsourced("forty slides", "40 slides", "S"), [])
        self.assertEqual(audit._unsourced("forty slides", "Forty of them", "S"), [])
        self.assertEqual(audit._unsourced("two thirds", "a third of 2", "S"), [])
        self.assertEqual(
            audit._unsourced("forty slides", "the pack says 41", "S"),
            ["number forty not in S: forty slides"],
        )
        self.assertEqual(
            audit._unsourced("the second half is there", "no figure", "S"), []
        )
        for src in ("140 slides", "40.5 slides", "1.40 slides"):
            self.assertNotEqual(audit._unsourced("forty slides", src, "S"), [], src)
            self.assertNotEqual(audit._unsourced("40 slides", src, "S"), [], src)
        self.assertEqual(audit._unsourced("40 slides", "it was 40.", "S"), [])


class Words(unittest.TestCase):
    def test_a_banned_word_reds(self):
        word = audit.banned()[0]
        probs = audit._words([f"this is {word} stuff"])
        self.assertTrue(any(p.startswith(f"banned '{word}'") for p in probs), probs)
        self.assertEqual(audit._words(["a plain sentence of six words here."]), [])


if __name__ == "__main__":
    unittest.main()
