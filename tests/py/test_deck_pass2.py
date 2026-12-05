"""build_spec's optional handoff and pass2_merge's whole-return audit.
Everything runs on fixtures in a temp dir --
DECK/LADDER patched, load_authored stubbed for build_spec, a temp authored store for the merge.

Sibling test modules reassign the shared build_spec/packs globals (DECK, load_authored)
to their own fixtures at import; every one this suite writes is pinned inside
_run and restored afterward, so the module is discovery-order-independent and leaks no tmp path."""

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
    # pass2_merge does `from build_spec import load_authored` at ITS import; in full discovery a
    # sibling has already stubbed build_spec.load_authored, so m.load_authored binds to that 0-arg
    # lambda and merge()'s load_authored(directory) reds. A freshly executed build_spec hands back
    # the genuine directory-reading loader regardless of discovery order.
    spec = importlib.util.spec_from_file_location(
        "build_spec_pristine_p2", ROOT / "scripts/deck/build_spec.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.load_authored


def _run():
    orig = (
        b.DECK,
        b.load_authored,
        packs.DECK,
        packs.LADDER,
        m.load_authored,
        m.AUTHORED,
        b.content_root.policies()["KEEP_ATOMS"],
        b.DECK_SET,
    )
    try:
        tmp = Path(tempfile.mkdtemp())
        deck = {
            "talk": {"title": "T", "date": "D", "room": "R", "thesis": "the one line"},
            "slots": [{"id": "s", "claim": "c"}, {"id": "reserve", "claim": "r"}],
        }
        (tmp / "deck.json").write_text(json.dumps(deck))
        b.DECK = tmp / "deck.json"
        b.DECK_SET = tmp / "no-set.json"  # a real deck-set.json never reaches main()
        m.load_authored = (
            _pristine_load_authored()
        )  # merge() reads the temp store, not a sibling stub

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

        FORM = sorted(f for f, _, _ in m.catalog())[0]
        # build_spec's audit runs forms.params_problems on every drawable entry; an empty params
        # dict would red as a hole and drown the handoff assertion. Feed FORM its REQUIRES keys,
        # valued from the atom's own prose so the fragment audit stays quiet.
        PARAMS = {
            k: (["the gate runs"] * n if n else "the gate runs")
            for k, n in forms.REQUIRES[FORM].items()
        }

        def entry(handoff=None):
            e = {
                "kind": "atom",
                "body": ["the gate runs"],
                "visual": {"form": FORM, "params": dict(PARAMS)},
            }
            return {**e, "handoff": handoff} if handoff else e

        # (a) handoff: a clean one lands in the notes; a digit reds under the bridge licence
        def run(entries):
            b.load_authored = lambda: (entries, {})
            spec, _, probs, _, _ = b.build(parsed, {"s", "reserve"})
            return spec, probs

        spec, probs = run(
            {"a1": entry("hands the question on"), "a2": entry(), "r1": entry()}
        )
        notes = next(s["notes"] for s in spec["slides"] if s.get("stem") == "a1")
        clean_probs = {k: v for k, v in probs.items()}
        _, digit_probs = run(
            {
                "a1": entry("hands on to the third rung, all 3"),
                "a2": entry(),
                "r1": entry(),
            }
        )

        # (b) the WARN line and the exit code, through a real main() run
        b.load_authored = lambda: ({}, {})
        (tmp / "parsed.json").write_text(json.dumps(parsed))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = b.main(
                [str(tmp / "parsed.json"), str(tmp / "spec.json"), "all", "--partial"]
            )
        warns = [
            line
            for line in buf.getvalue().splitlines()
            if line.startswith("WARN handoff")
        ]

        # (c) the fused merge, against a temp authored store whose file names are NOT pack ids;
        # the empty ladder seats no bridge/callback, so the owed set is a1, a2 + one thread each
        packs.DECK = tmp / "deck.json"
        packs.LADDER = tmp / "rungs.json"
        packs.LADDER.write_text(json.dumps({"rungs": []}))
        adir = tmp / "authored"
        adir.mkdir()
        m.AUTHORED, b.content_root.policies()["KEEP_ATOMS"] = adir, 2
        (tmp / "deck-set.json").write_text(
            json.dumps(
                {
                    "kept": [{"stem": "a1", "slot": "s"}, {"stem": "a2", "slot": "s"}],
                    "cut": ["r1"],
                    "order": ["s", "reserve"],
                }
            )
        )
        pass0 = {
            "kind": "atom",
            "body": ["old"],
            "topology": "flat",
            "visual": {"form": "x", "params": {}},
        }
        thread0 = {"kind": "thread", "line": "old", "toward": "t"}
        (adir / "x.json").write_text(json.dumps({"a1": pass0, "thread--a1": thread0}))
        (adir / "y.json").write_text(
            json.dumps({"a2": pass0, "r1": pass0, "thread--a2": thread0})
        )
        before = {p.name: p.read_text() for p in sorted(adir.glob("*.json"))}

        good = {
            "a1": {
                "body": ["composed line"],
                "handoff": "hands on",
                "visual": {"form": FORM, "params": {"k": "v"}, "shows": "one box"},
            },
            "a2": {
                "body": ["another line"],
                "visual": {"form": FORM, "params": {}, "shows": "s"},
            },
            "thread--a1": {"line": "new line"},
            "thread--a2": {"line": "new line"},
        }

        def red(ret):
            rprobs = m.merge(packs.FUSED_PACK, ret, parsed, adir)
            return {
                "probs": rprobs,
                "wrote": {p.name: p.read_text() for p in sorted(adir.glob("*.json"))}
                != before,
            }

        reds = {
            "extra": red({**good, "zz": good["a1"]}),
            "form": red({**good, "a1": {**good["a1"], "visual": {"form": "nonesuch"}}}),
            "shape": red({**good, "same_shape": [["a1", "zz"]]}),
        }
        green_ret = {**good, "same_shape": [["a1", "a2"]]}
        green = m.merge(packs.FUSED_PACK, green_ret, parsed, adir)
        green_still = m.still_owed(packs.FUSED_PACK, green_ret, parsed)
        after = {p.name: json.loads(p.read_text()) for p in adir.glob("*.json")}

        out = {
            "notes": notes,
            "clean_probs": clean_probs,
            "digit_probs": digit_probs,
            "warns": warns,
            "rc": rc,
            "reds": reds,
            "green": green,
            "green_still": green_still,
            "after": after,
            "form": FORM,
        }
        # Normalise tuples->lists as a JSON round trip would.
        return json.loads(json.dumps(out))
    finally:
        (
            b.DECK,
            b.load_authored,
            packs.DECK,
            packs.LADDER,
            m.load_authored,
            m.AUTHORED,
            b.content_root.policies()["KEEP_ATOMS"],
            b.DECK_SET,
        ) = orig


OUT = _run()


class HandoffThroughBuildSpec(unittest.TestCase):
    def test_a_clean_handoff_lands_as_the_last_note_and_raises_no_problem(self):
        self.assertEqual(OUT["notes"], ["spoken", "hands the question on"])
        self.assertEqual(OUT["clean_probs"], {})

    def test_a_digit_in_a_handoff_reds_under_the_bridge_licence(self):
        self.assertEqual(
            OUT["digit_probs"]["a1"],
            ["number in handoff: hands on to the third rung, all 3"],
        )

    def test_report_warns_the_non_reserve_count_that_hands_nothing_on_exit_stays_0(
        self,
    ):
        # a1, a2 unauthored in the main() run and both count; reserve's r1 never does
        self.assertEqual(
            OUT["warns"], ["WARN handoff: 2 non-reserve atom(s) hand nothing on"]
        )
        self.assertEqual(OUT["rc"], 0)


class Pass2MergeThreeRedsNothingWritten(unittest.TestCase):
    def test_an_id_outside_the_pack_slides_owed_reds(self):
        self.assertEqual(OUT["reds"]["extra"]["probs"], ["zz: not owed by pack deck"])

    def test_a_form_outside_forms_catalog_reds(self):
        self.assertEqual(
            OUT["reds"]["form"]["probs"],
            ["a1: form 'nonesuch' is not in forms.catalog()"],
        )

    def test_a_same_shape_stem_outside_the_pack_reds(self):
        self.assertEqual(
            OUT["reds"]["shape"]["probs"], ["same_shape: zz is not owed by pack deck"]
        )

    def test_no_red_run_touched_the_store(self):
        self.assertEqual(
            [OUT["reds"][k]["wrote"] for k in ("extra", "form", "shape")],
            [False, False, False],
        )


class Pass2MergeTheGreenWrite(unittest.TestCase):
    def test_writes_body_visual_and_handoff_into_the_file_that_holds_each_stem(self):
        self.assertEqual(OUT["green"], [])
        # the green return is the WHOLE owed set -- a1, a2 and both threads -- so nothing is
        # still owed; drop a thread from `good` and this names it.
        self.assertEqual(OUT["green_still"], [])
        a1 = OUT["after"]["x.json"]["a1"]
        self.assertEqual(
            [a1["body"], a1["handoff"], a1["topology"], a1["kind"]],
            [["composed line"], "hands on", "flat", "atom"],
        )
        self.assertEqual(
            a1["visual"],
            {"form": OUT["form"], "params": {"k": "v"}, "shows": "one box"},
        )
        # a2's file also holds r1, which the pack does not own: it survives byte-identical
        self.assertEqual(OUT["after"]["y.json"]["a2"]["body"], ["another line"])
        self.assertEqual(OUT["after"]["y.json"]["thread--a2"]["line"], "new line")
        self.assertEqual(
            OUT["after"]["y.json"]["r1"],
            {
                "kind": "atom",
                "body": ["old"],
                "topology": "flat",
                "visual": {"form": "x", "params": {}},
            },
        )

    def test_an_admitted_same_shape_declaration_reaches_no_authored_file(self):
        self.assertNotIn("same_shape", json.dumps(OUT["after"]))


if __name__ == "__main__":
    unittest.main()
