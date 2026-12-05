"""The five composed kinds, the divider line, the receipt guard.
The render cases spawn .venv's python (python-pptx); the registry and reconcile cases are stdlib."""

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import kinds  # noqa: E402
import receipt  # noqa: E402

VENVPY = ROOT / ".venv/bin/python"
RENDER = ROOT / "scripts/deck/render.py"
NEW = ("statement", "text_visual", "quote", "visual", "compare")
CALLOUT = {
    "form": "callout",
    "params": {"tag": "the tag", "line": "the one line", "supports": ["a support"]},
}
FACE = {"rung": 2, "rung_total": 6, "notes": ["say"]}


def slide(kind, **fields):
    return {"kind": kind, "id": f"{kind}-01", **FACE, **fields}


def five():
    return [
        slide("statement", text="Bake to the order book."),
        slide("text_visual", title="T", body=["a", "b", "c", "d"], visual=CALLOUT),
        slide("quote", quote={"text": "a quoted line", "source": "a regular"}),
        slide("visual", title="T", caption="a caption", visual=CALLOUT),
        slide(
            "compare",
            title="T",
            left={"head": "before", "rows": ["r1", "r2", "r3", "r4", "r5"]},
            right={"head": "after", "rows": ["s1"]},
        ),
    ]


def render(slides, **top):
    """(returncode, stderr, receipt rows or None, pptx path): render.py as a subprocess."""
    d = Path(tempfile.mkdtemp(prefix="deck2-kinds-"))
    spec, out, rec = d / "spec.json", d / "x.pptx", d / "x.receipt.json"
    spec.write_text(json.dumps({**top, "slides": slides}), encoding="utf-8")
    run = subprocess.run(
        [str(VENVPY), str(RENDER), str(spec), str(out), f"--receipt={rec}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    rows = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else None
    return run.returncode, run.stderr, rows, out


def slide_xml(pptx, n):
    with zipfile.ZipFile(pptx) as z:
        return z.read(f"ppt/slides/slide{n}.xml").decode("utf-8")


def frames(xml):
    """{shape name: (x, y, w, h)} in EMU, the slide's last shape per name."""
    out = {}
    for sp in re.findall(r"<p:(?:sp|cxnSp)>.*?</p:(?:sp|cxnSp)>", xml, re.S):
        name = re.search(r'<p:cNvPr id="\d+" name="([^"]*)"', sp).group(1)
        if off := re.search(
            r'<a:off x="(\d+)" y="(\d+)"/><a:ext cx="(\d+)" cy="(\d+)"', sp
        ):
            out[name] = tuple(map(int, off.groups()))
    return out


def intersects(a, b):
    return (
        a[0] < b[0] + b[2]
        and b[0] < a[0] + a[2]
        and a[1] < b[1] + b[3]
        and b[1] < a[1] + a[3]
    )


NEUTRAL_HEX = json.loads((ROOT / "scripts/deck/theme.json").read_text())["palette"][
    "NEUTRAL"
]["hex"]


def run_style(xml, t):
    """(sz, srgb color) of the run that draws exactly `t`."""
    run = re.search(rf"<a:r>((?:(?!</a:r>).)*?)<a:t>{re.escape(t)}</a:t>", xml, re.S)
    assert run, t
    sz = re.search(r'sz="(\d+)"', run.group(1)).group(1)
    color = re.search(r'<a:srgbClr val="([0-9A-F]{6})"', run.group(1)).group(1)
    return int(sz), color


def anchor(xml, name):
    """The bodyPr anchor of the shape named `name`."""
    sp = next(
        sp
        for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S)
        if f'name="{name}"' in sp
    )
    return re.search(r'<a:bodyPr[^>]*anchor="(\w+)"', sp).group(1)


def reconcile(spec, rows):
    d = Path(tempfile.mkdtemp(prefix="deck2-receipt-"))
    (d / "spec.json").write_text(json.dumps(spec))
    (d / "rec.json").write_text(json.dumps(rows))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = receipt.reconcile(str(d / "spec.json"), str(d / "rec.json"))
    return code, out.getvalue()


class Registry(unittest.TestCase):
    def test_five_rows_named_composed_unaudited(self):
        for k in NEW:
            row = kinds.KINDS[k]
            self.assertEqual(row.drawer, f"{k}_slide")
            self.assertEqual(row.policy, (), k)
            self.assertTrue(row.composed, k)
            self.assertFalse(row.page or row.evidence or row.anchors, k)

    def test_caps(self):
        self.assertEqual((kinds.BODY_MAX, kinds.ROWS_MAX), (4, 5))

    def test_date_shape(self):
        for ok in (
            "2025-08-07",
            "2025-06",
        ):
            self.assertEqual(kinds.date_problems({"date": ok}, ()), [], ok)
        for span in (["2025-12-07", "2026-04-25"], ["2025-08", "2025-08-07"]):
            self.assertEqual(
                kinds.date_problems({"id": "s-2", "date": span}, {"s-2"}), [], span
            )
            self.assertRegex(
                kinds.date_problems({"id": "s-1", "date": span}, {"s-2"})[0],
                "one date per chip outside the span allow-list",
                span,
            )
        self.assertEqual(kinds.date_problems({}, ()), [])
        for bad in (
            "2025-13",
            "2025-02-30",
            "2025-8-07",
            "7 Aug 2025",
            2025,
            [],
            ["2025-06"],
            ["2025-06", "2025-07", "2025-08"],
            ["2025-06", 7],
        ):
            self.assertRegex(
                kinds.date_problems({"date": bad}, ())[0], "^date must be ", bad
            )
        self.assertEqual(
            kinds.date_problems({"date": ["2026-04-25", "2025-12-07"]}, ()),
            ["date span ['2026-04-25', '2025-12-07'] runs backwards"],
        )


def row(i, kind, form, added, **extra):
    return {
        "index": i,
        "kind": kind,
        "stem": None,
        "form": form,
        "drawn": True,
        "shapes": added + 2,
        "drawer_shapes": added,
        "params": [],
        "illustration": None,
    } | extra


class StateRowNotes(unittest.TestCase):
    """state_rows `notes`: optional, but one non-empty string per state when given."""

    def problems(self, **extra):
        import forms

        rows = {
            "header": "h",
            "states": ["one", "two"],
            "highlight": "two",
            "highlight_note": "n",
            "footer": "f",
        }
        return forms.params_problems("state_rows", {**rows, **extra})

    def test_notes_are_one_per_state(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.problems(notes=["a", "b"]), [])
        want = ["param 'notes' must be one non-empty string per state"]
        self.assertEqual(self.problems(notes=["a"]), want)
        self.assertEqual(self.problems(notes=["a", " "]), want)


class ReconcileGuard(unittest.TestCase):
    SPEC = {
        "slides": [
            slide("text_visual", title="T", body=["a"], visual=CALLOUT),
            slide("visual", title="T", visual=CALLOUT),
            slide("hole", stem="h", title="T", visual=CALLOUT),
        ]
    }
    ROWS = [
        row(0, "text_visual", "callout", 3),
        row(1, "visual", "callout", 3),
        row(2, "hole", "hole", 4),
    ]

    def test_clean_pair_exits_0(self):
        code, out = reconcile(self.SPEC, self.ROWS)
        self.assertEqual(code, 0, out)

    def test_zero_shape_visual_drawer_reds(self):
        rows = json.loads(json.dumps(self.ROWS))
        rows[1].update(drawer_shapes=0)
        code, out = reconcile(self.SPEC, rows)
        self.assertEqual(code, 1)
        self.assertIn(
            "slide 1 (visual): drawer 'callout' added 0 shapes -- page chrome only", out
        )

    def test_visual_slide_declares_its_form(self):
        rows = json.loads(json.dumps(self.ROWS))
        rows[0].update(form="text_visual")
        code, out = reconcile(self.SPEC, rows)
        self.assertEqual(code, 1)
        self.assertIn("spec declares 'callout', receipt drew 'text_visual'", out)

    def test_hole_keeps_its_visual_but_declares_hole(self):
        self.assertEqual(receipt.declared_form(self.SPEC["slides"][2]), "hole")


@unittest.skipUnless(VENVPY.exists(), "python-pptx lives in .venv only")
class Drawers(unittest.TestCase):
    def test_every_kind_draws_at_least_one_shape(self):
        code, err, rows, _ = render(five())
        self.assertEqual(code, 0, err)
        self.assertEqual([r["kind"] for r in rows], list(NEW))
        for r in rows:
            self.assertGreaterEqual(r["drawer_shapes"], 1, r["kind"])
        self.assertEqual(
            [r["form"] for r in rows if r["kind"] in ("text_visual", "visual")],
            ["callout"] * 2,
        )
        self.assertEqual(rows[1]["params"], ["line", "supports", "tag"])

    def test_comparison_matrix_spans_the_width_only_on_a_bodyless_visual(self):
        # On a `visual` slide the matrix runs margin to margin with the caption under it; on a
        # text_visual the body owns the left half, so it stays in the atom column.
        matrix = {
            "form": "comparison_matrix",
            "params": {
                "header": "h",
                "options": ["a", "b"],
                "rows": [["f1", "x", "y"], ["f2", "z", "w"], ["f3", "u", "v"]],
            },
        }
        long_cap = " ".join(["a caption long enough to wrap across the slide"] * 6)
        code, err, _, pptx = render(
            [
                slide("visual", title="T", caption=long_cap, visual=matrix),
                slide("text_visual", title="T", body=["a"], visual=matrix),
            ]
        )
        self.assertEqual(code, 0, err)
        emu, vis_x = 914400, 10.4  # render.py VIS_X, in inches

        def shapes(n):
            """[(name, x, y, bottom in EMU, run sizes)] for slide n's drawn shapes."""
            out = []
            xml = slide_xml(pptx, n)
            for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
                name = re.search(r'<p:cNvPr id="\d+" name="([^"]*)"', sp).group(1)
                off = re.search(
                    r'<a:off x="(\d+)" y="(\d+)"/><a:ext cx="\d+" cy="(\d+)"', sp
                )
                if off:
                    x, y, h = map(int, off.groups())
                    out.append((name, x, y, y + h, set(re.findall(r'sz="(\d+)"', sp))))
            return out

        wide, column = shapes(1), shapes(2)
        wcells = [sh for sh in wide if sh[0].startswith("Rounded")]
        caption = [sh for sh in wide if sh[0] == "visual:caption"]
        self.assertLess(min(sh[1] for sh in wcells), vis_x * emu)
        self.assertEqual([sh[1] for sh in caption], [int(0.8 * emu)])  # theme M
        self.assertGreater(caption[0][2], max(sh[3] for sh in wcells))
        # Option + factor labels 32pt, cells 24pt (header 40pt is a text frame).
        self.assertEqual(set().union(*(sh[4] for sh in wcells)), {"3200", "2400"})
        ccells = [sh for sh in column if sh[0].startswith("Rounded")]
        self.assertGreaterEqual(min(sh[1] for sh in ccells), vis_x * emu)
        # The column path's header row sits at y=2834639, not 1 EMU lower.
        self.assertEqual(min(sh[2] for sh in ccells), 2834639)

    def test_text_visual_without_visual_refuses_naming_the_id(self):
        code, err, rows, _ = render([slide("text_visual", title="T", body=["a"])])
        self.assertNotEqual(code, 0)
        self.assertIn("text_visual-01: text_visual has no visual", err)
        self.assertIsNone(rows)

    def test_visual_without_visual_refuses_naming_the_id(self):
        code, err, rows, _ = render([slide("visual", title="T", caption="c")])
        self.assertNotEqual(code, 0)
        self.assertIn("visual-01: visual has no visual", err)
        self.assertIsNone(rows)

    def test_visual_without_params_refuses_naming_the_missing_keys(self):
        code, err, rows, _ = render(
            [slide("visual", title="T", visual={"form": "callout"})]
        )
        self.assertNotEqual(code, 0)
        self.assertIn("visual-01: callout -- missing param 'line'", err)
        self.assertIsNone(rows)

    def test_body_over_cap_refuses_naming_the_id(self):
        code, err, rows, _ = render(
            [slide("text_visual", title="T", body=list("abcde"), visual=CALLOUT)]
        )
        self.assertNotEqual(code, 0)
        self.assertIn("text_visual-01: text_visual body has 5 lines, cap 4", err)
        self.assertIsNone(rows)

    def test_rows_over_cap_refuses_naming_the_id(self):
        code, err, rows, _ = render(
            [
                slide(
                    "compare",
                    title="T",
                    left={"head": "before", "rows": ["a"]},
                    right={"head": "after", "rows": list("abcdef")},
                )
            ]
        )
        self.assertNotEqual(code, 0)
        self.assertIn("compare-01: compare column 'after' has 6 rows, cap 5", err)

    def test_compare_null_row_draws_no_box_and_keeps_the_grid(self):
        code, err, _, out = render(
            [
                slide(
                    "compare",
                    title="T",
                    left={"head": "before", "rows": ["a", None, "c"]},
                    right={"head": "after", "rows": ["x", "y", "z"]},
                )
            ]
        )
        self.assertEqual(code, 0, err)
        f = frames(slide_xml(out, 1))
        self.assertNotIn("compare:row-0-1", f)
        for ri in (0, 2):
            self.assertEqual(f[f"compare:row-0-{ri}"][1], f[f"compare:row-1-{ri}"][1])

    def test_statement_bullets_draw_each_bullet_text(self):
        bullets = ["first bullet point", "second bullet point", "third bullet point"]
        code, err, rows, out = render(
            [
                slide(
                    "statement",
                    text="The lead line.",
                    bullets=bullets,
                    closing="The close.",
                )
            ]
        )
        self.assertEqual(code, 0, err)
        xml = slide_xml(out, 1)
        for t in ("The lead line.", *bullets, "The close."):
            self.assertIn(f"<a:t>{t}</a:t>", xml)
        self.assertEqual(xml.count("<a:buChar"), len(bullets))

    def test_subtitle_is_small_grey_under_the_title_and_pushes_content_down(self):
        sub = "the short original"
        bases = [b for b in five() if b["kind"] in kinds.SUBTITLE_KINDS]
        # text_visual, visual, compare (a media slide owes a file on disk)
        self.assertEqual(len(bases), 3)
        code, err, _, out = render(bases + [b | {"subtitle": sub} for b in bases])
        self.assertEqual(code, 0, err)
        n = len(bases)
        gap = round(
            914400
            * float(
                re.search(
                    r"SUBTITLE_BODY_GAP_IN = [\d.]+, [\d.]+, ([\d.]+)",
                    RENDER.read_text(encoding="utf-8"),
                ).group(1)
            )
        )
        self.assertGreater(gap, 0)

        def content_top(xml):
            """The topmost non-chrome shape's y (EMU)."""
            return min(
                int(m.group(1))
                for sp in re.findall(r"<p:(?:sp|cxnSp)>.*?</p:(?:sp|cxnSp)>", xml, re.S)
                if 'name="chrome:' not in sp
                if (m := re.search(r'<a:off x="\d+" y="(\d+)"/>', sp))
            )

        for k, b in enumerate(bases, 1):
            plain, subbed = slide_xml(out, k), slide_xml(out, k + n)
            sf = frames(subbed)
            # absent: no subtitle shape, the title box middle-anchored as before
            self.assertNotIn("chrome:subtitle", frames(plain), b["kind"])
            self.assertEqual(anchor(plain, "chrome:title"), "ctr", b["kind"])
            # present: its text, smaller than the title, in NEUTRAL, clear of the title box
            sz, color = run_style(subbed, sub)
            self.assertLess(sz, run_style(subbed, b["title"])[0], b["kind"])
            self.assertEqual(color, NEUTRAL_HEX, b["kind"])
            self.assertFalse(
                intersects(sf["chrome:title"], sf["chrome:subtitle"]), b["kind"]
            )
            # content starts SUBTITLE_BODY_GAP_IN lower, and that far clear of the subtitle
            sub_bottom = sf["chrome:subtitle"][1] + sf["chrome:subtitle"][3]
            self.assertAlmostEqual(
                content_top(subbed) - content_top(plain), gap, delta=2, msg=b["kind"]
            )
            self.assertGreaterEqual(
                content_top(subbed) - sub_bottom, gap - 2, b["kind"]
            )

    def test_closing_note_is_small_grey_last_in_the_statement_stack(self):
        base = slide(
            "statement",
            text="The lead line.",
            bullets=["a bullet"],
            closing="The close.",
        )
        note = "the short original"
        code, err, _, out = render([base, base | {"closing_note": note}])
        self.assertEqual(code, 0, err)
        plain, noted = slide_xml(out, 1), slide_xml(out, 2)
        self.assertNotIn(note, plain)
        self.assertEqual(noted.count("<a:p>"), plain.count("<a:p>") + 1)
        sz, color = run_style(noted, note)
        self.assertLess(sz, run_style(noted, "The close.")[0])
        self.assertEqual(color, NEUTRAL_HEX)
        self.assertLess(noted.index("<a:t>The close.</a:t>"), noted.index(note))

    def test_closing_note_counts_in_the_statement_fit_measure(self):
        # The note's height joins the stack's measure: 3 bullets that hold T_BODY alone
        # shrink beside a long note; 9 that fit at a smaller size alone refuse with it.
        bullet = (
            "a bullet long enough to wrap onto a second line across the whole frame"
            " width, and then keep going a while"
        )
        note = ("n" * 9 + " ") * 19 + "n" * 9

        def stmt(k, **extra):
            return slide(
                "statement",
                text="The lead line.",
                bullets=[bullet] * k,
                closing="The close.",
                **extra,
            )

        code, err, _, out = render([stmt(3), stmt(3, closing_note=note)])
        self.assertEqual(code, 0, err)
        alone = run_style(slide_xml(out, 1), bullet)[0]
        self.assertGreater(alone, run_style(slide_xml(out, 2), bullet)[0])
        self.assertEqual(render([stmt(9)])[0], 0)
        code, _, rows, _ = render([stmt(9, closing_note=note)])
        self.assertNotEqual(code, 0)
        self.assertIsNone(rows)

    def test_divider_line_is_one_more_shape_and_its_text(self):
        base = {"kind": "divider", "title": "sec", **FACE}
        code, err, rows, out = render([base, base | {"line": "one line claim"}])
        self.assertEqual(code, 0, err)
        self.assertEqual(rows[1]["shapes"], rows[0]["shapes"] + 1)
        self.assertNotIn("one line claim", slide_xml(out, 1))
        self.assertIn("one line claim", slide_xml(out, 2))
        self.assertRegex(slide_xml(out, 2), r'name="divider:line"')

    def test_refrain_is_one_more_shape_on_every_kind(self):
        line = "Which shelf ran out first?"
        bases = five()
        code, err, _, out = render(bases + [b | {"refrain": line} for b in bases])
        self.assertEqual(code, 0, err)
        n = len(bases)
        for k, b in enumerate(bases, 1):
            plain, banded = slide_xml(out, k), slide_xml(out, k + n)
            self.assertEqual(
                banded.count("<p:cNvPr "), plain.count("<p:cNvPr ") + 1, b["kind"]
            )
            self.assertNotIn(line, plain)
            self.assertIn(f"<a:t>{line}</a:t>", banded)
            self.assertIn('name="chrome:refrain"', banded)

    def test_date_chip_is_written_out_on_every_kind_beside_the_rung_label(self):
        bases = [
            b | {"rung_label": "Rung 2 · a label as wide as they come"} for b in five()
        ]
        dates = [
            ("2025-08-07", "7 Aug 2025"),
            ("2025-06", "Jun 2025"),
            (["2025-12-07", "2026-04-25"], "7 Dec 2025 → 25 Apr 2026"),
        ]
        dated = [
            b | {"date": dates[k % 3][0]} | ({"id": "q3-season"} if k % 3 == 2 else {})
            for k, b in enumerate(bases)
        ]
        code, err, _, _ = render(bases + dated)
        self.assertEqual(code, 1)
        self.assertIn("one date per chip outside the span allow-list", err)
        code, err, _, out = render(bases + dated, date_span_ids=["q3-season"])
        self.assertEqual(code, 0, err)
        n, titled = len(bases), 0
        for k, b in enumerate(bases, 1):
            plain, chipped = slide_xml(out, k), slide_xml(out, k + n)
            self.assertNotIn('name="chrome:date"', plain, b["kind"])
            titled += 'name="chrome:title"' in chipped
            f = frames(chipped)
            self.assertIn(f"<a:t>{dates[(k - 1) % 3][1]}</a:t>", chipped, b["kind"])
            date = f["chrome:date"]
            self.assertAlmostEqual(
                date[0] + date[2], 19.2 * 914400, delta=2, msg=b["kind"]
            )
            for other in ("chrome:rung-label", "chrome:title"):
                if other in f:
                    self.assertFalse(intersects(date, f[other]), (b["kind"], other))
            self.assertIn("chrome:rung-label", f)
        self.assertGreater(titled, 0)

    def test_the_cover_date_draws_no_chip(self):
        cover = {"kind": "cover", "title": "T", "date": "4 Oct 2026", "room": "r"}
        code, err, _, out = render([cover | {"rung": 0, "rung_total": 6}])
        self.assertEqual(code, 0, err)
        self.assertNotIn('name="chrome:date"', slide_xml(out, 1))
        self.assertIn("4 Oct 2026", slide_xml(out, 1))

    def test_a_wide_form_and_its_caption_stop_above_the_refrain_band(self):
        # render.floor_y: with `refrain` set, a visual's wide form and its caption frame end at
        # the band's top, not the bottom margin (refrain-blind, the caption frame overlaps it).
        matrix = {
            "form": "comparison_matrix",
            "params": {
                "header": "h",
                "options": ["a", "b"],
                "rows": [["f1", "x", "y"], ["f2", "z", "w"], ["f3", "u", "v"]],
            },
        }
        code, err, _, pptx = render(
            [
                slide(
                    "visual",
                    title="T",
                    caption="a caption under the matrix",
                    visual=matrix,
                    refrain="Which shelf ran out first?",
                )
            ]
        )
        self.assertEqual(code, 0, err)
        xml = slide_xml(pptx, 1)
        frames = []  # (name, top, bottom) in EMU, for every shape and connector on the slide
        for sp in re.findall(r"<p:(?:sp|cxnSp)>.*?</p:(?:sp|cxnSp)>", xml, re.S):
            name = re.search(r'<p:cNvPr id="\d+" name="([^"]*)"', sp).group(1)
            off = re.search(r'<a:off x="\d+" y="(\d+)"/><a:ext cx="\d+" cy="(\d+)"', sp)
            if off:
                y, h = map(int, off.groups())
                frames.append((name, y, y + h))
        band = [f for f in frames if f[0] == "chrome:refrain"]
        rest = [f for f in frames if f[0] != "chrome:refrain"]
        self.assertEqual(len(band), 1)
        self.assertIn("visual:caption", [f[0] for f in rest])
        low = max(rest, key=lambda f: f[2])
        self.assertLessEqual(low[2], band[0][1], low)

    def test_refrain_on_an_evidence_band_slide_refuses(self):
        # render.refrain_band: a slide that drew chrome:rule (atom, build, todo) owns the strip.
        todo = {"kind": "todo", "title": "T", "stem": "s", **FACE, "refrain": "r"}
        code, err, rows, _ = render([todo])
        self.assertNotEqual(code, 0)
        self.assertIn(
            "slide 0: refrain on a todo slide collides with its evidence band", err
        )
        self.assertIsNone(rows)


if __name__ == "__main__":
    unittest.main()
