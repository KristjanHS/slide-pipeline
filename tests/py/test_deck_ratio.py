"""The synthesis-ratio gate (was a WARNING): the pure functions is_composed/ratio_lines driven on
fixtures, plus one stubbed main() run for the exit status. load_authored / DECK
are stubbed so no real store is read."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec as b  # noqa: E402

ATOMS = ["the gate runs on every commit"]


def _stamp(slides):
    return [{**s, "composed": b.is_composed(s, ATOMS)} for s in slides]


def _atom(stem, body, slot="s"):
    return {"kind": "atom", "stem": stem, "slot": slot, "body": body}


def _ratio():
    # below: 1 composed of 2 units; at: 3 of 4 -- the 75% boundary itself, so no WARN
    comp, mech = _atom("a", ["a wolf howls"]), _atom("m", ["the gate runs"])
    below = b.ratio_lines(_stamp([comp, mech]))
    at = b.ratio_lines(
        _stamp([comp, {**comp, "stem": "b"}, {**comp, "stem": "c"}, mech])
    )

    # run: three build slides of one tape stem count once; the divider leaves the population
    run = [
        {
            "kind": "build",
            "stem": "tape",
            "slot": "s",
            "reveal": i,
            "beats": [["x", "a wolf howls"]],
        }
        for i in (1, 2, 3)
    ]
    run_lines = b.ratio_lines(
        _stamp(run + [{"kind": "divider", "slot": "s", "title": "S"}])
    )

    # reserve: the reserve slot's atom and divider stay out of the population, counted apart
    res = b.ratio_lines(
        _stamp(
            [
                comp,
                _atom("r", ["a wolf howls"], slot="reserve"),
                {"kind": "divider", "slot": "reserve", "title": "R"},
            ]
        )
    )

    kinds = {
        "todo": b.is_composed({"kind": "todo", "stem": "t"}, ATOMS),
        "bridge": b.is_composed({"kind": "bridge", "stem": "x"}, ATOMS),
        "quoted": b.is_composed(_atom("q", ["the gate runs on every commit"]), ATOMS),
    }

    # exit: a real main() run whose one atom is a todo -- nothing composable, nothing gated
    b.load_authored = lambda: ({}, {})
    deck = {
        "talk": {"title": "T", "date": "D", "room": "R"},
        "slots": [{"id": "s", "claim": "c"}],
    }
    tmp = Path(tempfile.mkdtemp())
    (tmp / "deck.json").write_text(json.dumps(deck))
    b.DECK = tmp / "deck.json"
    b.DECK_SET = tmp / "no-set.json"  # a real deck-set.json never reaches main()
    parsed = [
        {
            "id": "s",
            "title": "S",
            "sections": [],
            "atoms": [
                {
                    "stem": "plain",
                    "evidence": "e",
                    "prose": "p",
                    "frontmatter": {
                        "title": "plain",
                        "level": "l",
                        "minutes": 5,
                        "notes": [],
                    },
                }
            ],
        }
    ]
    (tmp / "parsed.json").write_text(json.dumps(parsed))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = b.main(
            [str(tmp / "parsed.json"), str(tmp / "spec.json"), "all", "--partial"]
        )
    # gate: main() with build() stubbed to one composed + one quoted atom (50%) refuses
    b.build = lambda *a, **k: (
        {
            "slides": [
                {**s, "reveals": 1, "visual": {"form": s.get("stem")}}
                for s in _stamp([comp, mech, {"kind": "divider", "slot": "s"}])
            ]
        },
        None,
        {},
        [],
        [],
    )
    gate = io.StringIO()
    with contextlib.redirect_stdout(gate):
        gate_rc = b.main(
            [str(tmp / "parsed.json"), str(tmp / "spec.json"), "all", "--partial"]
        )
    return {
        "gate_rc": gate_rc,
        "gate_out": gate.getvalue().splitlines(),
        "below": below,
        "at": at,
        "run": run_lines,
        "res": res,
        "kinds": kinds,
        "rc": rc,
        "out": buf.getvalue().splitlines(),
    }


# Snapshot the shared build_spec globals this suite stubs, then restore after the module-level
# fixture so no stub leaks into a sibling suite (all run in one interpreter under `discover`).
_ORIG = (b.load_authored, b.DECK, b.build, b.DECK_SET)
try:
    R = _ratio()
finally:
    (b.load_authored, b.DECK, b.build, b.DECK_SET) = _ORIG


def _warns(lines):
    return [line for line in lines if line.startswith("FAIL")]


class FailBelowSilentAt(unittest.TestCase):
    def test_below_75_the_split_line_carries_a_fail_naming_the_gate(self):
        self.assertRegex(R["below"][0], r"^composed .* 1/2 unit\(s\) \(50\.0%\)")
        self.assertEqual(len(_warns(R["below"])), 1)
        self.assertIn("75", R["below"][1])

    def test_at_exactly_75_no_warn_prints(self):
        self.assertIn("3/4 unit(s) (75.0%)", R["at"][0])
        self.assertEqual(len(_warns(R["at"])), 0)


class CountingUnits(unittest.TestCase):
    def test_a_reveal_run_counts_as_one_unit_and_a_divider_as_none(self):
        self.assertIn("1/1 unit(s)", R["run"][0])

    def test_reserve_slides_sit_outside_the_population_counted_apart(self):
        self.assertRegex(R["res"][0], r"1/1 unit\(s\) \(100\.0%\), reserve 2 uncounted")
        self.assertEqual(len(_warns(R["res"])), 0)

    def test_a_todo_is_never_composed_a_bridge_is_a_quoted_body_is_not(self):
        self.assertEqual(R["kinds"], {"todo": False, "bridge": True, "quoted": False})


class ABlockingGate(unittest.TestCase):
    def test_main_below_the_target_refuses_and_exits_1(self):
        self.assertEqual(R["gate_rc"], 1)
        self.assertIn(
            "composed ...... 1/2 unit(s) (50.0%), reserve 0 uncounted", R["gate_out"]
        )
        self.assertIn("refusing: composed ratio is below the 75% gate", R["gate_out"])

    def test_main_with_no_composable_unit_exits_0(self):
        self.assertEqual(R["rc"], 0)
        self.assertIn(
            "composed ...... 0/0 unit(s) (100.0%), reserve 0 uncounted", R["out"]
        )


if __name__ == "__main__":
    unittest.main()
