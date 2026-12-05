"""content_root.policy: a key missing from the content root's deck-policy.json raises."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import content_root  # noqa: E402


class Policy(unittest.TestCase):
    def test_a_missing_key_raises(self):
        with self.assertRaisesRegex(KeyError, "NO_SUCH_KEY missing from"):
            content_root.policy("NO_SUCH_KEY")


if __name__ == "__main__":
    unittest.main()
