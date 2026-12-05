"""outline.py over the sample-root outline, context and brief: refusals, `freeze` (slot order, stamp,
byte-identical, red writes nothing), the CLI; `src:`/`commit:` against a tmp map, root and `git init`."""

import contextlib
import copy
import functools
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import content_root  # noqa: E402
import kinds  # noqa: E402
import outline  # noqa: E402

DECK = content_root.ROOT / "content/deck"
OUTLINE = DECK / "outline.json"
CONTEXT = DECK / outline.CONTEXT_SIBLING
BRIEF = DECK / "narrative/brief-v1.json"
SCRIPT = ROOT / "scripts/deck2/outline.py"


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def valid() -> dict:
    return load(OUTLINE)


CTX, BR = load(CONTEXT), load(BRIEF)


def slide(o: dict, sid: str) -> dict:
    return next(s for s in o["slides"] if s["id"] == sid)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT
    )


class Grammar(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(
            outline.KINDS, ("statement", "text_visual", "quote", "visual", "compare")
        )
        self.assertTrue(all(k in kinds.KINDS for k in outline.KINDS))
        self.assertEqual(
            outline.TOP_KEYS, ("brief_version", "slides", "dividers", "summary")
        )

    def test_id_grammar(self):
        m = outline.ID_RE.match("plot-2-03")
        self.assertEqual((m.group("slot"), m.group("n")), ("plot-2", "03"))
        self.assertEqual(outline.ID_RE.match("open-01").group("slot"), "open")
        m = outline.ID_RE.match("open-00a")
        self.assertEqual(
            (m.group("slot"), m.group("n"), m.group("sub")), ("open", "00", "a")
        )
        for bad in ("open-1", "open-001", "Open-01", "open01", "plot-2-3", "open-01ab"):
            self.assertIsNone(outline.ID_RE.match(bad), bad)

    def test_section_re_is_superset(self):
        for ok in (
            "brief:key_lines[12]",
            "brief:speaker.why_back",
            "atom:asking--x",
            "index:fail-01-first-season",
            "chapter:01-first-season#What went wrong",
            "src:q5-notes",
            "commit:notebook@abc1234",
        ):
            self.assertTrue(outline.OUTLINE_SECTION_RE.match(ok), ok)
        self.assertIsNone(outline.OUTLINE_SECTION_RE.match("slide:x"))
        self.assertIsNone(outline.OUTLINE_SECTION_RE.match("brief:key_lines[a]"))

    def test_fixture_shape(self):
        o = valid()
        self.assertEqual(len(o["slides"]), 14)
        by_slot: dict[str, int] = {}
        for s in o["slides"]:
            by_slot[s["slot"]] = by_slot.get(s["slot"], 0) + 1
        self.assertEqual(list(by_slot), outline.slot_ids())
        bed2 = [s["section"] for s in o["slides"] if s["slot"] == "bed-2"]
        for sec in outline.slot_sections()["bed-2"]:
            self.assertEqual(bed2.count(sec), 1, sec)
        cites = {c for s in o["slides"] for c in s["cites"]}
        kinds_cited = {c.partition(":")[0] for c in cites}
        self.assertEqual(kinds_cited, {*outline.refs.TRACKED_KINDS, "index", "brief"})
        self.assertTrue(any(c.startswith("chapter:") and "#" in c for c in cites))


class Problems(unittest.TestCase):
    def test_fixture_valid(self):
        self.assertEqual(outline.problems(valid(), CTX, BR), [])

    def red(self, mutate, fragment, context=CTX, brief=BR, **kw):
        o = copy.deepcopy(valid())
        mutate(o)
        problems = outline.problems(o, context, brief, **kw)
        self.assertTrue(any(fragment in x for x in problems), (fragment, problems))
        return problems

    def test_missing_top_key(self):
        for key in outline.TOP_KEYS:
            with self.subTest(key=key):
                self.red(lambda o, k=key: o.pop(k), f"missing required key: {key}")

    def test_brief_version_mismatch(self):
        self.red(lambda o: o.update(brief_version=99), "brief_version 99 ≠ context 1")

    def test_brief_vs_context_version(self):
        br = copy.deepcopy(BR)
        br["version"] = 2
        problems = self.red(
            lambda o: None, f"brief v2 ≠ context v1 - {outline.PACK2_HINT}", brief=br
        )
        self.assertEqual(len(problems), 1, problems)

    def test_id_not_a_string(self):
        problems = self.red(
            lambda o: slide(o, "open-01").update(id=5), "slides[0] · id not a string: 5"
        )
        self.assertFalse(any("duplicate" in x for x in problems), problems)

    def test_ids_not_contiguous_from_01(self):
        self.red(
            lambda o: slide(o, "open-06").update(id="open-07"), "open · ids not 01..06"
        )
        self.red(lambda o: slide(o, "qa-01").update(id="qa-02"), "qa · ids not 01..01")

    def test_insert_id_skips_the_count(self):
        def insert(sid):
            def mutate(o):
                o["slides"].insert(0, {**copy.deepcopy(slide(o, "open-01")), "id": sid})

            return mutate

        o = copy.deepcopy(valid())
        insert("open-00a")(o)
        self.assertEqual(outline.problems(o, CTX, BR), [])
        self.red(insert("open-07a"), "open-07a · insert past open-06")

    def test_lettered_family_holds_one_number(self):
        def family(*subs):
            def mutate(o):
                old = slide(o, "bed-1-02")
                at = o["slides"].index(old)
                o["slides"][at : at + 1] = [
                    {**copy.deepcopy(old), "id": f"bed-1-02{x}"} for x in subs
                ]

            return mutate

        o = copy.deepcopy(valid())
        family(*"abcdefghij")(o)  # ten slides, one position
        self.assertEqual(outline.problems(o, CTX, BR), [])
        self.red(family("a"), "bed-1 · ids not 01..")  # a lone letter holds nothing

    def test_slot_lists_ids_in_order(self):
        def place(sid, after):
            def mutate(o):
                at = o["slides"].index(slide(o, after)) + 1 if after else 0
                o["slides"].insert(
                    at, {**copy.deepcopy(slide(o, "open-01")), "id": sid}
                )

            return mutate

        self.red(
            place("open-00a", "open-06"), "open-00a · out of id order after open-06"
        )
        self.red(place("open-03a", None), "open-01 · out of id order after open-03a")
        o = copy.deepcopy(valid())
        place("open-03a", "open-03")(o)
        self.assertEqual(outline.problems(o, CTX, BR), [])

    def test_speaker_cite(self):
        br = copy.deepcopy(BR)
        br["speaker"] = {"role": "R", "field": None}
        cite = lambda c: lambda o: slide(o, "open-01")["cites"].append(c)  # noqa: E731
        o = copy.deepcopy(valid())
        cite("brief:speaker.role")(o)
        self.assertEqual(outline.problems(o, CTX, br), [])
        self.red(cite("brief:speaker.role"), "brief has no speaker.role")
        self.red(cite("brief:speaker.field"), "brief has no speaker.field", brief=br)
        self.red(cite("brief:speaker.nope"), "speaker.nope not in", brief=br)

    def test_key_line_served_by_no_slide(self):
        def mutate(o):
            for s in o["slides"]:
                if s["key_line"] == 2:
                    s["key_line"] = 1

        problems = self.red(mutate, "brief:key_lines[2] · served by no slide")
        self.assertFalse(any("key_lines[1]" in x for x in problems), problems)

    def test_unknown_slot(self):
        self.red(lambda o: slide(o, "open-01").update(slot="nope"), "unknown slot")

    def test_id_grammar_refused(self):
        self.red(lambda o: slide(o, "open-01").update(id="open-1"), "open-1 · id not")

    def test_id_prefix_vs_slot(self):
        self.red(
            lambda o: slide(o, "bed-1-03").update(slot="bed-2"),
            "bed-1-03 · id prefix 'bed-1' ≠ slot 'bed-2'",
        )

    def test_duplicate_id(self):
        self.red(lambda o: slide(o, "bed-1-04").update(id="bed-1-03"), "duplicate id")

    def test_section_on_sectionless_slot(self):
        self.red(
            lambda o: slide(o, "open-01").update(section="x"),
            "open-01 · section 'x' on a slot with no sections",
        )

    def test_section_not_in_slot(self):
        self.red(
            lambda o: slide(o, "bed-2-01").update(section="nope"),
            "bed-2-01 · section 'nope' not in",
        )

    def test_no_slide_count_gate(self):
        o = copy.deepcopy(valid())
        for j in range(7, 30):
            o["slides"].append({**copy.deepcopy(slide(o, "open-01")), "id": f"open-{j:02d}"})
        o["slides"].remove(slide(o, "bed-1-04"))
        self.assertEqual(outline.problems(o, CTX, BR), [])

    def test_unknown_kind(self):
        self.red(
            lambda o: slide(o, "open-01").update(kind="atom"), "unknown kind: 'atom'"
        )

    def test_empty_title_or_claim(self):
        self.red(
            lambda o: slide(o, "open-02").update(title=" "), "open-02 · empty title"
        )
        self.red(
            lambda o: slide(o, "open-02").update(claim=""), "open-02 · empty claim"
        )

    def test_empty_cites(self):
        self.red(
            lambda o: slide(o, "bed-1-01").update(cites=[]), "bed-1-01 · empty cites"
        )

    def test_cites_grammar(self):
        self.red(
            lambda o: slide(o, "bed-1-01").update(cites=["slide:x"]),
            "cites 'slide:x' fails the section-id grammar",
        )

    def test_cites_resolve(self):
        for cite, fragment in (
            ("atom:not-in-the-pack", "no content/atoms/not-in-the-pack.md"),
            ("chapter:01-first-season#Nope", "no ## heading 'Nope'"),
            ("index:nope", "cites 'index:nope': not in index"),
            ("brief:key_lines[3]", "past the brief's 3 key_lines"),
            ("src:q5-notes", "map absent"),
        ):
            with self.subTest(cite=cite):
                o = valid()
                slide(o, "bed-1-01")["cites"].append(cite)
                bad = outline.problems(o, CTX, BR, src_map=Path("/nonexistent/map"))
                self.assertEqual(len(bad), 1, bad)
                self.assertTrue(bad[0].startswith(f"bed-1-01 · cites {cite!r}"), bad)
                self.assertIn(fragment, bad[0])

    def test_tracked_only_passes_src_and_commit_but_not_chapter(self):
        index = outline.refs.load_index() + [
            {"id": "x-src", "label": "l", "kind": "claim", "ref": "src:gone"}
        ]
        o = valid()
        slide(o, "bed-1-01")["cites"] += [
            "src:gone",
            "commit:nope@abc1234",
            "index:x-src",
        ]
        kw = dict(
            index=index, src_map=Path("/nonexistent/map"), projects=Path("/nonexistent")
        )
        self.assertEqual(len(outline.problems(o, CTX, BR, **kw)), 3)
        self.assertEqual(outline.problems(o, CTX, BR, tracked_only=True, **kw), [])
        slide(o, "bed-1-01")["cites"] += ["chapter:01-first-season#Nope", "index:nope"]
        bad = outline.problems(o, CTX, BR, tracked_only=True, **kw)
        self.assertEqual(len(bad), 2, bad)
        self.assertIn("not in index", bad[1])

    def test_index_cite_needs_its_ref_to_resolve(self):
        index = outline.refs.load_index() + [
            {"id": "x-gone", "label": "l", "kind": "claim", "ref": "atom:nope"}
        ]
        o = valid()
        slide(o, "bed-1-01")["cites"].append("index:x-gone")
        self.assertEqual(
            outline.problems(o, CTX, BR, index=index),
            ["bed-1-01 · cites 'index:x-gone': atom:nope: no content/atoms/nope.md"],
        )

    def test_key_line_index(self):
        self.red(
            lambda o: slide(o, "qa-01").update(key_line=3), "key_line 3 not in range(3)"
        )
        self.red(lambda o: slide(o, "qa-01").update(key_line=-1), "key_line -1 not in")
        self.red(
            lambda o: slide(o, "qa-01").update(key_line="0"), "key_line '0' not in"
        )
        o = valid()
        slide(o, "qa-01")["key_line"] = 2
        self.assertEqual(outline.problems(o, CTX, BR), [])

    def test_missing_slide_key(self):
        self.red(lambda o: slide(o, "qa-01").pop("claim"), "qa-01 · missing key: claim")

    def test_dividers_keys(self):
        self.red(lambda o: o.update(dividers={"open": "x"}), "dividers: keys must be")
        o = valid()
        o["dividers"] = {slot: "line" for slot in outline.slot_ids()}
        self.assertEqual(outline.problems(o, CTX, BR), [])

    def test_dividers_values_non_empty_strings(self):
        for bad in (" ", 1, None):
            with self.subTest(value=bad):
                div = {slot: "line" for slot in outline.slot_ids()}
                div["open"] = bad
                self.red(
                    lambda o, d=div: o.update(dividers=d),
                    "dividers: values must be non-empty strings",
                )

    def test_summary_rows(self):
        self.red(lambda o: o.update(summary=[["only-title"]]), "summary: rows must be")
        self.red(lambda o: o.update(summary=[["t", 1]]), "summary: rows must be")
        self.red(
            lambda o: o.update(summary=[]), "summary: needs ≥ 1 [title, claim] row"
        )
        p4 = next(s for s in outline._slots(outline.DECK_JSON) if s["id"] == "bed-1")
        self.red(
            lambda o: o.update(summary=[[p4["title"], "c"]]),
            "lacks its '<topic> · <title>' form",
        )
        self.red(
            lambda o: o.update(summary=[[f"{p4['topic']} · Retitled", "c"]]),
            "names no deck.json slot title",
        )
        o = valid()
        o["summary"] = [["t", "c"], [f"{p4['topic']} · {p4['title']}", "c"]]
        self.assertEqual(outline.problems(o, CTX, BR), [])

    def test_brief_evidence_in_index(self):
        br = copy.deepcopy(BR)
        br["key_lines"][0]["evidence"] = [
            "nope",
            {"card": "x", "section_id": "context:thesis"},
        ]
        problems = self.red(
            lambda o: None,
            "brief:key_lines[0] · evidence 'nope' not in the index",
            brief=br,
        )
        self.assertEqual(len(problems), 2, problems)
        index = [r for r in outline.refs.load_index() if r["id"] != "sow-date-claim"]
        self.assertEqual(
            outline.problems(valid(), CTX, BR, index=index),
            ["brief:key_lines[0] · evidence 'sow-date-claim' not in the index"],
        )


class SrcAndCommit(unittest.TestCase):
    """Hermetic: a tmp root (content/ symlinked, one sources/notebook page), a tmp map, a tmp clone."""

    PAGE = "sources/notebook/page.md"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "content").symlink_to(content_root.ROOT / "content")
        (self.root / "sources/notebook").mkdir(parents=True)
        (self.root / self.PAGE).write_text("x", encoding="utf-8")
        self.map = self.root / "src-map.json"

    def cited(self, *cites, src_map=None) -> dict:
        o = valid()
        slide(o, "open-01")["cites"] += list(cites)
        if src_map is not None:
            o["src_map"] = src_map
        return o

    def problems(self, o, **kw):
        return outline.problems(o, CTX, BR, src_map=self.map, root=self.root, **kw)

    def test_map_absent_is_named(self):
        for ret in (None, {"page": self.PAGE}):
            bad = self.problems(self.cited("src:page", src_map=ret))
            self.assertEqual(len(bad), 1, bad)
            self.assertIn(f"src:page: map absent ({self.map})", bad[0])

    def test_src_resolves_against_map_or_return(self):
        self.map.write_text(json.dumps({"held": {"path": self.PAGE}}), encoding="utf-8")
        self.assertEqual(self.problems(self.cited("src:held")), [])
        self.assertEqual(
            self.problems(self.cited("src:page", src_map={"page": self.PAGE})), []
        )
        self.assertIn("slug not in the map", self.problems(self.cited("src:page"))[0])

    def test_src_map_refusals(self):
        self.map.write_text(json.dumps({"page": {"path": "sources/x.md"}}), "utf-8")
        for ret, fragment in (
            ({"page": self.PAGE}, "src_map: 'page' already mapped to 'sources/x.md'"),
            ({"other": self.PAGE}, "src_map: 'other' cited by no slide"),
            ({"Bad Slug": self.PAGE}, "src_map: must be {slug: path} strings"),
        ):
            with self.subTest(ret=ret):
                bad = self.problems(self.cited("src:page", src_map=ret))
                self.assertTrue(any(fragment in x for x in bad), bad)

    def test_freeze_merges_src_map_and_drops_it(self):
        self.map.write_text(json.dumps({"held": {"path": self.PAGE}}), encoding="utf-8")
        src, out = self.root / "return.json", self.root / "outline.json"
        src.write_text(
            json.dumps(self.cited("src:page", src_map={"page": self.PAGE})), "utf-8"
        )
        args = ["--context", str(CONTEXT), "--brief", str(BRIEF), "--src-map"]
        resolve = functools.partial(outline.refs.resolve, root=self.root)
        with (
            mock.patch.object(outline.refs, "resolve", resolve),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = outline.main(
                ["freeze", str(src), *args, str(self.map), "--out", str(out)]
            )
        self.assertEqual(code, 0)
        self.assertNotIn("src_map", load(out))
        self.assertEqual(
            load(self.map), {"held": {"path": self.PAGE}, "page": {"path": self.PAGE}}
        )

    def test_commit(self):
        repo = self.root / "demo"
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        sha = subprocess.run(
            [*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        ok = self.cited(f"commit:demo@{sha[:7]}")
        self.assertEqual(self.problems(ok, projects=self.root), [])
        bad = self.problems(self.cited(f"commit:other@{sha[:7]}"), projects=self.root)
        self.assertEqual(len(bad), 1, bad)
        self.assertIn(f"clone absent ({self.root / 'other'})", bad[0])


class Freeze(unittest.TestCase):
    def test_freeze_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "outline.json"
            r1 = run(
                "freeze",
                str(OUTLINE),
                "--context",
                str(CONTEXT),
                "--brief",
                str(BRIEF),
                "--out",
                str(out),
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertIn(f"frozen 14 slides across 5 slots -> {out}", r1.stdout)
            frozen = load(out)
            self.assertEqual(outline.problems(frozen, CTX, BR), [])
            self.assertNotIn("_comment", frozen)
            sibling = out.with_name(outline.CONTEXT_SIBLING)
            self.assertIn(f"context copied -> {sibling}", r1.stdout)
            self.assertEqual(load(sibling), CTX)
            first = out.read_bytes()
            r2 = run(
                "freeze",
                str(out),
                "--context",
                str(CONTEXT),
                "--brief",
                str(BRIEF),
                "--out",
                str(out),
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertEqual(out.read_bytes(), first)
            v = run(
                "validate", str(out), "--context", str(CONTEXT), "--brief", str(BRIEF)
            )
            self.assertEqual(
                (v.returncode, v.stdout.strip()), (0, f"ok {out}: 14 slides")
            )

    def test_freeze_sorts_by_slot_order_then_id(self):
        o = valid()
        o["slides"].reverse()
        bad, frozen = outline.freeze(o, CTX, BR)
        self.assertEqual(bad, [])
        order = list(outline.slot_ids())
        keys = [(order.index(s["slot"]), s["id"]) for s in frozen["slides"]]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(frozen["slides"][0]["id"], "open-01")
        self.assertEqual(frozen["slides"][-1]["id"], "reserve-01")
        self.assertEqual(o["slides"][0]["id"], "reserve-01")  # input untouched

    def test_freeze_stamps_missing_brief_version(self):
        o = valid()
        o.pop("brief_version")
        bad, frozen = outline.freeze(o, CTX, BR)
        self.assertEqual((bad, frozen["brief_version"]), ([], CTX["brief_version"]))
        o["brief_version"] = 99
        bad, frozen = outline.freeze(o, CTX, BR)
        self.assertTrue(any("brief_version 99" in x for x in bad), bad)
        self.assertEqual(frozen, {})

    def test_freeze_refuses_red(self):
        o = valid()
        slide(o, "open-01")["cites"] = []
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "return.json", Path(tmp) / "outline.json"
            src.write_text(json.dumps(o), encoding="utf-8")
            r = run(
                "freeze",
                str(src),
                "--context",
                str(CONTEXT),
                "--brief",
                str(BRIEF),
                "--out",
                str(out),
            )
            self.assertEqual(r.returncode, 1)
            self.assertIn("open-01 · empty cites", r.stdout)
            self.assertFalse(out.exists())


class Cli(unittest.TestCase):
    def test_validate_red_lists_problems(self):
        o = valid()
        slide(o, "open-01")["kind"] = "atom"
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "o.json"
            src.write_text(json.dumps(o), encoding="utf-8")
            r = run(
                "validate", str(src), "--context", str(CONTEXT), "--brief", str(BRIEF)
            )
            self.assertEqual(r.returncode, 1)
            self.assertIn("open-01 · unknown kind: 'atom'", r.stdout)

    def test_missing_context_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.json"
            r = run(
                "validate",
                str(OUTLINE),
                "--context",
                str(missing),
                "--brief",
                str(BRIEF),
            )
            self.assertEqual(r.returncode, 1)
            self.assertIn(f"error: no file at {missing}", r.stderr)

    def test_usage(self):
        self.assertEqual(run().returncode, 2)
        self.assertEqual(run("validate").returncode, 2)
        self.assertEqual(run("validate", str(OUTLINE), "--brief").returncode, 2)

    def test_load_slides_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x-01.json").write_text("{")
            (Path(tmp) / "x-02.json").write_text(json.dumps({"id": "x-02"}))
            files, bad = outline.load_slides(Path(tmp))
        self.assertEqual(list(files), ["x-02"])
        self.assertEqual(len(bad), 1)
        self.assertIn("x-01 · unreadable JSON", bad[0])


if __name__ == "__main__":
    unittest.main()
