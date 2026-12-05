"""The index schema (`problems`), `resolve` per ref kind over sample-root, and the
`check` CLI (hermetic: inline rows, a tmp map + source tree, a tmp `git init`)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import content_root  # noqa: E402
import refs  # noqa: E402

SCRIPT = ROOT / "scripts/deck2/refs.py"
FAIL = content_root.policy("LESSON_HEADINGS")[0].removeprefix("## ")
SRC = content_root.policy("SRC_ROOTS")[0]
ATOM = sorted((content_root.ROOT / "content/atoms").glob("*.md"))[0].stem
FAIL_CHAPTERS = [
    p.stem
    for p in sorted((content_root.ROOT / "content/journey").glob("[0-9][0-9]-*.md"))
    if f"## {FAIL}" in p.read_text(encoding="utf-8").splitlines()
]
CHAPTER = FAIL_CHAPTERS[0]


def row(**kw) -> dict:
    return {
        "id": "l1-a",
        "label": "a short hint",
        "kind": "claim",
        "ref": f"atom:{ATOM}",
    } | kw


class Grammar(unittest.TestCase):
    def test_every_ref_kind_parses(self):
        for ref in (
            f"atom:{ATOM}",
            "context:ladder",
            f"chapter:{CHAPTER}",
            f"chapter:{CHAPTER}#{FAIL}",
            "src:q5-notes",
            "commit:crash_dash@abc1234",
        ):
            self.assertTrue(refs.REF_RE.fullmatch(ref), ref)

    def test_text_after_a_sha_is_off_the_grammar(self):
        self.assertIsNone(refs.REF_RE.fullmatch("commit:x@abc1234 fix"))
        self.assertIsNone(refs.REF_RE.fullmatch("commit:x@abc12"))  # under 7 hex


class Problems(unittest.TestCase):
    def test_a_valid_index_has_none(self):
        self.assertEqual(refs.problems([row(), row(id="l1-b", kind="question")]), [])

    def test_each_refusal_names_its_field(self):
        cases = {
            "kind": [row(kind="vibe")],
            "duplicate": [row(), row()],
            "id not": [row(id="L1 A")],
            "empty label": [row(label="  ")],
            "over 20 words": [row(label="w " * 21)],
            "off the grammar": [row(ref="commit:x@abc1234 fix")],
            "keys": [row(extra=1)],
            "label carries": [row(label="see sources/onenote/page")],
            "carries a path": [row(label="the Some Page.docx notes")],
            "SHA": [row(label="fixed in 98fb64cc today")],
            "commit subject": [row(label="feat(deck2): seed the index")],
        }
        for needle, rows in cases.items():
            out = refs.problems(rows)
            self.assertEqual(len(out), 1, (needle, out))
            self.assertIn(needle, out[0])


class Resolve(unittest.TestCase):
    def test_tracked_kinds(self):
        for ref in (
            f"atom:{ATOM}",
            "context:thesis",
            f"chapter:{CHAPTER}",
            f"chapter:{CHAPTER}#{FAIL}",
        ):
            self.assertIsNone(refs.resolve(ref), ref)
        self.assertIn("no content/atoms", refs.resolve("atom:nope"))
        self.assertIn("no ## heading", refs.resolve(f"chapter:{CHAPTER}#Nope"))

    def test_src(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / SRC).mkdir(parents=True)
            (root / SRC / "page.md").write_text("x", encoding="utf-8")
            (root / "content").mkdir()
            (root / "content/page.md").write_text("x", encoding="utf-8")
            src_map = root / "src-map.json"
            self.assertIn(
                "map absent", refs.resolve("src:page", src_map=src_map, root=root)
            )
            src_map.write_text(
                json.dumps(
                    {
                        "page": {"path": f"{SRC}/page.md"},
                        "gone": {"path": f"{SRC}/gone.md"},
                        "leak": {"path": "content/page.md"},
                    }
                ),
                encoding="utf-8",
            )
            self.assertIsNone(refs.resolve("src:page", src_map=src_map, root=root))
            self.assertIn(
                "missing", refs.resolve("src:gone", src_map=src_map, root=root)
            )
            self.assertIn(
                "source roots", refs.resolve("src:leak", src_map=src_map, root=root)
            )
            self.assertIn(
                "not in the map", refs.resolve("src:nope", src_map=src_map, root=root)
            )
            merged = {"page": f"{SRC}/page.md"}  # a return's {slug: path} form
            self.assertIsNone(refs.resolve("src:page", src_map=merged, root=root))

    def test_commit(self):
        with tempfile.TemporaryDirectory() as d:
            projects = Path(d)
            repo = projects / "demo"
            git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(
                [*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True
            )
            sha = subprocess.run(
                [*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
            ).stdout.strip()
            self.assertIsNone(refs.resolve(f"commit:demo@{sha[:7]}", projects=projects))
            self.assertIn(
                "not in demo", refs.resolve("commit:demo@0000000", projects=projects)
            )
            self.assertIn(
                "clone absent", refs.resolve(f"commit:other@{sha}", projects=projects)
            )


class Cli(unittest.TestCase):
    def test_check_exits_1_one_line_per_problem(self):
        with tempfile.TemporaryDirectory() as d:
            index = Path(d) / "index.json"
            index.write_text(
                json.dumps(
                    [
                        row(),
                        row(id="l1-b", ref="atom:nope"),
                        row(id="l1-c", kind="vibe"),
                    ]
                ),
                encoding="utf-8",
            )
            run = subprocess.run(
                [sys.executable, str(SCRIPT), "check", str(index)],
                capture_output=True,
                text=True,
            )
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(len(run.stderr.splitlines()), 2, run.stderr)


if __name__ == "__main__":
    unittest.main()
