"""The fused turn's `deck_set` -- each set_refusals red writes nothing,
a green set lands beside the store, and build_spec.main() applies the stored set before the ratio.
order_refusals runs on sample-root deck.json."""

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec as b  # noqa: E402
import content_root  # noqa: E402
import forms  # noqa: E402
import packs  # noqa: E402
import pass2_merge as m  # noqa: E402


def _pristine_load_authored():
    spec = importlib.util.spec_from_file_location(
        "build_spec_pristine_set", ROOT / "scripts/deck/build_spec.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.load_authored


def atom(stem):
    return {
        "stem": stem,
        "evidence": f"{stem} evidence",
        "prose": f"the gate runs for {stem}",
        "images": [],
        "frontmatter": {
            "title": stem,
            "level": "l",
            "evidence": "quote",
            "minutes": 5,
            "notes": ["spoken"],
            "rung": "asking",
            "question": "q",
        },
    }


PARSED = [
    {
        "id": "s",
        "title": "S",
        "sections": [],
        "atoms": [atom("a1"), atom("a2")],
    },
    {
        "id": "t",
        "title": "T",
        "atoms": [],
        "sections": [{"id": "x", "title": "X", "atoms": [atom("b1"), atom("b2")]}],
    },
    {
        "id": "reserve",
        "title": "R",
        "sections": [],
        "atoms": [atom("r1"), atom("r2")],
    },
]
S, TX = {"slot": "s"}, {"slot": "t", "section": "x"}
GREEN = {
    "kept": [
        {"stem": "a1", **S},
        {"stem": "a2", **S},
        {"stem": "b1", **TX},
        {"stem": "r1", **TX},
    ],
    "cut": ["b2", "r2"],
    "order": ["s", "t", "reserve"],
}
RUNG = {
    "order": 1,
    "rung": "asking",
    "from": "f",
    "unit": "u",
    "here_if": "here if",
    "next_move": "n",
}


def _run():
    orig = (
        b.DECK,
        b.DECK_SET,
        b.content_root.policies()["KEEP_ATOMS"],
        b.load_authored,
        packs.DECK,
        packs.LADDER,
        m.load_authored,
        m.AUTHORED,
    )
    try:
        tmp = Path(tempfile.mkdtemp())
        unittest.addModuleCleanup(shutil.rmtree, tmp, True)
        deck = {
            "talk": {"title": "T", "date": "D", "room": "R", "thesis": "the one line"},
            "slots": [
                {"id": "s", "claim": "cs"},
                {"id": "t", "claim": "ct", "rung": "asking", "step": "st"},
                {"id": "reserve", "claim": "cr", "pin": "last"},
            ],
        }
        (tmp / "deck.json").write_text(json.dumps(deck))
        (tmp / "rungs.json").write_text(json.dumps({"rungs": [RUNG]}))
        b.DECK = packs.DECK = tmp / "deck.json"
        packs.LADDER = tmp / "rungs.json"
        b.content_root.policies()["KEEP_ATOMS"] = 4
        m.load_authored = _pristine_load_authored()
        adir = tmp / "authored"
        adir.mkdir()
        m.AUTHORED = adir

        FORM = sorted(f for f, _, _ in forms.catalog())[0]
        pass0 = {"kind": "atom", "body": ["old"], "visual": {"form": "x", "params": {}}}
        thread0 = {"kind": "thread", "line": "old", "toward": ["a1"]}
        # pass0.json sorts before skeleton.json: a crash on the skeleton leaves a partial write
        (adir / "pass0.json").write_text(
            json.dumps({s: pass0 for s in ("a1", "a2", "b1", "b2", "r1", "r2")})
        )
        threads = {f"thread--{s}": thread0 for s in ("a2", "b1", "b2")}
        threads["thread--a1"] = {**thread0, "toward": ["b2", "b1"]}
        (adir / "skeleton.json").write_text(json.dumps(threads))

        def body(stem):
            return {
                "body": [f"{stem} composed"],
                "visual": {"form": FORM, "params": {}},
            }

        good = {s: body(s) for s in ("a1", "a2", "b1", "r1")}
        good.update({f"thread--{s}": {"line": "leans on"} for s in ("a1", "r1")})
        good["thread--a2"] = {"line": "leans on", "toward": ["b2", "b1"]}
        good["thread--b1"] = {"line": "leans on", "toward": ["b2"]}
        good.update(
            {
                f"bridge--t--{side}": {"title": "b", "notes": ["n"], "anchors": pair}
                for side, pair in (("open", ["b1", "r1"]), ("close", ["b1", "b2"]))
            }
        )

        def snapshot():
            return {str(p): p.read_text() for p in sorted(tmp.rglob("*.json"))}

        before = snapshot()

        def with_set(**change):
            return {**good, "deck_set": {**GREEN, **change}}

        def red(ret):
            try:
                probs = m.merge(packs.FUSED_PACK, ret, PARSED, adir)
            except (
                TypeError
            ) as exc:  # a mid-write crash: `wrote` still sees the partial write
                probs = [f"raised {exc!r}"]
            return {"probs": probs, "wrote": snapshot() != before}

        kept = GREEN["kept"]
        reds = {
            "unknown": red(with_set(cut=["b2", "r2", "zz"])),
            "both": red(with_set(cut=["b2", "r2", "a1"])),
            "neither": red(with_set(cut=["b2"])),
            "twice": red(with_set(cut=["b2", "r2", "r2"])),
            "reserve": red(
                with_set(kept=[*kept[:3], {"stem": "r1", "slot": "reserve"}])
            ),
            "no_section": red(with_set(kept=[*kept[:3], {"stem": "r1", "slot": "t"}])),
            "bad_section": red(
                with_set(kept=[*kept[:3], {"stem": "r1", **TX, "section": "zz"}])
            ),
            "section_on_s": red(
                with_set(kept=[kept[0], {"stem": "a2", **S, "section": "x"}, *kept[2:]])
            ),
            "count": red(with_set(kept=[*kept, {"stem": "b2", **TX}], cut=["r2"])),
            "floor": red(
                with_set(
                    kept=[kept[0], *kept[2:], {"stem": "b2", **TX}], cut=["a2", "r2"]
                )
            ),
            "none": red(dict(good)),
            "not_dict": red({**good, "deck_set": ["x"]}),
            "no_order": red(
                {**good, "deck_set": {k: v for k, v in GREEN.items() if k != "order"}}
            ),
            "order_unknown": red(with_set(order=["s", "t", "zz", "reserve"])),
            "order_twice": red(with_set(order=["s", "t", "s", "reserve"])),
            "order_missing": red(with_set(order=["s", "reserve"])),
            "cut_body": red({**with_set(), "b2": body("b2")}),
            "nested": red(
                {
                    **with_set(),
                    "bridge--t--open": {**good["bridge--t--open"], "anchors": [["b1"]]},
                }
            ),
        }
        green_ret = with_set()
        green = m.merge(packs.FUSED_PACK, green_ret, PARSED, adir)
        stored = json.loads((tmp / "deck-set.json").read_text())
        skeleton = json.loads((adir / "skeleton.json").read_text())
        owed = m.owed_stems(packs.FUSED_PACK, PARSED, GREEN)
        TS = {**GREEN, "order": ["t", "s", "reserve"]}
        reordered = {
            "ids": [s["id"] for s in b.apply_set(PARSED, TS)],
            "owed": m.owed_stems(packs.FUSED_PACK, PARSED, TS),
            "titles": [
                s["title"]
                for s in b.apply_set(
                    [
                        {**s, "title": f"Section {i} — {s['title']}"}
                        for i, s in enumerate(PARSED, 1)
                    ],
                    TS,
                )
            ],
        }
        still = m.still_owed(packs.FUSED_PACK, green_ret, PARSED, adir)

        # the render: every pool atom and budget line promised is carried
        ctx = packs.skeleton_context(PARSED)
        man = packs.context_manifest(
            packs.FUSED_PACK, packs.skeleton_atoms(PARSED), ctx
        )
        md = packs.render_skeleton(PARSED, ctx)
        pool = packs.pool_atoms(PARSED)
        lines = packs.budget_lines(ctx["budget"], len(pool))
        line0 = lines[0]
        render = {
            "whole": packs.missing_promises(md, man, pool),
            "no_r2": packs.missing_promises(
                md.replace(atom("r2")["prose"], ""), man, pool
            ),
            "no_budget": packs.missing_promises(md.replace(line0, ""), man, pool),
            "lines": lines,
        }

        # the population: main() applies the stored set before build() counts units
        PARAMS = {
            k: (["the gate runs"] * n if n else "the gate runs")
            for k, n in forms.REQUIRES[FORM].items()
        }
        composed = {
            s: {
                "kind": "atom",
                "body": ["runs the gate"],
                "visual": {"form": FORM, "params": dict(PARAMS)},
            }
            for s in ("a1", "a2", "b1", "b2", "r1", "r2")
        }
        b.load_authored = lambda: (composed, {})
        b.DECK_SET = tmp / "pop-set.json"
        b.DECK_SET.write_text(json.dumps(GREEN))
        (tmp / "parsed.json").write_text(json.dumps(PARSED))
        with contextlib.redirect_stdout(io.StringIO()):
            b.main(
                [str(tmp / "parsed.json"), str(tmp / "spec.json"), "all", "--partial"]
            )
        slides = json.loads((tmp / "spec.json").read_text())["slides"]
        b.DECK_SET.write_text(json.dumps(TS))
        with contextlib.redirect_stdout(io.StringIO()):
            b.main(
                [str(tmp / "parsed.json"), str(tmp / "spec.json"), "all", "--partial"]
            )
        ts_slides = json.loads((tmp / "spec.json").read_text())["slides"]
        b.DECK_SET.write_text(json.dumps({**GREEN, "cut": ["b2", "r2", "zz"]}))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                b.main([str(tmp / "parsed.json"), str(tmp / "spec.json")])
            refused = []
        except SystemExit as exc:
            refused = str(exc.code).splitlines()

        return json.loads(
            json.dumps(
                {
                    "reds": reds,
                    "green": green,
                    "stored": stored,
                    "skeleton": skeleton,
                    "owed": owed,
                    "reordered": reordered,
                    "ts_first_slot": next(
                        s["slot"]
                        for s in ts_slides
                        if "--" not in (s.get("stem") or "--")
                    ),
                    "ts_toc": next(
                        s["rows"][0][0] for s in ts_slides if s.get("kind") == "toc"
                    ),
                    "still": still,
                    "refused": refused,
                    "render": render,
                    "ratio": b.composed_ratio(slides)[1:],
                    "atoms": {
                        s["stem"]: s["slot"]
                        for s in slides
                        if "--" not in (s.get("stem") or "--")
                    },
                }
            )
        )
    finally:
        (
            b.DECK,
            b.DECK_SET,
            b.content_root.policies()["KEEP_ATOMS"],
            b.load_authored,
            packs.DECK,
            packs.LADDER,
            m.load_authored,
            m.AUTHORED,
        ) = orig


OUT = _run()
P = "deck_set: "
SHAPE = "not {kept: [{stem, slot, section?}], cut: [stem], order: [slot]}"


class SetRefusalsWriteNothing(unittest.TestCase):
    def test_each_red_names_its_line(self):
        want = {
            "unknown": P + "unknown stem zz",
            "both": P + "a1 both kept and cut",
            "neither": P + "r2 neither kept nor cut",
            "twice": P + "r2 listed twice",
            "reserve": P + "r1: unknown or reserve slot 'reserve'",
            "no_section": P + "r1: slot t needs a section of ['x']",
            "bad_section": P + "r1: slot t needs a section of ['x']",
            "section_on_s": P + "a2: slot s takes no section",
            "count": P + "5 kept, KEEP_ATOMS is 4",
            "floor": P + "slot s keeps 1, under its floor 2",
            "none": P + "none returned and none stored",
            "not_dict": P + SHAPE,
            "no_order": P + SHAPE,
            "order_unknown": P + "order names unknown slot zz",
            "order_twice": P + "order names s twice",
            "order_missing": P + "order misses slot t",
            "cut_body": "b2: not owed by pack deck",
            "nested": "bridge--t--open: anchors is not a list of stems",
        }
        for k, line in want.items():
            with self.subTest(k):
                self.assertIn(line, OUT["reds"][k]["probs"])

    def test_no_red_touched_the_store_or_the_set(self):
        self.assertEqual([k for k, r in OUT["reds"].items() if r["wrote"]], [])


class GreenSetLands(unittest.TestCase):
    def test_the_set_is_stored_beside_the_store(self):
        self.assertEqual(OUT["green"], [])
        self.assertEqual(OUT["stored"], GREEN)

    def test_new_skeleton_ids_are_created_and_cut_stems_stripped(self):
        sk = OUT["skeleton"]
        self.assertEqual(sk["thread--r1"]["kind"], "thread")
        self.assertEqual(sk["bridge--t--open"]["anchors"], ["b1", "r1"])
        self.assertEqual(sk["thread--a2"]["toward"], ["b1"])

    def test_an_entry_the_strip_leaves_short_is_stored_stripped_and_re_owed(self):
        self.assertEqual(OUT["skeleton"]["bridge--t--close"]["anchors"], ["b1"])
        self.assertEqual(OUT["skeleton"]["thread--b1"]["toward"], [])
        self.assertCountEqual(OUT["still"], ["bridge--t--close", "thread--b1"])

    def test_a_stored_toward_naming_a_cut_stem_is_stripped_too(self):
        self.assertEqual(OUT["skeleton"]["thread--a1"]["toward"], ["b1"])

    def test_owed_follows_the_kept_set(self):
        self.assertFalse({"b2", "r2", "thread--b2"} & set(OUT["owed"]))
        self.assertTrue({"r1", "thread--r1", "bridge--t--open"} <= set(OUT["owed"]))

    def test_order_runs_the_slots_and_owes_the_same(self):
        self.assertEqual(OUT["reordered"]["ids"], ["t", "s"])
        self.assertCountEqual(OUT["reordered"]["owed"], OUT["owed"])

    def test_order_renumbers_the_section_titles(self):
        self.assertEqual(OUT["reordered"]["titles"], ["Section 1 — T", "Section 2 — S"])


class RenderPromisesPoolAndBudget(unittest.TestCase):
    def test_a_dropped_reserve_atom_or_budget_line_is_named(self):
        self.assertEqual(OUT["render"]["whole"], [])
        self.assertEqual(OUT["render"]["no_r2"], ["pool: r2"])
        self.assertEqual(OUT["render"]["no_budget"], ["budget"])

    def test_the_budget_asks_for_order_with_its_pins(self):
        for line in (
            "- `order` names every slot once: `reserve` last.",
            "- `t` ascending; every other slot anywhere between.",
        ):
            with self.subTest(line):
                self.assertIn(line, OUT["render"]["lines"])


class MainAppliesTheStoredSet(unittest.TestCase):
    def test_cut_stems_yield_no_unit_and_a_promoted_one_counts(self):
        self.assertEqual(OUT["ratio"], [4, 0])
        self.assertEqual(OUT["atoms"], {"a1": "s", "a2": "s", "b1": "t", "r1": "t"})

    def test_a_stored_order_runs_the_spec(self):
        self.assertEqual((OUT["ts_first_slot"], OUT["ts_toc"]), ("t", "T"))

    def test_a_stored_set_the_parsed_deck_refuses_stops_the_build(self):
        self.assertIn(P + "unknown stem zz", OUT["refused"])


class OrderRefusals(unittest.TestCase):
    # sample-root deck.json: open pinned first; qa, reserve pinned last; bed-1 (rung 2), bed-2 (rung 3)
    DECK = content_root.ROOT / "content/deck.json"
    IDS = [s["id"] for s in json.loads(DECK.read_text())["slots"]]

    def refused(self, order):
        orig = (b.DECK, packs.DECK, packs.LADDER)
        b.DECK = packs.DECK = self.DECK
        packs.LADDER = content_root.ROOT / "content/rungs.json"
        try:
            return b.order_refusals(order, [{"id": i} for i in self.IDS])
        finally:
            (b.DECK, packs.DECK, packs.LADDER) = orig

    def moved(self, sid, before):
        order = [i for i in self.IDS if i != sid]
        return order[: order.index(before)] + [sid] + order[order.index(before) :]

    def test_source_order_is_green(self):
        self.assertEqual(self.refused(self.IDS), [])

    def test_a_pin_off_its_end_or_a_climb_down_is_red(self):
        want = {
            "start": (self.moved("bed-1", "open"), "order must start ['open']"),
            "end": (self.moved("reserve", "qa"), "order must end ['qa', 'reserve']"),
            "climb": (
                self.moved("bed-2", "bed-1"),
                "order climbs down at bed-1: rung 2 after 3",
            ),
        }
        for k, (order, line) in want.items():
            with self.subTest(k):
                self.assertIn(line, self.refused(order))


if __name__ == "__main__":
    unittest.main()
