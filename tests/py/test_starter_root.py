"""The blank starter root in examples/starter-deck packs as copied: bundle -> parse -> pack2, the
steps `make pack` runs, so step 3 of the README works before a user edits a file. Spawns .venv's
python with SLIDE_CONTENT_ROOT set to the starter; writes only to a temp dir."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STARTER = ROOT / "examples/starter-deck"
VENVPY = str(ROOT / ".venv/bin/python")


class StarterRoot(unittest.TestCase):
    def test_starter_is_blank(self):
        deck = STARTER / "content/deck"
        for filed in ("outline.json", "slides", "authored"):
            self.assertFalse((deck / filed).exists(), f"starter ships {filed}")

    def test_starter_packs(self):
        env = {**os.environ, "SLIDE_CONTENT_ROOT": str(STARTER)}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            steps = (
                ["scripts/deck-bundle.py", "--stdout"],
                [
                    "scripts/deck/parse_deck.py",
                    str(out / "deck-input.md"),
                    str(out / "parsed.json"),
                ],
                ["scripts/deck2/pack2.py", str(out / "parsed.json"), str(out)],
            )
            for i, step in enumerate(steps):
                run = subprocess.run(
                    [VENVPY, *step], cwd=ROOT, env=env, capture_output=True, text=True
                )
                self.assertEqual(run.returncode, 0, f"{step[0]}: {run.stderr}")
                if i == 0:
                    (out / "deck-input.md").write_text(run.stdout, encoding="utf-8")
            pack = (out / "deck2.md").read_text(encoding="utf-8")
            # The atom's own section, not the `atom:first-finding` cite in OUTLINE_EXAMPLE.
            self.assertIn("\n## `first-finding`\n", pack)


if __name__ == "__main__":
    unittest.main()
