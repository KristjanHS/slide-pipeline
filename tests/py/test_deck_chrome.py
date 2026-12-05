"""grid.zone_hits chrome-collision math: drawn word lines in the evidence band hit, a tall box
with text above the rule does not, and a chrome-stamped shape is exempt by identity."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

from grid import zone_hits  # noqa: E402


class GridZoneHits(unittest.TestCase):
    def test_box_above_rule_with_ink_in_the_band_is_a_hit(self):
        # Box bottom 8.0in clears RULE_Y 8.45 -- the box-based check saw nothing -- but the
        # drawn line at y 8.4..8.8 is ink inside the band.
        hits = zone_hits("body", (1.0, 3.0, 5.0, 5.0), [("x", 1.5, 8.4, 3.0, 8.8)])
        self.assertIn("evidence band", [zone for zone, _ in hits])

    def test_tall_box_whose_text_stops_above_the_rule_is_no_hit(self):
        # Box bottom 10.0in crosses the band, but the only drawn line sits at y 3.1..3.5.
        self.assertEqual(
            zone_hits("body", (1.0, 3.0, 5.0, 7.0), [("x", 1.5, 3.1, 3.0, 3.5)]), []
        )

    def test_chrome_stamped_shape_is_exempt_by_identity(self):
        self.assertEqual(
            zone_hits(
                "chrome:evidence", (1.0, 8.75, 17.0, 1.9), [("x", 1.5, 8.8, 3.0, 9.2)]
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
