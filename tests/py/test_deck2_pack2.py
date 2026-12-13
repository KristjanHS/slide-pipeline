"""pack2.py builds deck2.md + deck2.context.json from an inline parsed corpus and the sample-root
brief and index; the old fused pack carries none of the v2 text (test_old_pack_untouched)."""

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import canvas  # noqa: E402
import content_root  # noqa: E402
import forms  # noqa: E402
import kinds  # noqa: E402
import narrative  # noqa: E402
import outline  # noqa: E402
import pack2  # noqa: E402
import packs  # noqa: E402
import spec2  # noqa: E402

BRIEF = content_root.ROOT / "content/deck/narrative/brief-v1.json"


def atom(stem):
    return {
        "stem": stem,
        "evidence": f"{stem} measured [2026-01-02]",
        "prose": f"{stem} prose: the gate runs.",
        "images": [],
        "frontmatter": {
            "title": stem,
            "level": "l",
            "evidence": "log",
            "minutes": 5,
            "notes": ["spoken"],
            "rung": "asking",
            "question": "why?",
        },
    }


def parsed():
    return [
        {
            "id": "plot-1",
            "title": "S",
            "sections": [],
            "atoms": [atom("asking--a1"), atom("asking--a2")],
        },
        {
            "id": "reserve",
            "title": "R",
            "sections": [],
            "atoms": [atom("asking--r1")],
        },
    ]


def run(tmp, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = pack2.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Pack2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        (tmp / "parsed.json").write_text(json.dumps(parsed()))
        cls.rc, cls.stdout, cls.stderr = run(
            tmp, [str(tmp / "parsed.json"), str(tmp / "out"), "--brief", str(BRIEF)]
        )
        cls.md = (tmp / "out/deck2.md").read_text(encoding="utf-8")
        cls.ctx = json.loads((tmp / "out/deck2.context.json").read_text())
        cls.lines = cls.md.splitlines()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_run_is_green(self):
        self.assertEqual(self.rc, 0, self.stderr)
        self.assertIn("tokens of PACK2_CAP_TOKENS", self.stdout)

    def test_header_is_not_fused(self):
        fused_first = packs.FUSED_HEADER.splitlines()[0]
        own_first = pack2.PACK2_HEADER.splitlines()[0]
        self.assertNotIn(fused_first, self.md)
        self.assertEqual(self.lines[0], own_first)
        for banned in ("deck_set", "thread", "bodies owed", "set budget"):
            self.assertNotIn(banned, pack2.PACK2_HEADER)

    def test_no_brief_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            with mock.patch.object(narrative, "NARRATIVE_DIR", tmp / "empty"):
                rc, out, err = run(tmp, [str(tmp / "parsed.json"), str(tmp / "out")])
            self.assertEqual(rc, 1)
            self.assertIn(pack2.NO_BRIEF, err)
            self.assertFalse((tmp / "out").exists())

    def test_pre_index_brief_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            b = json.loads(BRIEF.read_text(encoding="utf-8"))
            b["key_lines"][0]["evidence"] = [{"card": "c", "section_id": "atom:x"}]
            (tmp / "brief.json").write_text(json.dumps(b))
            argv = [
                str(tmp / "parsed.json"),
                str(tmp / "out"),
                "--brief",
                str(tmp / "brief.json"),
            ]
            rc, out, err = run(tmp, argv)
            self.assertEqual(rc, 1)
            self.assertIn(narrative.PRE_INDEX, err)
            self.assertFalse((tmp / "out").exists())

    def test_brief_key_lines_have_ids(self):
        ids = [s["id"] for s in self.ctx["sections"]]
        for i in range(3):
            self.assertIn(f"brief:key_lines[{i}]", ids)
            self.assertIn(f"### Key line [{i}] — ", self.md)
        self.assertNotIn("answers_log", self.md)
        self.assertIn("## Brief — the ruled narrative (brief-v1)", self.lines)

    def test_contract_excluded(self):
        a, b = self.ctx["contract_lines"]
        self.assertEqual(self.lines[a - 1], pack2.CONTRACT_HEADING)
        self.assertEqual(b, len(self.lines))
        for s in self.ctx["sections"]:
            self.assertLess(s["lines"][1], a, s["id"])
        contract = self.lines[a - 1 :]
        for line in contract:
            self.assertIsNone(pack2.heading_id(line), line)

    def test_spans_start_with_heading(self):
        for s in self.ctx["sections"]:
            lo, hi = s["lines"]
            self.assertLessEqual(lo, hi, s["id"])
            self.assertEqual(self.lines[lo - 1], s["heading"], s["id"])
            self.assertEqual(pack2.heading_id(self.lines[lo - 1]), s["id"])
            for line in self.lines[lo:hi]:
                self.assertIsNone(pack2.heading_id(line), (s["id"], line))

    def test_ids_match_grammar(self):
        ids = [s["id"] for s in self.ctx["sections"]]
        self.assertEqual(len(ids), len(set(ids)))
        for sid in ids:
            self.assertRegex(sid, outline.OUTLINE_SECTION_RE)
        self.assertNotRegex("slide:x", outline.OUTLINE_SECTION_RE)
        for want in (
            "atom:asking--a1",
            "atom:asking--r1",
            "context:thesis",
            "context:ladder",
        ):
            self.assertIn(want, ids)

    def test_context_headings_matched_whole(self):
        for heading, sid in pack2.CONTEXT_IDS.items():
            self.assertEqual(pack2.heading_id(heading), sid)
            self.assertIsNone(pack2.heading_id(heading + " (moved)"), heading)
        self.assertIsNone(pack2.heading_id("### The thesis"))
        self.assertIsNone(pack2.heading_id("### The narrative — every slot's claim"))

    def test_form_params_ends_the_last_atom_span(self):
        fp = self.lines.index(pack2.FORM_PARAMS_HEADING) + 1
        last = max(self.ctx["sections"], key=lambda s: s["lines"][0])
        self.assertTrue(last["id"].startswith("atom:"), last["id"])
        self.assertEqual(last["lines"][1], fp - 1)
        self.assertIsNone(pack2.heading_id(pack2.FORM_PARAMS_HEADING))

    def test_duplicate_section_id_raises(self):
        dup = ["## `asking--a1`", "x", "## `asking--a2`", "y", "## `asking--a1`"]
        with self.assertRaisesRegex(
            ValueError, "duplicate section id 'atom:asking--a1'"
        ):
            pack2.section_ids(dup)
        self.assertEqual(len(pack2.section_ids(dup[:4])), 2)

    def test_widened_atoms_keep_pool_order_first(self):
        ids = {
            "atom:watering--check-the-soil-first",
            "atom:sowing--a-dated-note-settles-timing",
            "atom:asking--a1",
            "chapter:01-first-season",
            "context:ladder",
        }
        atoms, ctx = pack2.widen(parsed(), packs.skeleton_context(parsed()), ids)
        self.assertEqual(
            [a["stem"] for a in atoms],
            [
                "asking--a1",
                "asking--a2",
                "asking--r1",
                "sowing--a-dated-note-settles-timing",
                "watering--check-the-soil-first",
            ],
        )
        self.assertEqual(list(ctx["lessons"]), ["01-first-season"])

    def test_index_refs_widen_sections_and_chapter_stems(self):
        rows = [
            {"id": "a", "kind": "claim", "label": "x", "ref": "atom:asking--a1"},
            {
                "id": "b",
                "kind": "answer",
                "label": "x",
                "ref": "chapter:03-dp#What didn't work",
            },
            {"id": "c", "kind": "claim", "label": "x", "ref": "commit:repo@abc1234"},
            {"id": "d", "kind": "claim", "label": "x", "ref": "src:some-slug"},
        ]
        self.assertEqual(pack2.index_refs(rows), {"atom:asking--a1", "chapter:03-dp"})

    def test_atoms_render_as_teasers(self):
        a1 = self.lines.index("## `asking--a1`")
        block = self.lines[a1 : self.lines.index("---", a1)]
        self.assertIn("- title: **asking--a1**", block)
        self.assertIn("- question: why?", block)
        self.assertIn("- note: spoken", block)
        self.assertTrue(block[3].endswith("· rung: `asking` · visual: none"), block[3])
        self.assertNotIn("asking--a1 prose: the gate runs.", self.md)
        self.assertIn("> asking--a1 measured [2026-01-02]", block)

    def test_every_sample_atom_evidence_line_is_in_the_pack(self):
        stems = sorted(p.stem for p in pack2.ATOMS_DIR.glob("*.md"))
        self.assertTrue(stems)
        corpus = [{**parsed()[0], "atoms": [pack2.load_atom(s) for s in stems]}]
        md, _ = pack2.build(corpus, json.loads(BRIEF.read_text()), BRIEF.name)
        for stem in stems:
            text = (pack2.ATOMS_DIR / f"{stem}.md").read_text(encoding="utf-8")
            line = spec2.evidence(text)
            self.assertTrue(line, stem)
            self.assertIn(f"> {line}", md.splitlines(), stem)

    def test_index_lists_every_row_outside_any_span(self):
        rows = pack2.refs.load_index()
        at = self.lines.index(pack2.INDEX_HEADING) + 1
        for r in rows:
            want = f"- `{r['id']}` ({r['kind']}) {r['label']} → `{r['ref']}`"
            self.assertEqual(self.lines.count(want), 1, want)
        for s in self.ctx["sections"]:
            self.assertFalse(s["lines"][0] <= at <= s["lines"][1], s["id"])

    def test_pack_carries_no_minutes_or_slide_counts(self):
        self.assertIn("| `bed-2` | `soil-check`, ", self.md)
        hits = re.findall(
            r"(?m)\d+ min\b|\[\d+, \d+\]|^- minutes:|^\| `\S+`[^|]*\| \d", self.md
        )
        self.assertEqual(hits, [])
        minutes = re.compile(r'"minutes"|\bminutes:')
        latest = narrative.NARRATIVE_DIR / narrative.latest(narrative.NARRATIVE_DIR)
        md, _ = pack2.build(parsed(), json.loads(latest.read_text()), latest.name)
        self.assertEqual(minutes.findall(md), [], latest.name)
        stray = {"key_lines": [{"message": "m", "minutes": 5, "evidence": []}]}
        self.assertEqual(
            minutes.findall("\n".join(pack2.render_brief(stray, "x", []))), []
        )

    def test_key_line_index(self):
        brief = json.loads(BRIEF.read_text())
        line = next(x for x in self.lines if x.startswith("### Key line [0]"))
        self.assertIn(brief["key_lines"][0]["message"], line)
        row = {r["id"]: r for r in pack2.refs.load_index()}["sow-date-claim"]
        want = f"`sow-date-claim` ({row['kind']}) {row['label']} → `{row['ref']}`"
        self.assertIn(f"- evidence: {want}", self.lines)

    def test_contract_requires_frame(self):
        top = next(x for x in self.lines if x.startswith("Top level:"))
        self.assertIn("dividers{slot: line}, summary[[title, claim]", top)
        # a regenerated outline learns each slot row's title form, read off deck.json
        p5 = next(
            s
            for s in json.loads(packs.DECK.read_text(encoding="utf-8"))["slots"]
            if s["id"] == "bed-2"
        )
        self.assertIn(f"`{p5['topic']} · {p5['title']}`", top)
        self.assertNotIn("optional", pack2.PACK2_HEADER)

    def test_contract_quotes_kinds_constants(self):
        def cap_lines(md):
            body = next(x for x in md.splitlines() if x.startswith("- `text_visual`"))
            rows = next(x for x in md.splitlines() if x.startswith("- `compare`"))
            return body, rows

        body, rows = cap_lines(self.md)
        self.assertIn(f"≤ {kinds.BODY_MAX} lines", body)
        self.assertIn(f"≤ {kinds.ROWS_MAX} rows", rows)
        with (
            mock.patch.object(kinds, "BODY_MAX", kinds.BODY_MAX - 1),
            mock.patch.object(kinds, "ROWS_MAX", kinds.ROWS_MAX + 1),
        ):
            md, _ = pack2.build(parsed(), json.loads(BRIEF.read_text()), BRIEF.name)
        body, rows = cap_lines(md)
        self.assertIn(f"≤ {kinds.BODY_MAX - 1} lines", body)
        self.assertIn(f"≤ {kinds.ROWS_MAX + 1} rows", rows)
        for k in outline.KINDS:
            self.assertIn(f"`{k}`", self.md)
        self.assertEqual(len(outline.KINDS), 5)

    def contract_entries(self):
        """One entry per kind in the shape the contract documents, on one sample atom."""
        atom_id = "atom:watering--check-the-soil-first"
        params = {
            "nodes": [
                {"id": "a", "label": "Soil", "col": 0, "row": 0, "kind": "box"},
                {"id": "b", "label": "Can", "col": 1, "row": 0, "kind": "box"},
            ],
            "edges": [{"from": "a", "to": "b"}],
        }
        visual = {"form": "canvas", "params": params}
        body = ["The soil decides when to water."]
        text = "Soil still damp at the knuckle, skipped the watering."
        fields = {
            "statement": {"label": "Soil first", "text": body[0]},
            "text_visual": {"body": body, "visual": visual},
            "quote": {"quote": {"text": text, "source": "the notebook"}},
            "visual": {"visual": visual, "caption": "The soil comes before the can."},
            "compare": {
                "left": {"head": "Calendar", "rows": ["A fixed day"]},
                "right": {"head": "Soil", "rows": ["A finger in the bed"]},
            },
        }
        return {
            k: {"id": "x", "kind": k, "cites": [atom_id], "notes": ["Say it."], **f}
            for k, f in fields.items()
        }

    def audit(self, entry):
        rows = {r["id"]: r for r in pack2.refs.load_index()}
        doc = {"slides": [{"id": "x", "kind": entry["kind"], "cites": entry["cites"]}]}
        bad = spec2.refusals(doc, {"x": entry}, rows, 1)
        return bad + spec2.audit_slide(
            entry, lambda c: spec2.source(c, {}, [], {}, rows), rows
        )

    def test_documented_entry_per_kind_passes_the_audit(self):
        def mark(name, value):
            return name + ("[]" if isinstance(value, list) else "")

        def documented(name, value):
            """A field as the contract spells it: `name`, `name[]` or `name {key, key[]}`."""
            if not isinstance(value, dict):
                return f"`{mark(name, value)}`"
            return f"`{name} {{{', '.join(mark(k, v) for k, v in value.items())}}}`"

        entries = self.contract_entries()
        self.assertEqual(set(entries), set(outline.KINDS))
        contract = self.lines[self.ctx["contract_lines"][0] :]
        for kind, entry in entries.items():
            line = next(x for x in contract if x.startswith(f"- `{kind}`:"))
            for field in set(entry) - {"id", "kind", "cites", "notes"}:
                want = documented(field, entry[field])
                self.assertIn(want, line.partition(":")[2], kind)
            self.assertEqual(self.audit(entry), [], kind)
        params = entries["visual"]["visual"]["params"]
        self.assertEqual(canvas.params_problems(params), [])
        line = next(x for x in contract if x.startswith("`visual.form =="))
        node = f"`nodes: [{{{', '.join(params['nodes'][0])}}}]`"
        where = "`visual.params` holds both lists, never `visual` itself: "
        self.assertIn(where + node, line)
        self.assertIn(f"`edges: [{{{', '.join(params['edges'][0])}, ", line)

    def test_contract_states_the_rules_the_audit_enforces(self):
        contract = self.lines[self.ctx["contract_lines"][0] :]
        rule = (
            ": every number, date and month name, digits or words, occurs in a section"
            " the slide cites; never use "
            + ", ".join(f"`{w}`" for w in content_root.policy("BANNED"))
        )
        for start, want in (
            ("Top level:", "`dividers` has exactly one line per slot"),
            ("`kind` is one of", '`{"slides": [{"id", "kind", "cites", "notes", '),
            ("- `title` is final", rule),
            ("- in all text of a slide", rule),
        ):
            line = next((x for x in contract if x.startswith(start)), "")
            self.assertIn(want, line, start)

    def test_printed_form_limits_are_the_enforced_ones(self):
        limit = re.compile(
            r"`(\w+)` \((\d+)(?:-(\d+)(?:, ≤ (\d+) children each)?|\+)\)"
        )

        def refused(form, key, items):
            bad = forms.params_problems(form, {key: items}, check_unread=False)
            return [p for p in bad if re.search(rf"'{key}'.* (needs|draws|carry >)", p)]

        for form, requires in forms.REQUIRES.items():
            line = next(x for x in self.lines if x.startswith(f"- `{form}`: "))
            found = limit.findall(line)
            listed = {k for k, low in requires.items() if low is not None}
            self.assertEqual({k for k, *_ in found}, listed, form)
            for key, low, top, deep in found:
                pair = ["x", "1"]
                self.assertTrue(refused(form, key, [pair] * (int(low) - 1)), line)
                self.assertEqual(refused(form, key, [pair] * int(top or 99)), [], line)
                if top:
                    self.assertTrue(refused(form, key, [pair] * (int(top) + 1)), line)
                if deep:
                    branch = ["x"] * (int(deep) + 1)
                    self.assertEqual(refused(form, key, [branch]), [], line)
                    self.assertTrue(refused(form, key, [[*branch, "x"]]), line)

    def test_top_level_quote_text_is_refused(self):
        entry = self.contract_entries()["quote"]
        flat = {**entry, **entry.pop("quote")}
        del flat["quote"]
        self.assertIn("quote not verbatim", " ".join(self.audit(flat)))

    def test_two_runs_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            run(
                tmp, [str(tmp / "parsed.json"), str(tmp / "out"), "--brief", str(BRIEF)]
            )
            self.assertEqual((tmp / "out/deck2.md").read_bytes(), self.md.encode())
            self.assertEqual(
                json.loads((tmp / "out/deck2.context.json").read_text()), self.ctx
            )

    def test_every_sidecar_packed(self):
        stems = ["seed-packet-log", "watering-can-tally"]
        ctx = packs.skeleton_context(parsed())
        ctx["sidecars"] = [f"content/sidecars/notebook/{s}.md" for s in stems]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            with mock.patch.object(packs, "skeleton_context", return_value=ctx):
                rc, _, err = run(
                    tmp,
                    [str(tmp / "parsed.json"), str(tmp / "out"), "--brief", str(BRIEF)],
                )
            sections = json.loads((tmp / "out/deck2.context.json").read_text())
        self.assertEqual(rc, 0, err)
        ids = [s["id"] for s in sections["sections"] if s["id"].startswith("sidecar:")]
        self.assertEqual(ids, [f"sidecar:{s}" for s in stems])

    def test_over_token_cap_refuses(self):
        est = pack2.est_tokens(len(self.md.encode()))
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            with mock.patch.dict(content_root.policies(), PACK2_CAP_TOKENS=est - 1):
                rc, _, err = run(
                    tmp,
                    [str(tmp / "parsed.json"), str(tmp / "out"), "--brief", str(BRIEF)],
                )
            self.assertEqual(rc, 1)
            self.assertIn("OVER CAP by 1 tokens", err)
            self.assertFalse((tmp / "out").exists())

    def test_cap_counts_tokens_not_bytes(self):
        size = len(self.md.encode())
        est = pack2.est_tokens(size)
        self.assertLess(est, size)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            with mock.patch.dict(content_root.policies(), PACK2_CAP_TOKENS=est):
                rc, _, err = run(
                    tmp,
                    [str(tmp / "parsed.json"), str(tmp / "out"), "--brief", str(BRIEF)],
                )
            self.assertEqual(rc, 0, err)
            self.assertTrue((tmp / "out/deck2.md").is_file())

    def test_est_tokens_rounds_up(self):
        with mock.patch.dict(content_root.policies(), MILLI_B_PER_TOK=3_000):
            self.assertEqual(pack2.est_tokens(1), 1)
            self.assertEqual(pack2.est_tokens(3000), 1000)

    def test_old_pack_untouched(self):
        p = parsed()
        md = packs.render_skeleton(p, packs.skeleton_context(p))
        self.assertNotIn("brief:", md)
        self.assertNotIn("v2 contract", md)
        self.assertTrue(md.startswith(packs.FUSED_HEADER.splitlines()[0]))


if __name__ == "__main__":
    unittest.main()
