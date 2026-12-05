"""forms.route: a void reroutes to a named form
or ends in the counted hole, and a declared topology the geometry contradicts walks on."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import build_spec  # noqa: E402
import forms as f  # noqa: E402


def _run():
    audit = build_spec.audit
    # a callout that states a figure, authored with the bar drawer's keys alongside its own
    both = {
        "line": "8 GB budget, 5.9 GiB required",
        "tag": "t",
        "supports": ["a"],
        "header": "h",
        "rows": [["a", "8 GB"], ["b", "5.9 GiB"], ["c", "1"]],
        "note": "n",
    }
    callout_only = {"line": "exits 0", "tag": "t", "supports": ["a"]}
    prose = {"line": "no figure here", "tag": "t", "supports": ["a"]}
    # the same prose callout, also carrying the big_stat keys (no figure), so a repeat has somewhere to go
    two_homes = dict(prose, value="many", caption="c", context=["x"], source="s")
    tp3 = {
        "source": "s",
        "top_header": "h",
        "top_chain": ["a", "b", "c"],
        "top_tag": "t",
        "bottom_header": "bh",
        "bottom_box": "bb",
        "bottom_tag": "bt",
    }
    tp2 = dict(tp3, top_chain=["a", "b"])
    bs = {"value": "many", "caption": "c", "context": ["x"], "source": "s"}
    sr = {
        "header": "h",
        "steps": ["a", "b", "c"],
        "outcome": "o",
        "outcome_label": "ol",
    }

    def atom(prose_):
        return {
            "frontmatter": {"title": "t", "notes": []},
            "prose": prose_,
            "evidence": "",
            "stem": "x",
        }

    def ent(v):
        return {
            "body": [],
            "title": "t",
            "evidence": "",
            "notes": [],
            "visual": {"form": "big_stat", "params": dict(bs, value=v)},
        }

    out = {
        "named": f.route("callout", both),
        "no_row_fits": f.route("callout", callout_only),
        "clean": f.route("callout", prose),
        "repeat": f.route("callout", two_homes, {"prev_form": "callout"}),
        "repeat_stuck": f.route("callout", prose, {"prev_form": "callout"}),
        "after_head": f.route("callout", prose, {"prev_form": None}),
        "undrawable": f.route("nope", {}),
        "kept": f.route(
            "big_stat", {"value": "55", "caption": "c", "context": ["x"], "source": "s"}
        ),
        "quantities": f.quantities(
            {"a": "CTranslate2 2025-07-31 .venv3 8 GB rule 2 -3 x/4"}
        ),
        # fixed cells: two_paths draws exactly two chain links; a third is dropped silently by the
        # drawer, so the count reroutes by name (steps_rail) when that drawer can consume the params
        "exact_ok": f.route("two_paths", tp2),
        "exact_named": f.route(
            "two_paths",
            dict(
                tp3, header="h", steps=tp3["top_chain"], outcome="o", outcome_label="ol"
            ),
        ),
        "exact_hole": f.route("two_paths", tp3),
        # a quantified form on an atom that states no figure walks on (or holes); the atom text is
        # what the build supplies, so a call without it cannot fire the row
        "qual_walk": f.route(
            "big_stat",
            dict(bs, line="l", tag="t", supports=["a"]),
            {"atom_text": "no size stated"},
        ),
        "qual_hole": f.route(
            "big_stat", bs, {"atom_text": "the review said nothing about size"}
        ),
        "qual_words": f.route(
            "big_stat", bs, {"atom_text": "around sixty lines of it"}
        ),
        "qual_one": f.states_figure("one file governs the rest"),
        "qual_noctx": f.route("big_stat", bs),
        # unknown is dashed, never guessed: the mark is admitted, a stand-in where the atom says
        # "never measured" is refused, and a plain atom takes a plain value
        "unk_ok": audit(ent("?"), atom("the count was never measured c x s")),
        # the mark is admitted in ANY value field, not only the figure field
        "unk_anyfield": audit(
            {
                "body": [],
                "title": "t",
                "evidence": "",
                "notes": [],
                "visual": {
                    "form": "big_stat",
                    "params": dict(bs, value="55", context=["?"]),
                },
            },
            atom("c s 55"),
        ),
        "unk_standin": audit(
            ent("about forty"), atom("the count was never measured c x s about forty")
        ),
        "unk_plain": audit(ent("about forty"), atom("c x s about forty")),
        # an unknown-marked atom keeps its dashed big_stat (not walked off as qualitative);
        # bare "unknown" and "third-party" are prose, not a mark and not a figure
        "unk_route": f.route(
            "big_stat",
            dict(bs, value="?"),
            {"atom_text": "the count was never measured"},
        ),
        "unk_is_q": f.UNKNOWN,
        "unk_bare": audit(
            ent("about forty"), atom("a stack unknown to me c x s about forty")
        ),
        "third_party": f.states_figure("a third-party licence gate"),
        # topology: a declared relation the geometry contradicts walks the entry on (or holes);
        # a matching one and an undeclared one are left alone, so the row is not refusing everything
        "topo_ok": f.route("steps_rail", sr, {"topology": "ordered"}),
        "topo_noctx": f.route("steps_rail", sr),
        "topo_hole": f.route("steps_rail", sr, {"topology": "flat"}),
        "topo_walk": f.route(
            "steps_rail",
            dict(sr, line="l", tag="t", supports=["a"]),
            {"topology": "flat"},
        ),
        "topo_all": sorted(f.TOPOLOGY) == sorted(f.DRAWABLE),
    }
    # Normalise tuples->lists as a JSON round trip would.
    return json.loads(json.dumps(out))


OUT = _run()


class FormsRouteReroutesAndRefuses(unittest.TestCase):
    def test_walks_a_quantity_bearing_callout_to_ranked_bars(self):
        self.assertEqual(
            OUT["named"],
            ["ranked_bars", ["callout (forbid quantity_bearing) -> ranked_bars"]],
        )

    def test_falls_through_to_the_counted_hole_when_no_row_fits(self):
        self.assertEqual(
            OUT["no_row_fits"], [None, ["callout (forbid quantity_bearing) -> hole"]]
        )
        self.assertEqual(
            OUT["undrawable"], [None, ["nope (form 'nope' has no drawer) -> hole"]]
        )

    def test_leaves_a_clean_entry_on_its_authored_form_with_an_empty_trail(self):
        self.assertEqual(
            OUT["kept"], ["big_stat", []]
        )  # QUANTITY_KEEP holds the figure
        self.assertEqual(OUT["clean"], ["callout", []])
        self.assertEqual(OUT["after_head"], ["callout", []])

    def test_reroutes_a_slide_repeating_its_predecessor_form(self):
        self.assertEqual(
            OUT["repeat"],
            ["big_stat", ["callout (forbid same_form_as_prev) -> big_stat"]],
        )
        # with nowhere to go the repeat still holes rather than repeating
        self.assertEqual(
            OUT["repeat_stuck"], [None, ["callout (forbid same_form_as_prev) -> hole"]]
        )

    def test_reroutes_a_fixed_cell_form_off_its_exact_count(self):
        self.assertEqual(OUT["exact_ok"], ["two_paths", []])
        why = "two_paths (param 'top_chain' has 3; two_paths draws exactly 2)"
        self.assertEqual(OUT["exact_named"], ["steps_rail", [f"{why} -> steps_rail"]])
        self.assertEqual(OUT["exact_hole"], [None, [f"{why} -> hole"]])

    def test_walks_a_quantified_form_off_an_atom_that_states_no_figure(self):
        self.assertEqual(
            OUT["qual_walk"],
            ["callout", ["big_stat (forbid qualitative_atom) -> callout"]],
        )
        self.assertEqual(
            OUT["qual_hole"], [None, ["big_stat (forbid qualitative_atom) -> hole"]]
        )
        self.assertEqual(OUT["qual_words"], ["big_stat", []])  # "sixty" is a figure
        self.assertEqual(OUT["qual_one"], False)  # "one" is a determiner, not a figure
        self.assertEqual(
            OUT["qual_noctx"], ["big_stat", []]
        )  # no atom text, no verdict

    def test_admits_the_unknown_mark_and_refuses_a_stand_in(self):
        self.assertEqual(OUT["unk_ok"], [])
        self.assertEqual(
            OUT["unk_standin"],
            [
                "atom marks the figure unknown; param 'value' must be the unknown mark "
                "'?', got: about forty"
            ],
        )
        self.assertEqual(OUT["unk_plain"], [])
        self.assertEqual(OUT["unk_anyfield"], [])  # the mark needs no atom fragment
        self.assertEqual(OUT["unk_is_q"], "?")  # the sentinel the visuals JSON authors
        self.assertEqual(OUT["unk_route"], ["big_stat", []])
        self.assertEqual(OUT["unk_bare"], [])
        self.assertEqual(OUT["third_party"], False)

    def test_refuses_a_form_whose_geometry_contradicts_the_declared_topology(self):
        self.assertEqual(OUT["topo_ok"], ["steps_rail", []])
        self.assertEqual(OUT["topo_noctx"], ["steps_rail", []])  # undeclared: unchecked
        self.assertEqual(
            OUT["topo_hole"], [None, ["steps_rail (forbid topology_mismatch) -> hole"]]
        )
        self.assertEqual(
            OUT["topo_walk"],
            ["callout", ["steps_rail (forbid topology_mismatch) -> callout"]],
        )
        self.assertEqual(OUT["topo_all"], True)

    def test_counts_standalone_figures_only(self):
        self.assertEqual(OUT["quantities"], ["8", "2", "-3"])


if __name__ == "__main__":
    unittest.main()
