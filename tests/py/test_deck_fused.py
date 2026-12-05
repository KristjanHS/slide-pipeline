"""pass2_merge accepting the fused `deck` pack. A short return (a subset of the owed
stems) merges what came back, names the still-owed stems on stdout and exits non-zero -- it is no
refusal. A stray id still refuses the whole return, writing nothing. Everything runs on fixtures
in a temp dir, mirroring test_deck_pass2's scaffolding:
DECK/LADDER patched, load_authored freshly executed (discovery-order independent), and main()
driven against the temp authored store by rebinding m.AUTHORED; SET is stored beside it."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec as b  # noqa: E402
import forms  # noqa: E402
import packs  # noqa: E402
import pass2_merge as m  # noqa: E402


def _pristine_load_authored():
    spec = importlib.util.spec_from_file_location(
        "build_spec_pristine_fused", ROOT / "scripts/deck/build_spec.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.load_authored


SET = {
    "kept": [{"stem": "a1", "slot": "s"}, {"stem": "a2", "slot": "s"}],
    "cut": ["r1"],
    "order": ["s", "reserve"],
}


def _run():
    orig = (
        packs.DECK,
        packs.LADDER,
        b.DECK,
        m.load_authored,
        m.PARSED,
        m.AUTHORED,
        b.content_root.policies()["KEEP_ATOMS"],
    )
    try:
        tmp = Path(tempfile.mkdtemp())
        deck = {
            "talk": {"title": "T", "date": "D", "room": "R", "thesis": "the one line"},
            "slots": [{"id": "s", "claim": "c"}, {"id": "reserve", "claim": "r"}],
        }
        (tmp / "deck.json").write_text(json.dumps(deck))
        (tmp / "rungs.json").write_text(json.dumps({"rungs": []}))
        packs.DECK = tmp / "deck.json"
        packs.LADDER = tmp / "rungs.json"
        b.DECK = tmp / "deck.json"
        m.load_authored = _pristine_load_authored()

        def atom(stem):
            return {
                "stem": stem,
                "evidence": "e",
                "prose": "the gate runs",
                "images": [],
                "frontmatter": {
                    "title": stem,
                    "level": "l",
                    "minutes": 5,
                    "notes": ["spoken"],
                    "rung": "asking",
                },
            }

        parsed = [
            {
                "id": "s",
                "title": "S",
                "sections": [],
                "atoms": [atom("a1"), atom("a2")],
            },
            {
                "id": "reserve",
                "title": "R",
                "sections": [],
                "atoms": [atom("r1")],
            },
        ]
        (tmp / "parsed.json").write_text(json.dumps(parsed))
        m.PARSED = tmp / "parsed.json"

        FORM = sorted(f for f, _, _ in forms.catalog())[0]
        pass0 = {"kind": "atom", "body": ["old"], "visual": {"form": "x", "params": {}}}
        adir = tmp / "authored"
        adir.mkdir()
        (adir / "x.json").write_text(json.dumps({"a1": pass0}))
        (adir / "y.json").write_text(json.dumps({"a2": pass0, "r1": pass0}))
        m.AUTHORED, b.content_root.policies()["KEEP_ATOMS"] = adir, 2
        (tmp / "deck-set.json").write_text(json.dumps(SET))

        def entry(stem):
            return {
                "body": [f"{stem} composed"],
                "visual": {"form": FORM, "params": {}},
            }

        owed = m.owed_stems(packs.FUSED_PACK, parsed, SET)

        def snapshot():
            return {p.name: p.read_text() for p in sorted(adir.glob("*.json"))}

        def drive(ret):
            (tmp / "return.json").write_text(json.dumps(ret))
            out, err = io.StringIO(), io.StringIO()
            with (
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                rc = m.main([packs.FUSED_PACK, str(tmp / "return.json")])
            return {
                "rc": rc,
                "stdout": out.getvalue(),
                "stderr": err.getvalue(),
                "store": snapshot(),
            }

        before = snapshot()
        # (1) a stray id refuses the whole return, writing nothing
        stray = drive({"a1": entry("a1"), "a2": entry("a2"), "zz": entry("zz")})
        # (2) a short return merges its subset, names the still-owed stems, exits non-zero
        short = drive({"a1": entry("a1")})
        after = {p.name: json.loads(p.read_text()) for p in adir.glob("*.json")}

        return json.loads(
            json.dumps(
                {
                    "owed": owed,
                    "before": before,
                    "stray": stray,
                    "short": short,
                    "after": after,
                }
            )
        )
    finally:
        (
            packs.DECK,
            packs.LADDER,
            b.DECK,
            m.load_authored,
            m.PARSED,
            m.AUTHORED,
            b.content_root.policies()["KEEP_ATOMS"],
        ) = orig


OUT = _run()


def _run_skeleton_survives():
    """A fused return that carries only {body, visual} for a bridge and a thread must NOT strip
    the structural fields (title/notes/anchors, line/toward, kind) the skeleton entry already
    holds. One rung seats bridge--s--open/close so the bridge is genuinely owed; merge is driven
    directly (directory=adir) so the assertion is on the written store."""
    orig = (packs.DECK, packs.LADDER, b.content_root.policies()["KEEP_ATOMS"])
    try:
        tmp = Path(tempfile.mkdtemp())
        deck = {
            "talk": {"title": "T", "date": "D", "room": "R", "thesis": "the one line"},
            "slots": [
                {"id": "s", "claim": "c", "rung": "asking", "step": "st"},
                {"id": "reserve", "claim": "r"},
            ],
        }
        (tmp / "deck.json").write_text(json.dumps(deck))
        (tmp / "rungs.json").write_text(
            json.dumps({"rungs": [{"order": 1, "rung": "asking"}]})
        )
        packs.DECK = tmp / "deck.json"
        packs.LADDER = tmp / "rungs.json"

        def atom(stem):
            return {
                "stem": stem,
                "evidence": "e",
                "prose": "p",
                "images": [],
                "frontmatter": {
                    "title": stem,
                    "level": "l",
                    "minutes": 5,
                    "notes": ["spoken"],
                    "rung": "asking",
                },
            }

        parsed = [
            {
                "id": "s",
                "title": "S",
                "sections": [],
                "atoms": [atom("a1"), atom("a2")],
            },
            {
                "id": "reserve",
                "title": "R",
                "sections": [],
                "atoms": [atom("r1")],
            },
        ]

        FORM = sorted(f for f, _, _ in forms.catalog())[0]
        adir = tmp / "authored"
        adir.mkdir()
        # a bridge and a thread, each carrying the structural fields a short return omits
        seed = {
            "bridge--s--open": {
                "kind": "bridge",
                "title": "the opening title",
                "notes": ["note one", "note two"],
                "anchors": ["a1", "a2"],
                "body": ["old bridge body"],
                "visual": {"form": "x", "params": {}},
            },
            "thread--a1": {
                "kind": "thread",
                "line": "the thread line",
                "toward": ["a1"],
                "body": ["old thread body"],
                "visual": {"form": "x", "params": {}},
            },
        }
        (adir / "skel.json").write_text(json.dumps(seed))
        (tmp / "deck-set.json").write_text(json.dumps(SET))
        b.content_root.policies()["KEEP_ATOMS"] = 2

        owed = m.owed_stems(packs.FUSED_PACK, parsed, SET)
        # the return carries ONLY body + visual for the two skeleton ids
        ret = {
            "bridge--s--open": {
                "body": ["new bridge body"],
                "visual": {"form": FORM, "params": {}},
            },
            "thread--a1": {
                "body": ["new thread body"],
                "visual": {"form": FORM, "params": {}},
            },
        }
        problems = m.merge(packs.FUSED_PACK, ret, parsed, directory=adir)
        after = json.loads((adir / "skel.json").read_text())
        return json.loads(
            json.dumps({"owed": owed, "problems": problems, "after": after})
        )
    finally:
        (packs.DECK, packs.LADDER, b.content_root.policies()["KEEP_ATOMS"]) = orig


SURV = _run_skeleton_survives()


class FusedSkeletonStructuralFieldsSurvive(unittest.TestCase):
    def test_the_two_skeleton_ids_are_genuinely_owed(self):
        # a partial return of an unowed id is a refusal, so the merge below only proves survival
        # if these ids are in the owed set to begin with
        self.assertEqual(SURV["problems"], [])
        self.assertIn("bridge--s--open", SURV["owed"])
        self.assertIn("thread--a1", SURV["owed"])

    def test_the_bridges_unreturned_structural_fields_survive(self):
        bridge = SURV["after"]["bridge--s--open"]
        self.assertEqual(bridge["title"], "the opening title")
        self.assertEqual(bridge["notes"], ["note one", "note two"])
        self.assertEqual(bridge["anchors"], ["a1", "a2"])
        self.assertEqual(bridge["kind"], "bridge")

    def test_the_threads_unreturned_structural_fields_survive(self):
        thread = SURV["after"]["thread--a1"]
        self.assertEqual(thread["line"], "the thread line")
        self.assertEqual(thread["toward"], ["a1"])
        self.assertEqual(thread["kind"], "thread")

    def test_body_and_visual_are_still_updated_from_the_return(self):
        bridge = SURV["after"]["bridge--s--open"]
        thread = SURV["after"]["thread--a1"]
        self.assertEqual(bridge["body"], ["new bridge body"])
        self.assertEqual(
            bridge["visual"]["form"], sorted(f for f, _, _ in forms.catalog())[0]
        )
        self.assertEqual(thread["body"], ["new thread body"])


class FusedOwedSet(unittest.TestCase):
    def test_owes_every_atom_body_and_one_thread_per_atom(self):
        # the ladder fixture is empty, so no bridge/callback seats: the owed set is the two
        # atom bodies plus one thread each.
        self.assertEqual(sorted(OUT["owed"]), ["a1", "a2", "thread--a1", "thread--a2"])


class FusedShortReturn(unittest.TestCase):
    def test_the_subset_lands_in_the_authored_json(self):
        self.assertEqual(OUT["after"]["x.json"]["a1"]["body"], ["a1 composed"])

    def test_the_still_owed_stems_are_named_on_stdout_and_the_run_exits_nonzero(self):
        self.assertEqual(OUT["short"]["rc"], 1)
        self.assertIn(
            "still owed by pack deck: a2 thread--a1 thread--a2", OUT["short"]["stdout"]
        )

    def test_the_atoms_the_short_return_omitted_are_untouched(self):
        self.assertEqual(OUT["after"]["y.json"]["a2"], OUT["after"]["y.json"]["r1"])
        self.assertEqual(OUT["after"]["y.json"]["a2"]["body"], ["old"])


class FusedStrayRejectsWhole(unittest.TestCase):
    def test_a_stray_id_reds_and_writes_nothing_even_though_a1_a2_are_owed(self):
        self.assertEqual(OUT["stray"]["rc"], 1)
        self.assertIn("zz: not owed by pack deck", OUT["stray"]["stderr"])
        self.assertEqual(OUT["stray"]["store"], OUT["before"])


if __name__ == "__main__":
    unittest.main()
