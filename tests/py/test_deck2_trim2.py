"""trim2 over pack2's rendered lines on the sample root: every kind reported, every drop reasoned,
every section id kept and non-empty; the rules and manifest refusals on inline pages."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import pack2  # noqa: E402
import trim2  # noqa: E402
from tests.py.test_deck2_pack2 import BRIEF, parsed, run  # noqa: E402


class Trim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        brief = json.loads(BRIEF.read_text(encoding="utf-8"))
        cls.before = pack2.render(parsed(), brief)
        cls.md, cls.ctx = pack2.build(parsed(), brief, BRIEF.name)
        cls.lines = cls.md.splitlines()

    def test_trim_report_every_kind(self):
        got = self.ctx["trim"]["bytes"]
        self.assertEqual(list(got), list(trim2.TRIM_KINDS))
        for k, (b, a) in got.items():
            self.assertGreaterEqual(b, a, k)
        self.assertGreater(got["context:thesis"][1], 0)

    def test_every_drop_has_a_reason(self):
        ids = {s["id"] for s in self.ctx["sections"]}
        for d in self.ctx["trim"]["drops"]:
            self.assertIn(d["reason"], trim2.REASONS, d)
            self.assertIn(d["source"], trim2.SOURCES, d)
            self.assertIn(d["id"], ids, d)
            self.assertIsNotNone(trim2.kind(d["id"]), d)

    def test_trim_keeps_every_section_id(self):
        want = [s["id"] for s in pack2.section_ids(self.before)]
        self.assertEqual([s["id"] for s in self.ctx["sections"]], want)

    def test_trim_never_empties_a_section(self):
        for s in self.ctx["sections"]:
            if trim2.kind(s["id"]):
                lo, hi = s["lines"]
                body = [
                    x for x in self.lines[lo:hi] if x.strip() and not x.startswith("#")
                ]
                self.assertTrue(body, s["id"])


TOPIC, TOPIC2, ATOM = "### Topic `t`", "### Topic `u`", "## `asking--a`"
LONG = "A paragraph long enough to count as a dupe, well past sixty characters."


def page(*sections):
    """Fixture md lines, one `(heading, body)` section each, blank-separated."""
    lines = ["# pack", ""]
    for heading, body in sections:
        lines += [heading, "", *body, ""]
    return lines


def trim(*sections):
    lines = page(*sections)
    return trim2.apply(lines, pack2.section_ids(lines))


class Rules(unittest.TestCase):
    def test_meta_drops_sentence_keeps_rest(self):
        out, drops = trim(
            (
                TOPIC,
                [
                    "Named from the source corpus's own filename",
                    "prefix. The threads under it are one person asking.",
                ],
            )
        )
        self.assertIn("The threads under it are one person asking.", out)
        self.assertNotIn("Named", "\n".join(out))
        self.assertEqual([d["reason"] for d in drops], ["meta"])

    def test_meta_empty_paragraph_goes(self):
        out, _ = trim(
            (
                TOPIC,
                [
                    "Kept first.",
                    "",
                    "The atom below is mined from that thread.",
                    "",
                    "Kept last.",
                ],
            )
        )
        self.assertEqual(out, page((TOPIC, ["Kept first.", "", "Kept last."])))

    def test_dupe_keeps_first_copy(self):
        out, drops = trim((TOPIC, [LONG, "", "Own."]), (TOPIC2, [LONG, "", "Own too."]))
        self.assertEqual(out, page((TOPIC, [LONG, "", "Own."]), (TOPIC2, ["Own too."])))
        self.assertEqual([(d["id"], d["reason"]) for d in drops], [("topic:u", "dupe")])

    def test_dupe_below_min_kept(self):
        short = [LONG[: trim2.DUPE_MIN_CHARS - 1], "", "Own."]
        out, drops = trim((TOPIC, short), (TOPIC2, short))
        self.assertEqual((out, drops), (page((TOPIC, short), (TOPIC2, short)), []))

    def test_rules_skip_headings_and_atoms(self):
        meta = "The atom below is mined from that thread."
        sections = (
            (TOPIC, [LONG, "", f"#### {meta}", "", "Own."]),
            (ATOM, [LONG, "", meta, "", "- note: kept."]),
        )
        self.assertEqual(trim(*sections), (page(*sections), []))

    def test_meta_stops_at_closing_mark(self):
        for end in (".)", '."', ".”", ".*", "._"):
            body = [
                f"Named from the source corpus's own filename prefix (x{end}",
                "Kept.",
            ]
            with self.subTest(end):
                self.assertEqual(trim((TOPIC, body))[0], page((TOPIC, ["Kept."])))

    def test_meta_stops_before_list_line(self):
        body = [
            "Kept first. The sidecar below walks it.",
            "- list line one stays.",
            "The sidecar below walks",
            "- list line two stays.",
        ]
        want = ["Kept first.", "- list line one stays.", "- list line two stays."]
        self.assertEqual(trim((TOPIC, body))[0], page((TOPIC, want)))


def manifest_file(tmp, drops, **extra):
    path = Path(tmp) / "trim.json"
    path.write_text(json.dumps({"version": 1, "drops": drops, **extra}))
    return path


def entry(anchor, section="topic:t", reason="aside"):
    return {"section": section, "anchor": anchor, "reason": reason}


class Manifest(unittest.TestCase):
    BODY = [
        "Kept first. An aside that goes. Kept after.",
        "",
        "Whole line goes.",
        "",
        "Last.",
    ]

    def test_manifest_drop_applies(self):
        lines = page((TOPIC, self.BODY))
        m = [entry("An aside that goes."), entry("Whole line goes.", reason="restates")]
        out, drops = trim2.apply(lines, pack2.section_ids(lines), m)
        self.assertEqual(out, page((TOPIC, ["Kept first. Kept after.", "", "Last."])))
        got = [(d["reason"], d["source"]) for d in drops]
        self.assertEqual(got, [("aside", "manifest"), ("restates", "manifest")])

    def test_ambiguous_anchor_refuses(self):
        lines = page((TOPIC, self.BODY))
        with self.assertRaisesRegex(
            trim2.TrimError, 'ambiguous anchor in topic:t: "Kept'
        ):
            trim2.apply(lines, pack2.section_ids(lines), [entry("Kept")])

    def test_stale_anchor_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "parsed.json").write_text(json.dumps(parsed()))
            brief = json.loads(BRIEF.read_text(encoding="utf-8"))
            spans = pack2.section_ids(pack2.render(parsed(), brief))
            sid = next(s["id"] for s in spans if s["id"].startswith("topic:"))
            path = manifest_file(tmp, [entry("no such text anywhere", section=sid)])
            argv = [str(tmp / "parsed.json"), str(tmp / "out"), "--brief", str(BRIEF)]
            with mock.patch.object(trim2, "MANIFEST", path):
                rc, _, err = run(tmp, argv)
            self.assertEqual(rc, 1)
            self.assertIn(
                f'error: trim.json: stale anchor in {sid}: "no such text', err
            )
            self.assertFalse((tmp / "out").exists())

    def test_bad_reason_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            path = manifest_file(d, [entry("x", reason="boring")])
            with self.assertRaisesRegex(trim2.TrimError, "reason 'boring'"):
                trim2.load_manifest(path)

    def test_bad_key_or_section_refuses(self):
        bad = {
            "keys": [{**entry("x"), "why": "?"}],
            "context": [entry("x", section="atom:asking--a")],
        }
        with tempfile.TemporaryDirectory() as d:
            for name, drops in bad.items():
                with self.subTest(name), self.assertRaises(trim2.TrimError):
                    trim2.load_manifest(manifest_file(d, drops))

    def refuses(self, body, anchor, why):
        lines = page((TOPIC, body))
        with self.assertRaisesRegex(trim2.TrimError, f"{why} in topic:t: "):
            trim2.apply(lines, pack2.section_ids(lines), [entry(anchor)])

    def test_heading_or_fence_anchor_refuses(self):
        body = ["Kept.", "", "#### Sub", "", "```", "code line", "```", "", "Last."]
        for anchor in ("#### Sub", "code line", "Kept.\n\n#### Sub"):
            with self.subTest(anchor):
                self.refuses(body, anchor, "anchor touches a heading or fence")

    def test_mid_word_anchor_refuses(self):
        for anchor in ("side that goes.", "An aside that go"):
            with self.subTest(anchor):
                self.refuses(self.BODY, anchor, "anchor off a line or sentence edge")

    def test_emptying_anchor_refuses(self):
        self.refuses(["Only.", "", "#### Sub"], "Only.", "anchor empties its section")

    def test_refusal_shows_anchor_on_one_line(self):
        lines = page((TOPIC, self.BODY))
        m = [entry("Kept first. An aside that goes. Kept after.\n\nWhole line gone.")]
        with self.assertRaisesRegex(
            trim2.TrimError, 'anchor in topic:t: "Kept[^\n]*⏎⏎Whole'
        ):
            trim2.apply(lines, pack2.section_ids(lines), m)


if __name__ == "__main__":
    unittest.main()
