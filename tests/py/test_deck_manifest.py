"""build_spec on fixtures: the manifest count,
audit() by kind, the unregistered-kind sweep, pass-1's thread map, the connectives seated on sample-root
bed-1 (rung noting) and the one-slot bridge WARN."""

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


def _manifest():
    b.load_authored = lambda: ({}, {})  # every atom unauthored -> a single todo slide
    deck = {
        "talk": {"title": "T", "date": "D", "room": "R"},
        "slots": [{"id": "s", "claim": "c"}],
    }
    fh = Path(tempfile.mkdtemp()) / "deck.json"
    fh.write_text(json.dumps(deck))
    b.DECK = fh

    def atom(stem):
        return {
            "stem": stem,
            "evidence": "e",
            "prose": "p",
            "frontmatter": {"title": stem, "level": "l", "minutes": 5, "notes": []},
        }

    # 1 slot (1 divider) + 2 atoms: "plain" reveals=1, "tape" reveals=3; full adds 3 pages.
    parsed = [
        {
            "id": "s",
            "title": "S",
            "atoms": [atom("plain"), atom("tape")],
            "sections": [],
        }
    ]

    with contextlib.redirect_stdout(io.StringIO()):
        spec, _, problems_full, _, holes = b.build(
            parsed, {"s"}, full=True, tapes={"tape": [[], [], []]}
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            b.report(spec, [], {}, parsed, {"s"}, holes)
        planned = int(
            next(
                x for x in buf.getvalue().splitlines() if x.startswith("planned slides")
            ).split()[2]
        )

        # (b) audit against a hand-built atom. src = prose + evidence + title + notes.
        atom_b = {
            "prose": "the gate runs on every commit",
            "evidence": "make check",
            "frontmatter": {"title": "the gate", "notes": ["blocking"]},
        }

        def entry(body):
            return {
                "body": [body],
                "visual": {"form": "x", "params": {}},
                "title": "the gate",
                "evidence": "make check",
                "notes": ["blocking"],
            }

        clean = b.audit(entry("the gate runs"), atom_b)  # fragment present in the atom
        alien = b.audit(
            entry("a wolf howls"), atom_b
        )  # a sentence the atom does not hold
        label = entry("the gate runs")
        label["visual"]["params"] = {"caption": "a wolf howls"}
        numbered = b.audit(entry("a wolf howls 41 times"), atom_b)
        monthed = b.audit(entry("the gate landed in March"), atom_b)
        misquote = b.audit({**entry("the gate runs"), "evidence": "make test"}, atom_b)
        # the shape gate: body/notes must be lists of lines, refused before any policy runs
        body_str = b.audit({**entry("the gate runs"), "body": "one\ntwo"}, atom_b)
        notes_str = b.audit({**entry("the gate runs"), "notes": "spoken"}, atom_b)
        # gap (a) wiring: audit_atom runs forms.params_problems on a drawable form.
        timeline_axis = b.audit(
            {
                **entry("the gate runs"),
                "visual": {"form": "timeline", "params": {"axis": "x"}},
            },
            atom_b,
        )

        shipped = {"a": atom_b, "b": atom_b}

        def bridge(title, anchors=("a", "b"), kind="bridge"):
            return {
                "kind": kind,
                "title": title,
                "notes": [],
                "anchors": list(anchors),
            }

        # (c) the connective slides: bed-1 is sample-root deck.json's first rung slot, so a
        # trailer on rung order 1 (remembering) owes its callback there
        def ratom(stem, rung):
            x = atom(stem)
            x["frontmatter"]["rung"] = rung
            return x

        climb = [
            {
                "id": "open",
                "title": "O",
                "sections": [],
                "atoms": [ratom("t1", "remembering"), ratom("t2", "noting")],
            },
            {
                "id": "bed-1",
                "title": "P",
                "sections": [],
                "atoms": [ratom("p1", "noting"), ratom("p2", "noting")],
            },
        ]
        store = {
            "bridge--bed-1--open": {
                **bridge("why the run", ("t1", "p1")),
                "slot": "open",
            },
            "bridge--bed-1--close": bridge("what the run settled", ("p2", "p1")),
            "callback--t1": bridge("the trailer, paid", ("t1",), "callback"),
        }

        def seats(entries):
            b.load_authored = lambda: (entries, {})
            spec_c, _, probs, missing, _ = b.build(climb, {"open", "bed-1"})
            own = ("bridge--", "callback--")
            return {
                "slots": sorted(
                    {
                        s["slot"]
                        for s in spec_c["slides"]
                        if s.get("stem", "").startswith("bridge--")
                    }
                ),
                "n": len(spec_c["slides"]),
                "seq": [s["kind"] + ":" + s.get("stem", "") for s in spec_c["slides"]],
                "stamps": [
                    [s.get("tag"), s.get("previewed")]
                    for s in spec_c["slides"]
                    if s["kind"] in b.ANCHORS
                ],
                "missing": [m for m in missing if m.startswith(own)],
                "probs": {k: v for k, v in probs.items() if k.startswith(own)},
            }

        conn = {
            "full": seats(store),
            "short": seats(
                {k: v for k, v in store.items() if k != "bridge--bed-1--close"}
            ),
            "stray": seats(
                {
                    **store,
                    "bridge--bed-1--open": bridge("why the run", ("t1", "t2")),
                    "callback--t1": bridge("the trailer, paid", ("p1",), "callback"),
                }
            ),
        }
        b.load_authored = lambda: (store, {})
        bridge_warn = b.bridge_lines(
            b.build(climb, {"open", "bed-1"})[0]["slides"], climb
        )

        # (d) the post-assembly sweep: a kind with no kinds.KINDS row is a reported problem
        b.load_authored = lambda: ({}, {})
        real_head = b.head
        b.head = lambda c, atoms: {**real_head(c, atoms), "kind": "nonesuch"}
        _, _, probs_unreg, _, _ = b.build(parsed, {"s"})
        b.head = real_head

        # (e) an authored atom no slot plans is stale data: build() reds, never skips
        b.load_authored = lambda: ({"ghost": {"kind": "atom"}}, {"ghost": "x.json"})
        try:
            b.build(parsed, {"s"})
            orphan = ""
        except SystemExit as exc:
            orphan = str(exc)

        # (f) pass 1's thread map: audited into problems; a short skeleton.json reds
        def th(line, toward):
            return {"kind": "thread", "line": line, "toward": toward}

        threads = {
            "thread--t1": th("opens the question the run answers", ["p1"]),
            "thread--t2": th("hands on to itself", ["t2"]),
            "thread--p1": th("answers the 3 asks", ["gone"]),
            "thread--p2": th("closes the run", ["p1"]),
        }
        full = {**store, **threads}
        b.load_authored = lambda: (full, {k: "skeleton.json" for k in full})
        thread_probs = {
            k: v
            for k, v in b.build(climb, {"open", "bed-1"})[2].items()
            if k.startswith("thread--")
        }
        cut = {k: v for k, v in full.items() if k != "thread--p2"}
        b.load_authored = lambda: (cut, {k: "skeleton.json" for k in cut})
        try:
            b.build(climb, {"open", "bed-1"})
            short = ""
        except SystemExit as exc:
            short = str(exc)

        return {
            "conn": conn,
            "bridge_warn": bridge_warn,
            "thread_probs": thread_probs,
            "short": short,
            "planned": planned,
            "nSlides": len(spec["slides"]),
            "orphan": orphan,
            "clean": clean,
            "alien": alien,
            "label": b.audit(label, atom_b),
            "numbered": numbered,
            "monthed": monthed,
            "misquote": misquote,
            "body_str": body_str,
            "notes_str": notes_str,
            "timeline_axis": timeline_axis,
            "bridge_ok": b.audit(bridge("why a gate follows a rule"), shipped),
            "bridge_date": b.audit(bridge("what changed in March"), shipped),
            "bridge_number": b.audit(bridge("the 3 rules that followed"), shipped),
            "bridge_anchor": b.audit(
                bridge("why a gate follows a rule", ("a", "gone")), shipped
            ),
            "bridge_one": b.audit(bridge("why a gate follows a rule", ("a",)), shipped),
            "callback_ok": b.audit(
                bridge("the trailer's gate, now built", ("a",), "callback"), shipped
            ),
            "nonesuch": b.audit(bridge("x", kind="nonesuch"), shipped),
            "unregistered": probs_unreg.get("nonesuch", []),
            "page_ok": b.audit({"kind": "toc", "rows": [["S", 10]]}, shipped, "s 10"),
            "page_toc": b.audit({"kind": "toc", "rows": [["S", 11]]}, shipped, "s 10"),
            "summary_atom": b.audit(
                {"kind": "summary", "rows": [["S", "41 commits"]]},
                {"a": {**atom_b, "prose": "41 commits"}},
                "s 10",
            ),
            "cover_atom": b.audit(
                {"kind": "cover", "title": "41 commits"},
                {"a": {**atom_b, "prose": "41 commits"}},
                "s 10",
            ),
            "built": problems_full,
        }


# Snapshot the shared build_spec globals this suite stubs, then restore after the module-level
# fixture so no stub leaks into a sibling suite (all run in one interpreter under `discover`).
_ORIG = (b.load_authored, b.DECK)
try:
    R = _manifest()
finally:
    (b.load_authored, b.DECK) = _ORIG


def _frag(problems):
    return [p for p in problems if p.startswith("fragment not in atom")]


class DeckManifestCount(unittest.TestCase):
    def test_planned_slides_equals_pages_dividers_atoms_reveal_extras(self):
        # pages 3 + dividers 1 + atoms 2 + reveal extras 2 (tape reveals=3 -> +2) = 8
        self.assertEqual(R["planned"], 8)
        # the reveals inflate the manifest past the un-expanded entries (nSlides == 6)
        self.assertGreater(R["planned"], R["nSlides"])

    def test_an_authored_atom_whose_stem_no_slide_ships_reds_the_build(self):
        self.assertEqual(
            R["orphan"], "atom ghost in x.json: the bundle ships no atom with this stem"
        )


class Pass1ThreadMap(unittest.TestCase):
    def test_clean_thread_silent_self_unresolved_numbered_named(self):
        self.assertEqual(
            R["thread_probs"],
            {
                "thread--t2": ["thread points at itself: t2"],
                "thread--p1": [
                    "number in thread: answers the 3 asks",
                    "thread toward does not resolve: gone",
                ],
            },
        )

    def test_a_skeleton_short_of_its_owed_ids_reds_naming_the_first(self):
        self.assertEqual(
            R["short"],
            "skeleton.json returns short of pass 1: 1 owed, first thread--p2",
        )

    def test_a_bridge_anchored_in_one_slot_warns_crossing_bridge_silent(self):
        self.assertEqual(
            R["bridge_warn"], ["WARN bridge--bed-1--close: anchors all in 'bed-1'"]
        )


STAMPS = [["P · OPEN", None], ["P · CALLBACK", "t1"], ["P · CLOSE", None]]


class ConnectiveSlides(unittest.TestCase):
    def test_open_follows_divider_callback_follows_open_close_ends_slot(self):
        self.assertEqual(
            R["conn"]["full"]["seq"],
            [
                "divider:",
                "todo:t1",
                "todo:t2",
                "divider:",
                "bridge:bridge--bed-1--open",
                "callback:callback--t1",
                "todo:p1",
                "todo:p2",
                "bridge:bridge--bed-1--close",
            ],
        )
        self.assertEqual(R["conn"]["full"]["slots"], ["bed-1"])
        self.assertEqual(R["conn"]["full"]["missing"], [])
        self.assertEqual(R["conn"]["full"]["stamps"], STAMPS)
        self.assertEqual(R["conn"]["full"]["probs"], {})

    def test_a_deleted_bridge_leaves_the_count_and_puts_a_todo_in_its_seat(self):
        self.assertEqual(R["conn"]["short"]["n"], R["conn"]["full"]["n"])
        self.assertEqual(R["conn"]["short"]["seq"][-1], "todo:bridge--bed-1--close")
        self.assertEqual(R["conn"]["short"]["missing"], ["bridge--bed-1--close"])

    def test_a_bridge_anchors_in_its_own_slot_and_a_callback_on_its_trailer(self):
        self.assertEqual(
            R["conn"]["stray"]["probs"],
            {
                "bridge--bed-1--open": [
                    "bridge names no anchor in its own slot bed-1: ['t1', 't2']"
                ],
                "callback--t1": ["callback anchor is not its trailer t1: ['p1']"],
            },
        )


class AuditComposedBody(unittest.TestCase):
    def test_a_body_atom_lacks_passes_same_words_as_a_label_red(self):
        self.assertEqual(R["alien"], [])
        self.assertEqual(len(_frag(R["label"])), 1)
        self.assertIn("a wolf howls", R["label"][0])
        self.assertEqual(R["clean"], [])

    def test_a_composed_body_owes_numbers_and_the_evidence_block_its_line(self):
        self.assertEqual(
            R["numbered"], ["number 41 not in atom: a wolf howls 41 times"]
        )
        self.assertEqual(
            R["monthed"], ["date March not in atom: the gate landed in March"]
        )
        self.assertEqual(
            R["misquote"], ["evidence is not the atom's own line: make test"]
        )


class AuditShapeGate(unittest.TestCase):
    def test_a_non_list_body_or_notes_is_refused_at_the_gate(self):
        self.assertEqual(R["body_str"], ["body must be a list of lines, got str"])
        self.assertEqual(R["notes_str"], ["notes must be a list of lines, got str"])

    def test_audit_atom_runs_params_problems_on_a_drawable_form(self):
        self.assertTrue(any("neither a marker shape" in p for p in R["timeline_axis"]))


class AuditInterpretive(unittest.TestCase):
    def test_a_bridge_carries_no_date_no_number_and_both_anchors_resolve(self):
        self.assertEqual(R["bridge_ok"], [])
        self.assertEqual(R["callback_ok"], [])
        self.assertEqual(R["bridge_date"], ["date in bridge: what changed in March"])
        self.assertEqual(
            R["bridge_number"], ["number in bridge: the 3 rules that followed"]
        )
        self.assertEqual(R["bridge_anchor"], ["bridge anchor does not resolve: gone"])
        self.assertEqual(R["bridge_one"], ["bridge names 1 anchors, owes 2 distinct"])

    def test_a_kind_with_no_policy_row_reds_instead_of_passing_unaudited(self):
        self.assertEqual(R["nonesuch"], ["no audit policy for kind 'nonesuch'"])

    def test_builds_sweep_reds_an_unregistered_kind_instead_of_skipping(self):
        self.assertEqual(
            R["unregistered"], ["unregistered kind 'nonesuch': no row in kinds.KINDS"]
        )


class AuditPage(unittest.TestCase):
    def test_a_page_number_answers_to_deck_json_only_summary_reads_an_atom(self):
        self.assertEqual(R["page_ok"], [])
        self.assertEqual(R["page_toc"], ["number 11 not in deck.json: 11"])
        self.assertEqual(R["summary_atom"], [])
        self.assertEqual(R["cover_atom"], ["number 41 not in deck.json: 41 commits"])

    def test_the_built_pages_pass_their_own_policy_on_a_clean_fixture(self):
        self.assertEqual(list(R["built"].keys()), [])


if __name__ == "__main__":
    unittest.main()
