"""catalog.build yields exactly one slide per atom; no authored visual -> a quote
slide carrying the atom's Evidence block verbatim."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import catalog  # noqa: E402
import outline  # noqa: E402
import spec2  # noqa: E402


class CatalogBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.atoms = catalog.load_atoms()
        cls.visuals = catalog.authored_visuals()
        cls.doc, cls.files = catalog.build(
            cls.atoms, cls.visuals, outline.slot_ids(), "v-test"
        )

    def test_one_slide_per_atom(self):
        n_atoms = len(list(catalog.ATOMS.glob("*.md")))
        ids = [s["id"] for s in self.doc["slides"]]
        self.assertEqual(len(ids), n_atoms)
        self.assertEqual(sorted(ids), sorted(self.atoms))
        self.assertEqual(sorted(self.files), sorted(self.atoms))

    def test_authored_visuals_reach_atoms(self):
        self.assertTrue(set(self.visuals) & set(self.atoms))

    def test_missing_slides_names_a_todo_atom(self):
        a, b = sorted(self.atoms)[:2]
        spec = {"slides": [{"id": a, "kind": "quote"}, {"id": b, "kind": "todo"}]}
        self.assertEqual(catalog.missing_slides(spec, {a: 0, b: 0}), [b])

    def test_unauthored_atom_is_a_verbatim_quote(self):
        bare = [a for a in self.atoms if a not in self.visuals]
        self.assertTrue(bare)
        for stem in bare:
            f = self.files[stem]
            self.assertEqual(f["kind"], "quote")
            self.assertEqual(f["quote"]["text"], spec2.evidence(self.atoms[stem][1]))
            self.assertTrue(f["quote"]["text"])

    def test_authored_atom_keeps_its_visual(self):
        for stem, v in self.visuals.items():
            if stem in self.atoms:
                self.assertEqual(self.files[stem]["kind"], "visual")
                self.assertEqual(self.files[stem]["visual"], v)

    def test_slides_run_in_slot_then_order(self):
        slots = outline.slot_ids()
        keys = [
            (
                slots.index(self.atoms[s["id"]][0]["slot"]),
                self.atoms[s["id"]][0]["order"],
            )
            for s in self.doc["slides"]
        ]
        self.assertEqual(keys, sorted(keys))


class CatalogMain(unittest.TestCase):
    """bundle -> parse -> pack2 -> catalog.py on a copy of the sample root, each a fresh process."""

    def test_sample_root_catalog_writes_one_row_per_atom(self):
        tmp = Path(tempfile.mkdtemp(prefix="deck2-catalog-"))
        self.addCleanup(shutil.rmtree, tmp)
        root = tmp / "root"
        shutil.copytree(ROOT / "examples/sample-deck", root)
        # the sample cites every atom: drop one atom's cites so "in deck" has a "no" row
        deck = root / "content/deck"
        for p in (deck / "outline.json", *sorted((deck / "slides").glob("*.json"))):
            doc = json.loads(p.read_text(encoding="utf-8"))
            for s in doc.get("slides", [doc]):
                s["cites"] = [c for c in s["cites"] if "the-wettest-week" not in c]
            p.write_text(json.dumps(doc), encoding="utf-8")
        env = {**os.environ, "SLIDE_CONTENT_ROOT": str(root)}
        py, sd = sys.executable, ROOT / "scripts"
        bundle = subprocess.run(
            [py, str(sd / "deck-bundle.py"), "--stdout"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(bundle.returncode, 0, bundle.stderr)
        (tmp / "deck-input.md").write_text(bundle.stdout, encoding="utf-8")
        for argv in (
            [sd / "deck/parse_deck.py", tmp / "deck-input.md", tmp / "parsed.json"],
            [sd / "deck2/pack2.py", tmp / "parsed.json"],
        ):
            run = subprocess.run(
                [py] + [str(a) for a in argv], env=env, capture_output=True, text=True
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        run = subprocess.run(
            [py, str(sd / "deck2/catalog.py")], env=env, capture_output=True, text=True
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        rows = [
            ln.split(" | ")[1:5]
            for ln in (root / "dist/atom-catalog/index.md").read_text().splitlines()
            if ln.startswith("| ") and "`" in ln
        ]
        self.assertEqual(
            rows,
            [
                ["`sowing--a-dated-note-settles-timing`", "sowing", "bed-1", "yes"],
                ["`watering--check-the-soil-first`", "watering", "bed-2", "yes"],
                ["`watering--the-wettest-week-is-not-the-thirstiest`", "watering", "bed-2", "no"],
            ],
        )


if __name__ == "__main__":
    unittest.main()
