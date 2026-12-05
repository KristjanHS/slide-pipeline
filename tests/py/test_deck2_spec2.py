"""spec2.py assembles the v2 spec (todo per owed id, frame, rungs), refuses
off-outline files, and audits each filed slide against its cited sections only; on sample-root."""

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENVPY = ROOT / ".venv/bin/python"
RENDER = ROOT / "scripts/deck/render.py"
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import audit  # noqa: E402
import build_spec  # noqa: E402
import outline  # noqa: E402
import spec2  # noqa: E402

ATOM = "atom:watering--check-the-soil-first"
QUOTE = "Soil still damp at the knuckle, skipped the watering."
PACK = [
    "# pack",
    "### The thesis",
    "The thesis names 42 turns.",
    "### The ladder",
    "The ladder has 17 rungs.",
    "### The storyline",
    "Nobody cites this one.",
]
SECTIONS = [
    {"id": "context:thesis", "lines": [2, 3]},
    {"id": "context:ladder", "lines": [4, 5]},
    {"id": "context:storyline", "lines": [6, 7]},
]
SLOTS = outline._slots(outline.DECK_JSON)


def slide(n: int, kind: str, cites: list[str]) -> dict:
    return {
        "id": f"bed-1-0{n}",
        "slot": "bed-1",
        "section": None,
        "kind": kind,
        "title": f"Title {n}",
        "claim": "c",
        "key_line": 0,
        "cites": cites,
    }


def statement(text: str, cites: list[str]) -> dict:
    return {
        "id": "bed-1-01",
        "kind": "statement",
        "label": "A topic",
        "text": text,
        "cites": cites,
    }


def budget(n: int):
    """A fake `fits`: a body fits the floor while its characters total at most n."""
    return lambda lines, _entry=None: sum(map(len, lines)) <= n


def text_visual(body: list[str]) -> dict:
    visual = {"form": "callout", "params": {"tag": "t"}}
    return {
        "id": "s",
        "kind": "text_visual",
        "title": "T",
        "body": body,
        "visual": visual,
    }


def compare(n_left: int, n_right: int) -> dict:
    col = lambda head, n: {"head": head, "rows": [f"{head}{i}" for i in range(n)]}  # noqa: E731
    return {
        "id": "s",
        "kind": "compare",
        "title": "T",
        "left": col("L", n_left),
        "right": col("R", n_right),
    }


class SplitTest(unittest.TestCase):
    def test_split_count(self):
        body = [str(i) for i in range(6)]
        pieces, _ = spec2.split(text_visual(body), budget(10**6))
        self.assertEqual([p["body"] for p in pieces], [body[:4], body[4:]])
        pieces, _ = spec2.split(compare(7, 3), budget(0))
        rows = [(p["left"]["rows"], p["right"]["rows"]) for p in pieces]
        self.assertEqual(
            rows,
            [(["L0", "L1", "L2", "L3", "L4"], ["R0", "R1", "R2"]), (["L5", "L6"], [])],
        )

    def test_split_flags_an_all_null_piece_column(self):
        c = compare(6, 6)
        gap = {**c, "left": {"head": "L", "rows": ["a", "b", "c", "d", "e", None]}}
        _, problems = spec2.split(gap, budget(0))
        self.assertEqual(problems, ["a compare piece has an all-null column"])

    def test_split_fit(self):
        body = ["a" * 10, "b" * 10, "c" * 10, "d" * 10]
        pieces, problems = spec2.split(text_visual(body), budget(25))
        self.assertEqual(
            ([p["body"] for p in pieces], problems), ([body[:2], body[2:]], [])
        )

    def test_cont_shape(self):
        extra = {"cites": ["context:thesis"], "rung": 3}
        tv, _ = spec2.split({**text_visual(["a" * 10] * 3), **extra}, budget(10))
        cmp, _ = spec2.split({**compare(6, 6), **extra}, budget(0))
        for pieces in (tv, cmp):
            self.assertEqual(
                [p["id"] for p in pieces], ["s", "s-c1", "s-c2"][: len(pieces)]
            )
            for p in pieces[1:]:
                self.assertEqual(p["title"], "T (cont.)")
                self.assertEqual(
                    {k: p[k] for k in ("kind", "cites", "rung")},
                    {"kind": pieces[0]["kind"], **extra},
                )
        self.assertEqual([p["visual"] for p in tv], [tv[0]["visual"]] * 3)
        self.assertEqual(
            [(p["left"]["head"], p["right"]["head"]) for p in cmp], [("L", "R")] * 2
        )

    def test_refrain_rides_the_last_piece_only(self):
        tv, _ = spec2.split({**text_visual(["a"] * 9), "refrain": "r"}, budget(10**6))
        self.assertEqual([p.get("refrain") for p in tv], [None, None, "r"])

    def test_date_rides_every_piece(self):
        span = ["2025-12-07", "2026-04-25"]
        tv, _ = spec2.split({**text_visual(["a"] * 9), "date": span}, budget(10**6))
        cmp, _ = spec2.split({**compare(6, 6), "date": "2025-06"}, budget(0))
        self.assertEqual([p.get("date") for p in tv], [span] * 3)
        self.assertEqual([p.get("date") for p in cmp], ["2025-06"] * 2)


class Spec2Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.slides = self.tmp / "slides"
        self.slides.mkdir()
        self.out, self.yld = self.tmp / "spec.json", self.tmp / "yield.md"
        media = json.loads(spec2.MEDIA_JSON.read_text(encoding="utf-8"))
        media["cites"] = [c for c in media["cites"] if c.startswith("atom:")]
        media["description"] = media["description"][-1:]  # the figure-free line
        media.pop("after")  # names a bed-2 id; the fixture outline has no bed-2
        (self.tmp / "media.json").write_text(json.dumps(media))
        self.doc = {
            "brief_version": 2,
            "slides": [
                slide(1, "statement", ["context:thesis"]),
                slide(2, "quote", [ATOM]),
            ],
        }
        (self.tmp / "brief.json").write_text(
            json.dumps({"version": 2, "key_lines": [{"message": "m"}]})
        )
        ctx = {
            "brief_version": 2,
            "brief": str(self.tmp / "brief.json"),
            "sections": SECTIONS,
        }
        (self.tmp / "context.json").write_text(json.dumps(ctx))
        (self.tmp / "deck2.md").write_text("\n".join(PACK) + "\n")

    def run_spec(self, *files: dict, argv: list[str] | None = None) -> tuple[int, str]:
        (self.tmp / "outline.json").write_text(json.dumps(self.doc))
        for f in files:
            (self.slides / f"{f['id']}.json").write_text(json.dumps(f))
        base = [
            "--outline",
            str(self.tmp / "outline.json"),
            "--context",
            str(self.tmp / "context.json"),
        ]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = spec2.main(
                (argv or base)
                + ["--slides", str(self.slides), "--pack", str(self.tmp / "deck2.md")]
                + ["--out", str(self.out), "--yield", str(self.yld)]
                + ["--media", str(self.tmp / "media.json")]
            )
        return code, buf.getvalue()

    def spec(self) -> list[dict]:
        return json.loads(self.out.read_text(encoding="utf-8"))["slides"]

    def test_owed_id_renders_todo(self):
        code, out = self.run_spec(
            statement("The thesis names 42 turns.", ["context:thesis"])
        )
        self.assertEqual(code, 0, out)
        by_id = {s["id"]: s for s in self.spec() if "id" in s}
        self.assertEqual(by_id["bed-1-01"]["kind"], "statement")
        self.assertEqual(
            {k: by_id["bed-1-02"][k] for k in ("kind", "title")},
            {"kind": "todo", "title": "Title 2"},
        )

    def test_left_outline_refuses(self):
        stray = {**statement("x", ["context:thesis"]), "id": "bed-1-09"}
        code, out = self.run_spec(stray)
        self.assertEqual(code, 1)
        self.assertIn("bed-1-09 · not in the outline", out)
        self.assertFalse(self.out.exists())

    def test_body_not_list_refuses(self):
        self.doc["slides"][0]["kind"] = "text_visual"
        code, out = self.run_spec(
            {**text_visual("The thesis names 42 turns."), "id": "bed-1-01"}
        )
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · body must be a list of strings", out)

    def test_statement_owes_a_label(self):
        ok = statement("The thesis names 42 turns.", ["context:thesis"])
        for label, shown in (
            (None, "None"),
            ("One", "'One'"),
            ("a b c d e f", "'a b c d e f'"),
        ):
            code, out = self.run_spec({**ok, "label": label})
            self.assertEqual(code, 1, out)
            self.assertIn(
                f"bed-1-01 · statement label must be 2-5 words: {shown}", out
            )
        self.assertEqual(self.run_spec({**ok, "label": "a b c d e"})[0], 0)

    def test_statement_paragraph_caps(self):
        cites = ["context:thesis"]
        cap = spec2.kinds.STATEMENT_PARA_MAX
        code, out = self.run_spec(statement("x" * cap + "\n\n" + "y" * cap, cites))
        self.assertEqual(code, 0, out)
        code, out = self.run_spec(statement("x" * (cap + 1), cites))
        self.assertEqual(code, 1)
        self.assertIn(
            f"bed-1-01 · statement paragraph 1 is {cap + 1} chars, cap {cap}", out
        )
        code, out = self.run_spec(statement("a\n\nb\n\nc", cites))
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · statement text has 3 paragraphs, cap 2", out)

    def test_statement_bullets_and_closing_caps(self):
        cap = spec2.kinds.STATEMENT_PARA_MAX
        ok = statement("A lead line.", ["context:thesis"])
        code, out = self.run_spec(
            {**ok, "bullets": ["a", "x" * cap], "closing": "y" * cap}
        )
        self.assertEqual(code, 0, out)
        code, out = self.run_spec({**ok, "bullets": ["a", "x" * (cap + 1)]})
        self.assertEqual(code, 1)
        self.assertIn(
            f"bed-1-01 · statement bullet 2 is {cap + 1} chars, cap {cap}", out
        )
        code, out = self.run_spec({**ok, "closing": "y" * (cap + 1)})
        self.assertEqual(code, 1)
        self.assertIn(
            f"bed-1-01 · statement closing is {cap + 1} chars, cap {cap}", out
        )
        for empty in ([], "a bullet"):
            code, out = self.run_spec({**ok, "bullets": empty})
            self.assertEqual(code, 1)
            self.assertIn("statement bullets must be a non-empty list of strings", out)

    def test_statement_closing_note_caps(self):
        cap = spec2.kinds.STATEMENT_PARA_MAX
        ok = {**statement("A lead line.", ["context:thesis"]), "closing": "The close."}
        self.assertEqual(self.run_spec({**ok, "closing_note": "n" * cap})[0], 0)
        code, out = self.run_spec({**ok, "closing_note": "n" * (cap + 1)})
        self.assertEqual(code, 1)
        self.assertIn(
            f"bed-1-01 · statement closing_note is {cap + 1} chars, cap {cap}", out
        )
        code, out = self.run_spec({**ok, "closing_note": " "})
        self.assertEqual(code, 1)
        self.assertIn(
            "bed-1-01 · statement closing_note must be a non-empty string", out
        )
        bare = {k: v for k, v in ok.items() if k != "closing"}
        code, out = self.run_spec({**bare, "closing_note": "a note"})
        self.assertEqual(code, 1)
        self.assertIn(
            "bed-1-01 · statement closing_note needs a closing to sit under", out
        )

    def test_compare_null_row_is_a_gap_but_never_a_whole_column(self):
        c = compare(2, 2)
        gap = {**c, "left": {"head": "L", "rows": ["L0", None, "L2"]}}
        self.assertEqual(spec2.shape_problems(gap), [])
        empty = {**c, "right": {"head": "R", "rows": [None, None]}}
        self.assertEqual(
            spec2.shape_problems(empty), ["compare column rows are all null"]
        )

    def test_subtitle_kind_and_caps(self):
        cap = spec2.kinds.SUBTITLE_MAX
        tv = {**text_visual(["One line."]), "id": "bed-1-01", "kind": "text_visual"}
        self.assertEqual(spec2.shape_problems({**tv, "subtitle": "s" * cap}), [])
        self.assertEqual(
            spec2.shape_problems({**tv, "subtitle": "s" * (cap + 1)}),
            [f"subtitle is {cap + 1} chars, cap {cap}"],
        )
        self.assertEqual(
            spec2.shape_problems({**tv, "subtitle": ["s"]}),
            ["subtitle must be a non-empty string"],
        )
        ok = statement("A lead line.", ["context:thesis"])
        code, out = self.run_spec({**ok, "subtitle": "a subtitle"})
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · subtitle on a 'statement' slide: only", out)

    def test_subtitle_and_closing_note_are_audited_face_text(self):
        ok = {**statement("A lead line.", ["context:thesis"]), "closing": "The close."}
        code, out = self.run_spec({**ok, "closing_note": "Of 17 rungs."})
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · number 17 not in", out)
        self.doc["slides"][0]["kind"] = "text_visual"
        tv = {**text_visual(["One line."]), "cites": ["context:thesis"]}
        files = {"bed-1-01": {**tv, "subtitle": "Of 17 rungs."}}
        ctx = {"sections": SECTIONS}
        slides, problems = spec2.assemble(
            self.doc, files, ctx, PACK, {}, {}, budget(10**6)
        )
        self.assertIn(
            "bed-1-01 · number 17 not in its cited sections: Of 17 rungs.", problems
        )
        # the slide file authors `subtitle`; the outline's title overwrites the file's
        entry = next(s for s in slides if s.get("id") == "bed-1-01")
        self.assertEqual(
            (entry["title"], entry["subtitle"]), ("Title 1", "Of 17 rungs.")
        )

    def test_refrain_caps(self):
        cap = spec2.kinds.REFRAIN_MAX
        ok = statement("A lead line.", ["context:thesis"])
        self.assertEqual(self.run_spec({**ok, "refrain": "r" * cap})[0], 0)
        code, out = self.run_spec({**ok, "refrain": "r" * (cap + 1)})
        self.assertEqual(code, 1)
        self.assertIn(f"bed-1-01 · refrain is {cap + 1} chars, cap {cap}", out)
        for bad in (["a line"], " "):
            code, out = self.run_spec({**ok, "refrain": bad})
            self.assertEqual(code, 1)
            self.assertIn("bed-1-01 · refrain must be a non-empty string", out)

    def test_refrain_is_audited_face_text(self):
        ok = statement("A lead line.", ["context:thesis"])
        word = next(w for w in audit.banned() if not any(c.isdigit() for c in w))
        code, out = self.run_spec({**ok, "refrain": f"Which {word} check?"})
        self.assertEqual(code, 1)
        self.assertIn(f"bed-1-01 · banned '{word}'", out)
        code, out = self.run_spec({**ok, "refrain": "Which of 17 rungs?"})
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · number 17 not in", out)

    def test_date_shape_refuses(self):
        ok = statement("A lead line.", ["context:thesis"])
        code, out = self.run_spec({**ok, "date": "2025-13"})
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · date must be YYYY-MM-DD, YYYY-MM or a two-item", out)

    def test_date_is_audited_once_per_date(self):
        pack = (
            PACK[:2]
            + ["The thesis names 42 turns on 2025-08-07, in 2025-06."]
            + PACK[3:]
        )
        (self.tmp / "deck2.md").write_text("\n".join(pack) + "\n")
        ok = statement("A lead line.", ["context:thesis"])
        policies = spec2.content_root.policies()
        span_ok = mock.patch.dict(policies, DATE_SPAN_IDS=["bed-1-01"])
        with span_ok:
            for sourced in ("2025-08-07", "2025-06", ["2025-06", "2025-08-07"]):
                code, out = self.run_spec({**ok, "date": sourced})
                self.assertEqual(code, 0, out)
            code, out = self.run_spec({**ok, "date": ["2025-08-09", "2025-09"]})
        self.assertEqual(code, 1)
        lines = [ln for ln in out.splitlines() if ln.startswith("bed-1-01 · ")]
        self.assertEqual(
            lines,
            [
                "bed-1-01 · date 2025-08-09 not in its cited sections: the date field",
                "bed-1-01 · date 2025-09 not in its cited sections: the date field",
            ],
        )

    def test_kind_mismatch_refuses(self):
        code, out = self.run_spec(
            {**statement("x", ["context:thesis"]), "kind": "quote"}
        )
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · kind 'quote' ≠ outline 'statement'", out)
        self.assertFalse(self.out.exists())

    def test_integer_traced_per_section(self):
        code, out = self.run_spec(
            statement("The ladder has 17 rungs.", ["context:thesis"])
        )
        self.assertEqual(code, 1)
        self.assertIn("bed-1-01 · number 17 not in", out)
        cited = ["context:thesis", "context:ladder"]
        code, out = self.run_spec(statement("The ladder has 17 rungs.", cited))
        self.assertEqual(code, 0, out)

    def test_speaker_cite_sources_the_face(self):
        cited = ["context:thesis", "brief:speaker.why_back"]
        face = statement("I was twenty years away.", cited)
        self.doc["slides"][0]["cites"] = cited
        code, out = self.run_spec(face)
        self.assertEqual(code, 1)
        self.assertIn("brief has no speaker.why_back", out)
        brief = {"version": 2, "key_lines": [{"message": "m"}]}
        brief["speaker"] = {"why_back": {"text": "twenty years away", "evidence": []}}
        (self.tmp / "brief.json").write_text(json.dumps(brief))
        code, out = self.run_spec(face)
        self.assertEqual(code, 0, out)

    def test_banned_word_reds(self):
        word = next(w for w in audit.banned() if not any(c.isdigit() for c in w))
        code, out = self.run_spec(statement(f"A {word} turn.", ["context:thesis"]))
        self.assertEqual(code, 1)
        self.assertIn(f"bed-1-01 · banned '{word}'", out)

    def test_quote_verbatim(self):
        quote = {"id": "bed-1-02", "kind": "quote", "cites": [ATOM]}
        code, out = self.run_spec({**quote, "quote": {"text": QUOTE, "source": "s"}})
        self.assertEqual(code, 0, out)
        code, out = self.run_spec(
            {**quote, "quote": {"text": "unexpected dot", "source": "s"}}
        )
        self.assertEqual(code, 1)
        self.assertIn("bed-1-02 · quote not verbatim", out)

    def test_rung_on_every_slide(self):
        code, out = self.run_spec(
            statement("The thesis names 42 turns.", ["context:thesis"])
        )
        self.assertEqual(code, 0, out)
        slides = self.spec()
        for s in slides:
            self.assertIsInstance(s.get("rung"), int, s)
            self.assertIsInstance(s.get("rung_total"), int, s)
        self.assertEqual((slides[0]["kind"], slides[0]["rung"]), ("cover", 0))
        self.assertEqual(slides[-1]["rung"], slides[-1]["rung_total"])

    def test_frame_optional(self):
        self.assertEqual(self.run_spec()[0], 0)
        divs = [s for s in self.spec() if s["kind"] == "divider"]
        self.assertEqual([d["slot"] for d in divs], [s["id"] for s in SLOTS])
        self.assertFalse(any("line" in d for d in divs))
        pages_rows = build_spec.pages(SLOTS, [])[1][0]["rows"]
        self.assertEqual(self.spec()[-1]["rows"], pages_rows)
        self.doc["dividers"] = {s["id"]: f"line {s['id']}" for s in SLOTS}
        p4, p5 = (next(s for s in SLOTS if s["id"] == i) for i in ("bed-1", "bed-2"))
        # a stale topic half and a bare slot title are both rebuilt from deck.json; a row
        # naming no slot (the closing line) rides as written
        self.doc["summary"] = [
            [f"Stale topic · {p5['title']}", "c5"],
            [p4["title"], "c4"],
            ["a", "b"],
        ]
        self.assertEqual(self.run_spec()[0], 0)
        divs = [s for s in self.spec() if s["kind"] == "divider"]
        self.assertEqual([d["line"] for d in divs], [f"line {s['id']}" for s in SLOTS])
        self.assertEqual(
            self.spec()[-1]["rows"],
            [
                [f"{p5['topic']} · {p5['title']}", "c5"],
                [f"{p4['topic']} · {p4['title']}", "c4"],
                ["a", "b"],
            ],
        )

    @unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
    def test_frame_draws_no_minutes(self):
        self.assertEqual(self.run_spec()[0], 0)
        frame = [s for s in self.spec() if s["kind"] in ("divider", "toc")]
        self.assertEqual(sum(s["kind"] == "toc" for s in frame), 1)
        spec, out = self.tmp / "frame.json", self.tmp / "frame.pptx"
        spec.write_text(json.dumps({"slides": frame}), encoding="utf-8")
        run = subprocess.run(
            [str(VENVPY), str(RENDER), str(spec), str(out)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        with zipfile.ZipFile(out) as z:
            for n, s in enumerate(frame, 1):
                xml = z.read(f"ppt/slides/slide{n}.xml").decode("utf-8")
                drawn = re.findall(r"<a:t>([^<]*)</a:t>", xml)
                self.assertTrue(drawn, s)
                self.assertFalse([t for t in drawn if re.search(r"\d+ min\b", t)], s)

    def test_yield_lists_uncited(self):
        cited = ["context:thesis", "context:ladder"]
        code, out = self.run_spec(statement("The thesis names 42 turns.", cited))
        self.assertEqual(code, 0, out)
        text = self.yld.read_text(encoding="utf-8")
        self.assertIn("| `context:ladder` | bed-1-01 |", text)
        self.assertLess(
            text.index("`context:ladder`"), text.index("| `context:storyline` | — |")
        )

    def test_yield_resolves_cites(self):
        ids = ["chapter:01-x", "atom:a-b", "context:thesis", "context:ladder"]
        ctx = {"sections": [{"id": i} for i in ids]}
        rows = {"h": {"ref": "chapter:01-x#what-worked"}, "t": {"ref": "atom:a-b"}}
        doc = {
            "slides": [
                {"id": "s-01", "cites": ["index:h", "index:t", "context:thesis"]}
            ]
        }
        text = spec2.yield_md(
            doc, {}, ctx, rows, {"id": "m", "cites": ["context:ladder"]}
        )
        self.assertIn("4 of 4", text.splitlines()[0])
        for i in ids[:3]:
            self.assertIn(f"| `{i}` | s-01 |", text)
        self.assertIn("| `context:ladder` | m |", text)

    def test_yield_credits_once(self):
        ctx = {"sections": [{"id": "chapter:01-x"}]}
        doc = {"slides": [{"id": "s-01", "cites": ["chapter:01-x#h", "chapter:01-x"]}]}
        self.assertIn("| `chapter:01-x` | s-01 |", spec2.yield_md(doc, {}, ctx, {}))

    def test_split_unsplittable(self):
        entry = {**text_visual(["x" * 30, "short"]), "cites": ["context:thesis"]}
        self.doc["slides"][0]["kind"] = "text_visual"
        files = {"bed-1-01": entry}
        ctx = {"sections": SECTIONS}
        _, problems = spec2.assemble(self.doc, files, ctx, PACK, {}, {}, budget(20))
        self.assertIn("bed-1-01 · line spills at GRID_MIN_PT alone", problems)


class EraSpansPin(unittest.TestCase):
    """A timeline's `spans` dates are positions, not face text: audited against the TIMELINE_STORE."""

    store_name = spec2.content_root.policy("TIMELINE_STORE")

    def entry(self, spans):
        return {
            "id": "t",
            "kind": "visual",
            "cites": [],
            "visual": {"form": "timeline", "params": {"spans": spans}},
        }

    def test_store_spans_pass_and_a_shifted_date_reds(self):
        store = [
            list(t) for t in spec2.packs.era_spans(spec2.packs.load_store(self.store_name))
        ]
        self.assertEqual(spec2.audit_slide(self.entry(store), lambda c: "", {}), [])
        moved = [list(r) for r in store]
        moved[0][1] = "2025-01-01"
        self.assertEqual(
            spec2.audit_slide(self.entry(moved), lambda c: "", {}),
            [f"timeline spans ≠ packs.era_spans({self.store_name})"],
        )

    def test_a_drawn_lane_name_is_word_scanned(self):
        store = [
            list(t) for t in spec2.packs.era_spans(spec2.packs.load_store(self.store_name))
        ]
        word = next(w for w in audit.banned() if not any(c.isdigit() for c in w))
        store[1][0] = f"a {word}"
        self.assertTrue(
            any(
                word in p
                for p in spec2.audit_slide(self.entry(store), lambda c: "", {})
            )
        )


if __name__ == "__main__":
    unittest.main()
