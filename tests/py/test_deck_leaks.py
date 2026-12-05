"""forms.DEFAULT_COPY and build_spec's delivery refusal: template/scaffold text on a slide is a
NAMED build problem, not a wording slip. audit() names the phrase in any face field or the notes,
matches whole phrases only, and main() refuses non-zero naming the leak on the toc/divider/summary
rows a slot title reaches. Includes the inverted mutate-red: strike the phrase from DEFAULT_COPY and
the poisoned entry goes green, proving THIS check caught it.

Only existing DEFAULT_COPY phrases appear here (a leak-scan suite): no protected term is introduced."""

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
import forms as f  # noqa: E402

ATOM = {
    "frontmatter": {"title": "t", "notes": []},
    "prose": "c x s lorem ipsum todos",
    "evidence": "",
    "stem": "x",
}
BS = {"value": "?", "caption": "c", "context": ["x"], "source": "s"}


def _ent(**p):
    return {
        "body": [],
        "title": "t",
        "evidence": "",
        "notes": [],
        "visual": {"form": "big_stat", "params": dict(BS, **p)},
    }


def _run():
    out = {
        "poisoned": b.audit(_ent(caption="Lorem ipsum"), ATOM),
        "in_notes": b.audit({**_ent(), "notes": ["TODO: write the spoken line"]}, ATOM),
        "word_bound": b.audit(
            _ent(context=["todos"]), ATOM
        ),  # a fragment of a phrase is prose
        "clean": b.audit(_ent(), ATOM),
        "list_nonempty": len(f.DEFAULT_COPY) > 0,
    }
    # inverted mutate-red: strike the phrase from the list and the poisoned entry must go green
    kept = f.DEFAULT_COPY
    f.DEFAULT_COPY = tuple(p for p in kept if p != "lorem ipsum")
    out["struck"] = b.audit(_ent(caption="Lorem ipsum"), ATOM)
    f.DEFAULT_COPY = kept
    # end to end: a stubbed one-slot pack whose divider title leaks; main() must exit 1 naming it
    b.load_authored = lambda: ({}, {})
    d = Path(tempfile.mkdtemp())
    (d / "deck.json").write_text(
        json.dumps(
            {
                "talk": {"title": "T", "date": "D", "room": "R"},
                "slots": [{"id": "a", "claim": "ca"}],
            }
        )
    )
    b.DECK = d / "deck.json"
    b.DECK_SET = d / "no-set.json"  # a real deck-set.json never reaches main()
    (d / "parsed.json").write_text(
        json.dumps(
            [
                {
                    "id": "a",
                    "title": "Click to add title",
                    "atoms": [],
                    "sections": [],
                }
            ]
        )
    )
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out["exit"] = b.main([str(d / "parsed.json"), str(d / "spec.json")])
    out["ledger"] = buf.getvalue()
    (d / "parsed.json").write_text(
        json.dumps(
            [
                {
                    "id": "a",
                    "title": "A real title",
                    "atoms": [],
                    "sections": [],
                }
            ]
        )
    )
    with contextlib.redirect_stdout(io.StringIO()):
        out["exit_clean"] = b.main([str(d / "parsed.json"), str(d / "spec.json")])
    # a todo slide (atom with no visuals entry) never reaches audit(); under --partial it would ship
    todo_atom = {
        "stem": "a--x",
        "frontmatter": {
            "title": "Click to add title",
            "minutes": 1,
            "level": "orient",
            "notes": [],
        },
        "prose": "p",
        "evidence": "",
    }
    (d / "parsed.json").write_text(
        json.dumps(
            [
                {
                    "id": "a",
                    "title": "A real title",
                    "atoms": [todo_atom],
                    "sections": [],
                }
            ]
        )
    )
    with contextlib.redirect_stdout(io.StringIO()):
        out["exit_todo"] = b.main(
            [str(d / "parsed.json"), str(d / "spec.json"), "all", "--partial"]
        )
    return out


# Snapshot the shared globals this suite stubs, then restore after the module-level fixture so
# no stub leaks into a sibling suite (all suites run in one interpreter under `discover`).
_ORIG = (
    f.DEFAULT_COPY,
    b.load_authored,
    b.DECK,
    b.DECK_SET,
)
try:
    OUT = _run()
finally:
    (
        f.DEFAULT_COPY,
        b.load_authored,
        b.DECK,
        b.DECK_SET,
    ) = _ORIG


class DeckLeaks(unittest.TestCase):
    def test_names_the_leaked_phrase_in_any_face_field_notes_included(self):
        self.assertTrue(OUT["list_nonempty"])
        self.assertEqual(
            OUT["poisoned"], ["default copy 'lorem ipsum' in: Lorem ipsum"]
        )
        self.assertEqual(
            OUT["in_notes"],
            ["default copy 'todo' in: TODO: write the spoken line"],
        )

    def test_matches_whole_phrases_only_a_clean_entry_is_untouched(self):
        self.assertEqual(OUT["word_bound"], [])
        self.assertEqual(OUT["clean"], [])

    def test_goes_green_on_the_same_entry_once_the_phrase_leaves_default_copy(self):
        # the inverted mutate-red: this check, and nothing else in audit(), is what caught it
        self.assertEqual(OUT["struck"], [])

    def test_main_refuses_with_the_leak_named_and_passes_once_the_text_is_real(self):
        self.assertEqual(OUT["exit"], 1)
        # the slot title lands on the toc row, the divider and the summary row: one leak, three slides
        for kind in ("toc", "divider", "summary"):
            self.assertIn(
                f"LEAK {kind} :: default copy 'click to add title' in: Click to add title",
                OUT["ledger"],
            )
        self.assertIn("default copy .. 3 leak(s)", OUT["ledger"])
        self.assertIn(
            "refusing: 3 default-copy leak(s) -- toc: 'click to add title' in: Click to add title;",
            OUT["ledger"],
        )
        self.assertEqual(OUT["exit_clean"], 0)
        self.assertEqual(OUT["exit_todo"], 1)  # a todo slide's title is swept too


if __name__ == "__main__":
    unittest.main()
