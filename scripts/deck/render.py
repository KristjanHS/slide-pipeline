"""Render a visual spec (JSON) into a .pptx. One renderer, one theme, one diagram vocabulary.

Usage: python render.py spec.json out.pptx [--media DIR] [--receipt=PATH]
"""

import inspect
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kinds  # noqa: E402  (same directory, not installed)
from forms import DRAWABLE, REQUIRES, UNKNOWN, magnitude, params_problems  # noqa: E402  (same directory, not installed)
from receipt import carries_form  # noqa: E402  (same directory, not installed)
from grid import (  # noqa: E402  (same directory, not installed)
    CONTENT_Y_MIN_IN,
    EDGE_PT,
    EVID_H_IN,
    EVID_Y_IN,
    GUT,
    RULE_Y_IN,
    SRC_H_IN,
    SRC_Y_IN,
    NODE_PT,
    PX_GRID,
    VIS_W_PX,
    VIS_X_PX,
    col_px,
    col_x_px,
)

# appended, never inserted at 0: scripts/deck keeps import precedence over deck2
sys.path.append(str(Path(__file__).resolve().parent.parent / "deck2"))
import canvas  # noqa: E402  (scripts/deck2: the v2 form kept outside FORMS)

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

# ---------- theme: tokens from theme.json (each value carries its citation) ----------
THEME = json.loads((Path(__file__).resolve().parent / "theme.json").read_text())
_PAL = {k: RGBColor.from_string(v["hex"]) for k, v in THEME["palette"].items()}
INK, WHITE, RED, GREEN, NEUTRAL = (
    _PAL[k] for k in ("INK", "WHITE", "RED", "GREEN", "NEUTRAL")
)
TINT = {k: RGBColor.from_string(v["hex"]) for k, v in THEME["tint"].items()}
ACCENT = {"red": RED, "green": GREEN, "neutral": NEUTRAL}
# Six section hues: each extends ACCENT (line/solid) and TINT (pale fill), so a hue
# name flows through box()'s existing branches -- `teal` tints, `teal_strong` fills solid
# with white text, `panel_teal` fills with no line -- exactly as `neutral` does. Reserved
# RED/GREEN keep their defect/gate meanings and are not in this set.
for _name, _h in THEME["hues"].items():
    ACCENT[_name] = RGBColor.from_string(_h["hex"])
    TINT[_name] = RGBColor.from_string(_h["tint"])
HUE_ORDER = THEME["hue_order"]["order"].split()

TITLE_FONT, BODY_FONT = THEME["fonts"]["title"]["name"], THEME["fonts"]["body"]["name"]
MONO_FONT = THEME["fonts"]["mono"]["name"]
T_TITLE, T_BODY, T_EVID, T_DIAG, T_DIAG_SMALL, T_MONO = (
    THEME["type"][k]["pt"]
    for k in ("T_TITLE", "T_BODY", "T_EVID", "T_DIAG", "T_DIAG_SMALL", "T_MONO")
)
# state_rows, self_locate_ladder and timeline draw one step up (24/22pt).
T_DIAG_UP, T_DIAG_SMALL_UP = T_DIAG + 2, T_DIAG_SMALL + 2


def set_tier(tier):
    """TIER moves the title size; the box height and content top follow it (the spec builder splits the body)."""
    global T_TITLE, TITLE_H, CONTENT_Y
    T_TITLE = THEME["tiers"][tier]["T_TITLE"]["pt"]
    TITLE_H, CONTENT_Y = _title_geom(T_TITLE)


SLIDE_W_IN, SLIDE_H_IN = (
    THEME["layout"]["SLIDE_W_IN"]["in"],
    11.25,
)  # 1920 x 1080 px at 96 px/in
M = THEME["layout"]["M"]["in"]  # outer margin, read from theme.json
TITLE_Y = 0.7
# CONTENT_Y_MIN holds when the title box is short (small tier); TITLE_LEAD matches proof.py render-fit.
CONTENT_Y_MIN, CONTENT_BOTTOM = CONTENT_Y_MIN_IN, 8.0
TITLE_LEAD, TITLE_MARGIN = 1.22, 0.2  # line-height multiple + box slack


def _title_geom(pt):
    """Title box tall enough for a 2-line title at `pt`, and the content top that clears it."""
    h = 2 * pt * TITLE_LEAD / 72 + TITLE_MARGIN
    return h, max(CONTENT_Y_MIN, TITLE_Y + h)


TITLE_H, CONTENT_Y = _title_geom(T_TITLE)
BODY_X, BODY_W = M, 8.9
VIS_X, VIS_W = 10.4, 8.8
# ---------- whiteboard grid ----------
# The column formula col = (INNER - (N-1)*GUT)/N lives in grid.py (stdlib), shared with
# geometry.py so the drawn columns and the verified columns cannot drift. Values are px
# on the 1600-px design grid; on this 20in slide one grid px is 1/80 in.
_GRID_PX_IN = PX_GRID / SLIDE_W_IN
assert (round(VIS_X * _GRID_PX_IN), round(VIS_W * _GRID_PX_IN)) == (
    VIS_X_PX,
    VIS_W_PX,
), "grid.py VIS_*_PX drifted from render.py's VIS_X/VIS_W"
GUT_IN = GUT / _GRID_PX_IN


def col_w_in(n):
    """Whiteboard column width in inches: (INNER - (N-1)*GUT) / N."""
    return col_px(n) / _GRID_PX_IN


def col_x_in(X, i, n):
    """Left edge of column i of n, inside the drawer region that starts at X."""
    return X + (col_x_px(i, n) - VIS_X_PX) / _GRID_PX_IN


RULE_Y = RULE_Y_IN
EVID_X, EVID_Y, EVID_W, EVID_H = M + 0.6, EVID_Y_IN, SLIDE_W_IN - 2 * M - 0.6, EVID_H_IN
# The provenance footer: one right-aligned line under the evidence band,
# `source: <store>`, drawn only on an entry that carries `source` (the spec builder stamps
# it). Sits below EVID_Y + EVID_H and inside the slide, so neither the band
# check nor bounds sees it as a diagram shape.
SRC_X, SRC_Y, SRC_W, SRC_H = SLIDE_W_IN - M - 6.0, SRC_Y_IN, 6.0, SRC_H_IN
# The authoring-cost column, its OWN frame on the same footer band: `source:` is
# drawn only for a store-mapped entry, and the column belongs on every slide whose atom carries a
# `session_cost` key, so it cannot ride that run. Left-aligned from the margin up to SRC_X, which
# is where the source box begins -- the two spans are adjacent and disjoint by construction, so
# neither can overlap the other however long its text runs.
CTX_X, CTX_Y, CTX_W, CTX_H = M, SRC_Y, SRC_X - M, SRC_H


# ---------- low-level helpers ----------
def _nostyle(shape):
    st = shape._element.find(qn("p:style"))
    if st is not None:
        shape._element.remove(st)


def _font(run, size, bold=False, italic=False, color=INK, face=BODY_FONT):
    f = run.font
    f.size, f.bold, f.italic, f.name = Pt(size), bold, italic, face
    f.color.rgb = color


def text(
    slide,
    x,
    y,
    w,
    h,
    paras,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    space_after=0,
    fit=True,
):
    """paras: list of paragraphs; each paragraph is a list of (text, style-dict) runs.
    fit: shrink every run to the size the frame holds (floor GRID_MIN_PT); fit=False keeps
    the sizes. Either way a frame that cannot hold its text is a _FIT_MISSES refusal."""
    runs = [st for p in paras for _t, st in p]
    if runs:
        start = max(st["size"] for st in runs)
        texts = ["".join(t for t, _st in p) for p in paras]
        face = paras[0][0][1].get("face", BODY_FONT) if paras[0] else BODY_FONT
        bold = any(st.get("bold") for st in runs)
        fh = h - len(paras) * space_after / 72
        pt, _t, ok = _measure(
            texts, w, fh, bold, start, face, len(paras) > 1, fit, False
        )
        if not ok:
            _miss(texts, w, h, pt, fit)
        if fit and pt < start:
            paras = [
                [(t, {**st, "size": min(st["size"], pt)}) for t, st in p] for p in paras
            ]
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, runs in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        for t, st in runs:
            r = p.add_run()
            r.text = t
            _font(r, **{k: v for k, v in st.items() if k != "link"})
            if st.get("link"):
                r.hyperlink.address = st["link"]
    return tb


def _inset_w(w, h, style="neutral"):
    """The width box() measures a label against: the roundRect insets its text rect
    0.293 x radius a side (chip() budgets the same). A group _grid_fit over peers must
    measure at this width too, or one tight peer refits a point below its siblings."""
    adj = 0.04 if style.startswith("panel") else 0.14
    return w - 2 * 0.29289 * adj * min(w, h)


def box(
    slide,
    x,
    y,
    w,
    h,
    label,
    style="neutral",
    size=T_DIAG,
    bold=False,
    align=PP_ALIGN.CENTER,
    tight=False,
    name=None,
    line_pt=None,
    fit=True,
    measure=True,
):
    """style: neutral|red|green|<hue> (tinted), *_strong (solid), ghost (dashed outline), panel_* (tint, no line).
    <hue> is any of THEME["hues"] (teal/amber/violet/blue/pink/indigo); it behaves like neutral.
    tight: zero inner margins, for cells in a dense grid where 0.15in a side is a quarter of the width.
    fit: shrink the label to the size the box holds, margins first (floor GRID_MIN_PT); fit=False
    keeps `size`. Either way a label the box cannot hold is a _FIT_MISSES refusal.
    measure=False: the caller sized the box FROM the label (chip) -- nothing to fit or refuse."""
    lines = label if isinstance(label, list) else [label]
    texts = [ln[0] if isinstance(ln, (list, tuple)) else ln for ln in lines]
    if measure and any(t.strip() for t in texts):
        b = bold or any(isinstance(ln, (list, tuple)) and ln[1] for ln in lines)
        # the roundRect insets its text rect 0.293 x radius a side (chip() budgets the same)
        iw = _inset_w(w, h, style)
        pt, zeroed, ok = _measure(
            texts, iw, h, b, size, BODY_FONT, len(texts) > 1, fit, not tight
        )
        if not ok:
            _miss(texts, w, h, pt, fit)
        if fit:
            size, tight = pt, tight or zeroed
    if label == UNKNOWN:
        style = (
            "ghost"  # the unknown mark is dashed wherever a box carries it, never solid
        )
    shp = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shp.adjustments[0] = 0.04 if style.startswith("panel") else 0.14
    _nostyle(shp)
    fg = INK
    if style == "ghost":
        shp.fill.background()
        shp.line.color.rgb = NEUTRAL
        shp.line.width = Pt(2)
        shp.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        fg = NEUTRAL
    elif style.startswith("panel_"):
        shp.fill.solid()
        shp.fill.fore_color.rgb = TINT[style[6:]]
        shp.line.fill.background()
    elif style.endswith("_strong"):
        c = ACCENT[style[:-7]]
        shp.fill.solid()
        shp.fill.fore_color.rgb = c
        shp.line.color.rgb = c
        fg = WHITE
    elif style == "white":
        shp.fill.solid()
        shp.fill.fore_color.rgb = WHITE
        shp.line.color.rgb = NEUTRAL
        shp.line.width = Pt(1.5)
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = TINT[style]
        shp.line.color.rgb = ACCENT[style]
        shp.line.width = Pt(1.5)
    tf = shp.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0 if tight else 0.15)
    tf.margin_top = tf.margin_bottom = Inches(0 if tight else 0.05)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    lines = label if isinstance(label, list) else [label]
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        t, b = (ln[0], ln[1]) if isinstance(ln, (list, tuple)) else (ln, bold)
        r = p.add_run()
        r.text = t
        _font(r, size, bold=b, color=fg)
    if line_pt is not None:
        shp.line.width = Pt(line_pt)
    if name:
        shp.name = name
    return shp


GRID_MIN_PT = THEME["grid"]["GRID_MIN_PT"]["pt"]
SUMMARY_GAP_PT = 14  # even space after each summary row


def _grid_fit(texts, w, h, bold, start=T_DIAG_SMALL, face=BODY_FONT, stacked=False):
    """(pt, tight) for a group of grid cells: the largest size at which every text fits a w x h
    cell, measured with proof.py's own wrap. Margins go to zero before the size drops. At the
    floor a still-overflowing grid returns (GRID_MIN_PT, True); the box() that draws it then
    refuses the build (_fit's ok), and proof.py's render-fit check stays the backstop. `face` measures with the label's own font (a hero
    value set in the title face, say) so the picked size holds under proof.py's real-font render.

    proof.py measures the LibreOffice render, which breaks after a hyphen and lays glyphs a hair
    wider than PIL. Both are modelled here (split tokens on '-', shave the usable width by SAFE)
    so a size that passes this estimate survives that render rather than leaving a spill."""
    return _fit(texts, w, h, bold, start, face, stacked)[:2]


def _fit(
    texts, w, h, bold, start=T_DIAG_SMALL, face=BODY_FONT, stacked=False, margins=True
):
    """_grid_fit plus ok: False when the texts overflow even at GRID_MIN_PT with zero margins.
    margins=False skips the default-margin try (a text() frame or a tight box has none).
    A float start (a scaled style size) is rounded; a start already under GRID_MIN_PT is
    measured at itself, never refused for being small."""
    start = int(round(start))
    if margins and _cell_fits(texts, w, h, bold, start, 0.15, 0.05, face, stacked):
        return start, False, True
    for pt in range(start, min(start, GRID_MIN_PT) - 1, -1):
        if _cell_fits(texts, w, h, bold, pt, 0, 0, face, stacked):
            return pt, True, True
    return GRID_MIN_PT, True, False


# Labels box()/text() could not fit, refused by render()/smoke() before prs.save; _FIT_AT is
# the [slide index, id] the drawer in flight belongs to.
_FIT_MISSES: list[tuple] = []
_FIT_AT: list[object] = [None, None]


def _measure(texts, w, h, bold, start, face, stacked, fit, margins):
    """(pt, zeroed, ok): _fit when fitting; otherwise `start` kept and only measured."""
    if fit:
        return _fit(texts, w, h, bold, start, face, stacked, margins)
    m = (0.15, 0.05) if margins else (0, 0)
    return start, False, _cell_fits(texts, w, h, bold, start, *m, face, stacked)


def _miss(texts, w, h, pt, fit):
    head = " / ".join(texts)[:60]
    _FIT_MISSES.append((*_FIT_AT, head, w, h, pt, "floor" if fit else "fixed"))


def _refuse_misses():
    """Exit 1 naming every label no size could fit, before any pptx or receipt is written."""
    for i, sid, head, w, h, pt, why in _FIT_MISSES:
        print(
            f'error: label-fit: slide {i} {sid}: "{head}" does not fit '
            f"{w:.2f}x{h:.2f}in at {pt}pt ({why})"
        )
    if _FIT_MISSES:
        raise SystemExit(1)


def _units(t):
    # LibreOffice may break after a hyphen, so a hyphenated word is not one unbreakable run.
    out = []
    for word in t.split():
        parts = word.split("-")
        for k, part in enumerate(parts):
            frag = part + ("-" if k < len(parts) - 1 else "")
            if frag:
                out.append(frag)
    return out


SAFE = (
    0.93  # LibreOffice glyph advance runs a touch past PIL's; shave the width to match.
)


def _cell_fits(texts, w, h, bold, pt, mw, mh, face=BODY_FONT, stacked=False):
    """True when every text fits a w x h cell at `pt` with margins mw/mh (_grid_fit's measure)."""
    from proof import LINE, PX_IN, font, wrapped_lines

    # stacked: the texts are paragraphs of ONE cell, so their wrapped lines SUM
    # against the height -- measuring each against the full cell called a two-item
    # flow_verdict label green while LibreOffice spilled it.
    f, _ = font(face, bold, pt)
    iw = (w - 2 * mw) * SAFE * PX_IN
    total = 0
    for t in texts:
        words = _units(t)
        if words and max(f.getlength(x) for x in words) > iw:
            return False
        n = wrapped_lines(words, f, iw)
        total += n
        if not stacked and n * pt * LINE / 72 > h - 2 * mh:
            return False
    # One line of slack: across a stack LibreOffice's wrap points drift a line
    # from the PIL estimate (measured 0.08in over on a two-item label), and a
    # stacked cell has no per-text second check to absorb it. No wrap, no drift.
    slack = 1 if total > len(texts) else 0
    return not stacked or (total + slack) * pt * LINE / 72 <= h - 2 * mh


def _arrowhead(line_fmt):
    ln = line_fmt._get_or_add_ln()
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")


def line(slide, x1, y1, x2, y2, color=NEUTRAL, width=2.25, dashed=False, head=True):
    c = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    _nostyle(c)
    c.line.color.rgb = color
    c.line.width = Pt(width)
    if dashed:
        c.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    if head:
        _arrowhead(c.line)
    return c


def polyline(slide, pts, color=NEUTRAL, width=2.25):
    """Segments through pts; arrowhead on the last segment only."""
    for i in range(len(pts) - 1):
        (a, b), (c, d) = pts[i], pts[i + 1]
        line(slide, a, b, c, d, color=color, width=width, head=(i == len(pts) - 2))


def edge(
    slide,
    x1,
    y1,
    x2,
    y2,
    color=NEUTRAL,
    width=EDGE_PT,
    dashed=False,
    head=True,
    tail=False,
    name=None,
):
    """A whiteboard edge: a straight connector whose dash and arrowheads are raw
    <a:ln> children -- a:prstDash, a:headEnd, a:tailEnd, appended in schema order --
    extending _arrowhead's pattern (python-pptx exposes none of the three). `name`
    stamps the shape so geometry.py can hold its endpoints against the named nodes."""
    c = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    _nostyle(c)
    c.line.color.rgb = color
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    if dashed:
        etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")
    if tail:
        h = etree.SubElement(ln, qn("a:headEnd"))
        h.set("type", "triangle")
        h.set("w", "med")
        h.set("len", "med")
    if head:
        t = etree.SubElement(ln, qn("a:tailEnd"))
        t.set("type", "triangle")
        t.set("w", "med")
        t.set("len", "med")
    if name:
        c.name = name
    return c


def chip(slide, cx, cy, label, maxw, color=NEUTRAL, size=T_DIAG_SMALL, name=None):
    """An edge-label chip: a white pill centred on (cx, cy) and sized to its TEXT
    width, never a fixed box. A long label drops points to GRID_MIN_PT first, then wraps
    inside `maxw`; the height follows the wrapped line count, so proof.py's chrome-zone check
    still sees the true bottom."""
    from proof import LINE, PX_IN, font, wrapped_lines

    pt = size
    while True:
        f, _ = font(BODY_FONT, False, pt)
        # box() keeps 0.15in a side, and its roundRect (adjustment 0.14 of the short side)
        # insets the text rect 0.293 x radius a side -- unbudgeted, "why" at 20pt broke mid-word.
        inset = 2 * 0.14 * (pt * LINE / 72 + 0.14) * 0.29289
        need = f.getlength(label) / PX_IN / 0.93 + 0.3 + inset
        if need <= maxw or pt <= GRID_MIN_PT:
            break
        pt -= 1
    w = min(need, maxw)
    lines = max(1, wrapped_lines(label.split(), f, (w - 0.3 - inset) * PX_IN * 0.93))
    h = lines * pt * LINE / 72 + 0.14
    shp = box(
        slide,
        cx - w / 2,
        cy - h / 2,
        w,
        h,
        label,
        "white",
        size=pt,
        name=name,
        measure=False,
    )
    shp.line.color.rgb = color
    for para in shp.text_frame.paragraphs:
        for r in para.runs:
            r.font.color.rgb = color
    return shp


# ---------- diagram forms (the vocabulary) ----------
S = {"size": T_DIAG_SMALL}


def d_fan(s, p, X, Y):
    """question -> a field of named options inside a labelled container; a ghost for what it is not."""
    box(s, X + 1.9, Y, 5.0, 0.85, p["question"], "neutral_strong", bold=True)
    line(s, X + 4.4, Y + 0.85, X + 4.4, Y + 1.35)
    box(s, X, Y + 1.35, VIS_W, 2.95, "", "panel_neutral")
    text(
        s,
        X + 0.3,
        Y + 1.5,
        8.0,
        0.5,
        [[(p["container"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    # Cell holds a 2-line option; _grid_fit drops the label a point where an item is too wide.
    cw, ch, gap, rowstep = 1.95, 0.95, 0.18, 1.1
    items = p["items"]
    rows = [items[:4], items[4:]]
    fsize, ftight = _grid_fit(items, _inset_w(cw, ch), ch, bold=False)
    for ri, row in enumerate(rows):
        total = len(row) * cw + (len(row) - 1) * gap
        x0 = X + (VIS_W - total) / 2
        for i, it in enumerate(row):
            # Each option is a distinct alternative: cycle a section hue across them so the
            # field reads as separate points, not one grey block.
            box(
                s,
                x0 + i * (cw + gap),
                Y + 2.15 + ri * rowstep,
                cw,
                ch,
                it,
                HUE_ORDER[(ri * 4 + i) % len(HUE_ORDER)],
                size=fsize,
                tight=ftight,
            )
    box(s, X + 2.4, Y + 4.6, 4.0, 0.85, p["ghost"], "ghost")


def d_loop_split(s, p, X, Y):
    """before -> after: a red loop that keeps returning, and the neutral reading that breaks it.

    Two whiteboard columns: each panel owns col_w_in(2). The loop-back's corner
    segments end in free space, so only their node-side ends are stamped ('-' skips
    the other end in geometry.py)."""
    lw = col_w_in(2)
    x0 = col_x_in(X, 0, 2)
    box(s, x0, Y, lw, 5.3, "", "panel_red", name="node:loop_split:0:c0of2")
    text(
        s,
        x0 + 0.35,
        Y + 0.2,
        lw - 0.7,
        0.5,
        [[(p["left_header"], {"size": T_DIAG, "bold": True, "color": RED})]],
    )
    bw, bh = lw - 0.7, 0.75
    loop = p["loop"]
    lsize, ltight = _grid_fit(loop, _inset_w(bw, bh), bh, bold=False, start=T_DIAG)
    # ys spans the panel by the loop's own length; the loop-back arrow reads ys[-1], never a
    # fixed index -- a hardcoded ys[2] crashed a 1- or 2-state loop after the gate had passed.
    n = len(loop)
    step = (4.0 - 0.95 - bh) / (n - 1) if n > 1 else 0.0
    ys = [Y + 0.95 + i * step for i in range(n)]
    bx = x0 + 0.35
    rx, rail = bx + bw, x0 + lw - 0.2
    yl, yf = ys[-1] + bh / 2, ys[0] + bh / 2
    # edges first: the loop-back lands on box[0], drawn below
    edge(s, rx, yl, rail, yl, color=RED, head=False, name=f"edge:loop_split:{n + 1}:-")
    edge(s, rail, yl, rail, yf, color=RED, head=False)
    edge(s, rail, yf, rx, yf, color=RED, name="edge:loop_split:-:2")
    for i, st in enumerate(loop):
        box(
            s,
            bx,
            ys[i],
            bw,
            bh,
            st,
            "red",
            size=lsize,
            tight=ltight,
            name=f"node:loop_split:{i + 2}",
            line_pt=NODE_PT,
        )
        if i < n - 1:
            edge(
                s,
                bx + bw / 2,
                ys[i] + bh,
                bx + bw / 2,
                ys[i + 1],
                color=RED,
                name=f"edge:loop_split:{i + 2}:{i + 3}",
            )
    chip(s, x0 + lw / 2, Y + 4.55, p["loop_label"], lw - 0.5, color=RED)

    rX = col_x_in(X, 1, 2)
    rw = col_w_in(2)
    box(s, rX, Y, rw, 5.3, "", "panel_neutral", name="node:loop_split:1:c1of2")
    text(
        s,
        rX + 0.25,
        Y + 0.2,
        rw - 0.5,
        0.5,
        [[(p["right_header"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    # edges first: the cross edge leaves the left panel and lands on the box below
    edge(s, x0 + lw, Y + 2.65, rX + 0.2, Y + 2.65, name=f"edge:loop_split:0:{n + 2}")
    rb_pt, rb_tight = _grid_fit(
        [p["right_box"]], rw - 0.4, 1.4, bold=True, start=T_DIAG
    )
    box(
        s,
        rX + 0.2,
        Y + 1.95,
        rw - 0.4,
        1.4,
        p["right_box"],
        "neutral_strong",
        bold=True,
        size=rb_pt,
        tight=rb_tight,
        name=f"node:loop_split:{n + 2}",
        line_pt=NODE_PT,
    )
    text(
        s,
        rX + 0.2,
        Y + 3.55,
        rw - 0.4,
        1.2,
        [
            [
                (
                    p["right_label"],
                    {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL},
                )
            ]
        ],
        align=PP_ALIGN.CENTER,
    )


def d_two_paths(s, p, X, Y):
    """one source, two kinds of provenance: a solid chain you can check, a dashed one that never ran.

    Three whiteboard columns: source, first link, second link; the ghost box spans
    the two link columns. A long label drops a point (via _grid_fit, never widening into
    a neighbour) and the tags under each path are chips sized to their own text."""
    cw = col_w_in(3)
    x0, x1, x2 = (col_x_in(X, i, 3) for i in range(3))
    span = 2 * cw + GUT_IN
    src_pt, src_tight = _grid_fit([p["source"]], cw, 1.0, bold=True, start=T_DIAG)
    box(
        s,
        x0,
        Y + 2.05,
        cw,
        1.0,
        p["source"],
        "neutral_strong",
        bold=True,
        size=src_pt,
        tight=src_tight,
        name="node:two_paths:0:c0of3",
        line_pt=NODE_PT,
    )
    th_pt, _ = _grid_fit([p["top_header"]], span, 0.5, bold=True, start=T_DIAG)
    text(
        s,
        x1,
        Y,
        span,
        0.5,
        [[(p["top_header"], {"size": th_pt, "bold": True, "color": NEUTRAL})]],
    )
    edge(s, x0 + cw, Y + 2.3, x1, Y + 1.25, name="edge:two_paths:0:1")  # edges first
    edge(s, x1 + cw, Y + 1.12, x2, Y + 1.12, name="edge:two_paths:1:2")
    # The two provenance paths are distinct alternatives: the top (checkable) chain takes a
    # hue so it reads apart from the bottom ghost path that never ran.
    top_hue = HUE_ORDER[0]
    c0_pt, c0_tight = _grid_fit([p["top_chain"][0]], cw, 0.95, bold=False, start=T_DIAG)
    box(
        s,
        x1,
        Y + 0.65,
        cw,
        0.95,
        p["top_chain"][0],
        top_hue,
        size=c0_pt,
        tight=c0_tight,
        name="node:two_paths:1:c1of3",
        line_pt=NODE_PT,
    )
    c1_pt, c1_tight = _grid_fit([p["top_chain"][1]], cw, 1.25, bold=False, start=T_DIAG)
    box(
        s,
        x2,
        Y + 0.5,
        cw,
        1.25,
        p["top_chain"][1],
        top_hue,
        size=c1_pt,
        tight=c1_tight,
        name="node:two_paths:2:c2of3",
        line_pt=NODE_PT,
    )
    chip(s, x2 + cw / 2, Y + 2.4, p["top_tag"], cw)

    bh_pt, _ = _grid_fit([p["bottom_header"]], span, 0.5, bold=True, start=T_DIAG)
    text(
        s,
        x1,
        Y + 3.05,
        span,
        0.5,
        [[(p["bottom_header"], {"size": bh_pt, "bold": True, "color": NEUTRAL})]],
    )
    edge(s, x0 + cw, Y + 2.8, x1, Y + 4.1, dashed=True, name="edge:two_paths:0:3")
    box(
        s,
        x1,
        Y + 3.65,
        span,
        0.95,
        p["bottom_box"],
        "ghost",
        name="node:two_paths:3",
        line_pt=NODE_PT,
    )
    chip(s, x1 + span / 2, Y + 4.95, p["bottom_tag"], span - 0.5)


def d_flow_verdict(s, p, X, Y):
    """paper -> log -> verdict; a ghost for the figure that does not decide.

    Three whiteboard columns: paper and its ghost in the first, the edge-label
    chip in the middle, log and verdict in the third. The comparison edge is
    double-headed -- checked AGAINST -- via raw-OOXML a:headEnd + a:tailEnd."""
    cw = col_w_in(3)
    x0, x1, x2 = (col_x_in(X, i, 3) for i in range(3))
    lrh, vh = 2.6, 1.5  # side boxes hold a 2-item label; verdict box a 3-line one
    lr_bot = Y + 0.3 + lrh
    lpt, ltight = _grid_fit(
        list(p["left"]), _inset_w(cw, lrh), lrh, bold=True, start=T_DIAG, stacked=True
    )
    rpt, rtight = _grid_fit(
        list(p["right"]), _inset_w(cw, lrh), lrh, bold=True, start=T_DIAG, stacked=True
    )
    lr_pt, lr_tight = min(lpt, rpt), ltight or rtight
    # edges first: both ends land on the boxes drawn below
    edge(s, x0 + cw, Y + 1.4, x2, Y + 1.4, tail=True, name="edge:flow_verdict:0:1")
    box(
        s,
        x0,
        Y + 0.3,
        cw,
        lrh,
        [(p["left"][0], True)] + [(t, False) for t in p["left"][1:]],
        "neutral",
        size=lr_pt,
        tight=lr_tight,
        name="node:flow_verdict:0:c0of3",
        line_pt=NODE_PT,
    )
    box(
        s,
        x2,
        Y + 0.3,
        cw,
        lrh,
        [(p["right"][0], True)] + [(t, False) for t in p["right"][1:]],
        "neutral",
        size=lr_pt,
        tight=lr_tight,
        name="node:flow_verdict:1:c2of3",
        line_pt=NODE_PT,
    )
    # The connective label owns the middle column as a chip sized to its own text.
    chip(s, x1 + cw / 2, Y + 2.35, p["arrow_label"], cw)
    edge(
        s,
        x2 + cw / 2,
        lr_bot,
        x2 + cw / 2,
        Y + 3.3,
        color=GREEN,
        name="edge:flow_verdict:1:2",
    )
    verdict = p["verdict"] if isinstance(p["verdict"], list) else [p["verdict"]]
    v_pt, v_tight = _grid_fit(
        verdict, _inset_w(cw, vh), vh, bold=True, start=T_DIAG, stacked=True
    )
    box(
        s,
        x2,
        Y + 3.3,
        cw,
        vh,
        p["verdict"],
        "green_strong",
        bold=True,
        size=v_pt,
        tight=v_tight,
        name="node:flow_verdict:2:c2of3",
        line_pt=NODE_PT,
    )
    g_pt, g_tight = _grid_fit([p["ghost"]], cw, vh, bold=False, start=T_DIAG)
    box(
        s,
        x0,
        Y + 3.3,
        cw,
        vh,
        p["ghost"],
        "ghost",
        size=g_pt,
        tight=g_tight,
        name="node:flow_verdict:3:c0of3",
        line_pt=NODE_PT,
    )


def d_state_rows(s, p, X, Y):
    """a table of states; one row carries the named case."""
    text(
        s,
        X,
        Y + 0.1,
        VIS_W,
        0.5,
        [[(p["header"], {"size": T_DIAG_UP, "bold": True, "color": NEUTRAL})]],
    )
    from proof import PX_IN, font

    rh, gap, y = 0.8, 0.12, Y + 0.8
    # A noted row (the lit one, or every row under `notes`) sizes its note box to the measured
    # line (capped at the old 5.2in); the label's text rect ends 0.2in short of it and the row
    # grows (to 2 x rh) until label and note fit; past that the label refuses, the note shrinks.
    nf, _ = font(BODY_FONT, False, T_DIAG_SMALL_UP)
    side = (VIS_W - _inset_w(VIS_W, 2 * rh)) / 2
    row_notes = p.get("notes")
    cap = VIS_W - 3.6
    if row_notes:
        # every row noted: the widest label keeps one line and the notes wrap in what is left
        bf, _ = font(BODY_FONT, True, T_DIAG_UP)
        widest = max(bf.getlength(st) for st in p["states"]) / PX_IN / 0.93
        cap = max(1.5, VIS_W - 0.2 - 0.2 - side - 0.15 - widest - 0.1)
    for i, st in enumerate(p["states"]):
        strong = st == p["highlight"]
        note = row_notes[i] if row_notes else p["highlight_note"] if strong else None
        h = rh
        if note:
            nw = min(nf.getlength(note) / PX_IN / 0.93 + 0.05, cap)
            nx = X + VIS_W - 0.2 - nw
            lw = nx - 0.2 - (X + side + 0.15)
            def fits(h):
                return _cell_fits([st], lw, h, strong, T_DIAG_UP, 0, 0.05) and _cell_fits(
                    [note], nw, h, False, T_DIAG_SMALL_UP, 0, 0.05
                )

            while h < 2 * rh and not fits(h):
                h = round(h + 0.05, 2)
            if not _cell_fits([st], lw, h, strong, T_DIAG_UP, 0, 0.05):
                _miss([st, note], lw, h, T_DIAG_UP, False)
        shp = box(
            s,
            X,
            y,
            VIS_W,
            h,
            st,
            "neutral_strong" if strong else "neutral",
            bold=strong,
            align=PP_ALIGN.LEFT,
            measure=not note,
            size=T_DIAG_UP,
        )
        if note:
            shp.text_frame.margin_right = Inches(X + VIS_W - side - (nx - 0.2))
            text(
                s,
                nx,
                y,
                nw,
                h,
                [
                    [
                        (
                            note,
                            {
                                "size": T_DIAG_SMALL_UP,
                                "color": WHITE if strong else NEUTRAL,
                            },
                        )
                    ]
                ],
                align=PP_ALIGN.RIGHT,
                anchor=MSO_ANCHOR.MIDDLE,
            )
        y += h + gap
    yb = y - gap + 0.15
    text(
        s,
        X,
        yb,
        VIS_W,
        0.6,
        [[(p["footer"], {"size": T_DIAG_UP, "italic": True, "color": NEUTRAL})]],
    )


def d_reframe_map(s, p, X, Y):
    """before -> after question, then a two-column map from one vocabulary to the other."""
    box(s, X, Y, 3.4, 1.05, p["before"], "ghost")
    line(s, X + 3.4, Y + 0.52, X + 4.1, Y + 0.52)
    box(s, X + 4.1, Y, VIS_W - 4.1, 1.05, p["after"], "neutral_strong", bold=True)
    lw, rw = 4.7, 3.3
    # A header is often a whole sentence; the narrow right column wraps it to two lines. Take
    # the height those lines need from the gap above (down to Y+2.05, clear of the first pair
    # at Y+2.15, so a 3-pair slide is untouched) and drop a point only if two lines still spill.
    hh_y, hh_h = Y + 1.15, 0.9
    lh_pt, _ = _grid_fit([p["left_header"]], lw, hh_h, bold=True, start=T_DIAG)
    text(
        s,
        X,
        hh_y,
        lw,
        hh_h,
        [[(p["left_header"], {"size": lh_pt, "bold": True, "color": NEUTRAL})]],
    )
    rh_pt, _ = _grid_fit([p["right_header"]], rw, hh_h, bold=True, start=T_DIAG)
    text(
        s,
        X + VIS_W - rw,
        hh_y,
        rw,
        hh_h,
        [[(p["right_header"], {"size": rh_pt, "bold": True, "color": NEUTRAL})]],
    )
    # A mapped term wraps in the narrow right column; the row is as tall as three pairs allow
    # above the evidence band, and each cell drops a point (via _grid_fit) before it spills.
    ph, pstep = 1.15, 1.3
    for i, (a, b) in enumerate(p["pairs"]):
        yy = Y + 2.15 + i * pstep
        sa, ta = _grid_fit([a], lw, ph, bold=False)
        box(s, X, yy, lw, ph, a, "neutral", size=sa, tight=ta)
        line(s, X + lw, yy + ph / 2, X + VIS_W - rw, yy + ph / 2)
        sb, tb = _grid_fit([b], rw, ph, bold=False)
        box(s, X + VIS_W - rw, yy, rw, ph, b, "white", size=sb, tight=tb)


# A comparison_matrix on a deck2 `visual` slide (no body, the left half empty) spans the whole
# content width instead of the atom column, with type at header 40 / option + factor labels 32 /
# cells 24pt. These are the START sizes; each group still drops a point (via _grid_fit) before it spills.
WIDE_HEADER_PT, WIDE_LABEL_PT, WIDE_CELL_PT = 40, 32, 24
WIDE_FORMS = frozenset({"comparison_matrix"})
# The lowest a wide form may reach; visual_slide raises it by the caption's measured height.
WIDE_BOTTOM = SLIDE_H_IN - 0.5


def d_comparison_matrix(s, p, X, Y, W=None, bottom=WIDE_BOTTOM):
    """factors down the side, options across the top; each cell reads one option against one factor.
    W (a width) draws the full-width variant: taller rows down to `bottom`, WIDE_* type sizes."""
    wide = W is not None
    W = W if wide else VIS_W
    head_h = 0.85 if wide else 0.5
    text(
        s,
        X,
        Y,
        W,
        head_h,
        [
            [
                (
                    p["header"],
                    {
                        "size": WIDE_HEADER_PT if wide else T_DIAG,
                        "bold": True,
                        "color": NEUTRAL,
                    },
                )
            ]
        ],
    )
    options, rows = p["options"], p["rows"]
    ncol = len(options) + 1  # a label column, then one per option
    nrow = len(rows) + 1  # a header row, then one per factor
    # The column path keeps the literal Y + 0.7: (Y + 0.5) + 0.2 is a different float and
    # Inches() truncation then drops every row 1 EMU, which pptx_same.py would flag.
    top = Y + (head_h + 0.2 if wide else 0.7)
    colw = W / ncol
    if wide:
        rowh = min(1.75, (bottom - top) / nrow)
    else:
        rowh = min(0.9, (5.0 - 0.7) / nrow)  # cap so few rows are not stretched
    gap = 0.06
    cell_pt = WIDE_CELL_PT if wide else T_DIAG_SMALL
    label_start = WIDE_LABEL_PT if wide else T_DIAG_SMALL
    # Six options x three factors leave cells 1.2in wide: at the default size with box margins
    # every cell overflowed (12pt and zero margins fit). So each
    # of the three cell groups takes the largest size at which all of its cells fit, and drops
    # its margins before it drops a point.
    body_pt, body_tight = _grid_fit(
        [c for row in rows for c in row[1 : len(options) + 1]],
        _inset_w(colw - gap, rowh - gap),
        rowh - gap,
        False,
        start=cell_pt,
    )
    head_pt, head_tight = _grid_fit(
        options, _inset_w(colw - gap, rowh - gap), rowh - gap, True, start=label_start
    )
    label_pt, label_tight = _grid_fit(
        [r[0] for r in rows if r],
        _inset_w(colw - gap, rowh - gap),
        rowh - gap,
        True,
        start=label_start,
    )
    for j, opt in enumerate(options):
        # Options across the top are the distinct alternatives being compared: cycle a hue
        # across the column headers so each option reads as its own. Body
        # cells and the factor-label column stay slate -- they are not the alternatives.
        box(
            s,
            X + (j + 1) * colw,
            top,
            colw - gap,
            rowh - gap,
            opt,
            f"{HUE_ORDER[j % len(HUE_ORDER)]}_strong",
            size=head_pt,
            bold=True,
            tight=head_tight,
        )
    for i, row in enumerate(rows):
        yy = top + (i + 1) * rowh
        label = row[0] if row else ""
        box(
            s,
            X,
            yy,
            colw - gap,
            rowh - gap,
            label,
            "neutral",
            size=label_pt,
            bold=True,
            align=PP_ALIGN.LEFT,
            tight=label_tight,
        )
        for j in range(len(options)):
            # An uneven row draws blanks past its last cell rather than indexing off the end.
            cell = row[j + 1] if j + 1 < len(row) else ""
            box(
                s,
                X + (j + 1) * colw,
                yy,
                colw - gap,
                rowh - gap,
                cell,
                "white",
                size=body_pt,
                tight=body_tight,
            )


def d_venn(s, p, X, Y):
    """two sets as overlapping fields; the middle box is what belongs to both."""
    text(
        s,
        X,
        Y,
        VIS_W,
        0.5,
        [[(p["header"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    top, h = Y + 0.95, 3.7
    w = VIS_W * 0.62  # each set > half the width, so they overlap in the middle
    box(s, X, top, w, h, "", "panel_neutral")
    box(s, X + VIS_W - w, top, w, h, "", "panel_red")
    lab_w = w * 0.45
    text(
        s,
        X + 0.35,
        top + h / 2 - 0.6,
        lab_w,
        1.2,
        [[(p["left"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
        anchor=MSO_ANCHOR.MIDDLE,
    )
    text(
        s,
        X + VIS_W - lab_w - 0.35,
        top + h / 2 - 0.6,
        lab_w,
        1.2,
        [[(p["right"], {"size": T_DIAG, "bold": True, "color": RED})]],
        align=PP_ALIGN.RIGHT,
        anchor=MSO_ANCHOR.MIDDLE,
    )
    ox = X + VIS_W - w  # the overlap runs from the right set's left edge
    ow = 2 * w - VIS_W  # to the left set's right edge
    box(
        s,
        ox,
        top + h / 2 - 0.75,
        ow,
        1.5,
        p["overlap"],
        "neutral_strong",
        size=T_DIAG_SMALL,
        bold=True,
    )


def d_hierarchical_layers(s, p, X, Y):
    """a ranked stack, apex on top; each layer governs the one below, so the order is the meaning."""
    text(
        s,
        X,
        Y,
        VIS_W,
        0.5,
        [[(p["header"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    layers = p["layers"]
    n = len(layers)
    top, avail, gap = Y + 0.85, 4.15, 0.14
    rowh = (avail - (n - 1) * gap) / n if n > 1 else avail
    stack_w = VIS_W - 2.2  # leave a lane on the right for the ranking arrow
    min_frac = 0.55  # taper: apex narrowest (i=0), base widest (i=n-1)
    for i, lyr in enumerate(layers):
        frac = min_frac + (1 - min_frac) * (i / (n - 1)) if n > 1 else 1.0
        lw = stack_w * frac
        box(
            s,
            X + (stack_w - lw) / 2,
            top + i * (rowh + gap),
            lw,
            rowh,
            lyr,
            "neutral_strong" if i == 0 else "neutral",
            size=T_DIAG_SMALL,
            bold=(i == 0),
        )
    ax = X + stack_w + 0.5
    line(s, ax, top + avail, ax, top, color=NEUTRAL)  # points up toward the apex
    text(
        s,
        ax + 0.25,
        top,
        VIS_W - stack_w - 0.75,
        avail,
        [[(p["direction"], {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL})]],
        anchor=MSO_ANCHOR.MIDDLE,
    )


def d_tree_branching(s, p, X, Y):
    """a parent fans to children, each child down to its own grandchildren; depth is the meaning."""
    root, branches = p["root"], p["branches"]
    n = len(branches)
    rw = min(4.0, VIS_W * 0.5)
    root_cx = X + VIS_W / 2
    box(s, X + (VIS_W - rw) / 2, Y, rw, 0.9, root, "neutral_strong", bold=True)
    colw = VIS_W / n  # a column per branch, so an uneven fan never overlaps
    cw = min(colw - 0.25, 2.6)
    child_y, ch = Y + 1.8, 0.8
    gy, gh, ggap = child_y + 1.0, 0.62, 0.12
    # Child and grandchild cells are narrow lanes off the fan; a long child label drops a point
    # and a grandchild that would break mid-word drops one too (via _grid_fit, never widening).
    kids = [br[0] for br in branches if br]
    grands = [gk for br in branches for gk in br[1:]]
    kid_pt, kid_tight = (
        _grid_fit(kids, _inset_w(cw, ch), ch, bold=False) if kids else (T_DIAG, False)
    )
    g_pt, g_tight = (
        _grid_fit(grands, _inset_w(cw - 0.5, gh), gh, bold=False)
        if grands
        else (T_DIAG_SMALL, False)
    )
    for i, br in enumerate(branches):
        cx = X + i * colw + colw / 2
        cbx = cx - cw / 2
        line(s, root_cx, Y + 0.9, cx, child_y)  # edges first
        # The branches off the root are parallel distinct alternatives (a fan): cycle a hue
        # across them so each branch reads apart. Grandchildren stay slate --
        # within one branch they are that branch's own sequence, not competing options.
        box(
            s,
            cbx,
            child_y,
            cw,
            ch,
            br[0] if br else "",
            HUE_ORDER[i % len(HUE_ORDER)],
            size=kid_pt,
            tight=kid_tight,
        )
        prev_bottom = child_y + ch
        for j, gk in enumerate(br[1:]):
            yy = gy + j * (gh + ggap)
            line(s, cx, prev_bottom, cx, yy)
            box(s, cbx + 0.25, yy, cw - 0.5, gh, gk, "white", size=g_pt, tight=g_tight)
            prev_bottom = yy + gh


def _norm_rung(txt):
    return re.sub(r"^(a|an|the)\s+", "", txt.strip().lower())


def d_self_locate_ladder(s, p, X, Y):
    """a question over an ordered rung ladder, the bottom band the room is expected to bunch
    in, and one rung circled -- its label, the note it moved and the climb it opens alongside."""
    text(
        s,
        X,
        Y,
        VIS_W,
        0.55,
        [[(p["question"], {"size": T_DIAG_UP, "bold": True, "color": NEUTRAL})]],
    )
    rungs = p["rungs"]
    n = len(rungs)
    rung_l, rung_w = X + 2.3, 4.3
    rung_r = rung_l + rung_w
    top_y, band, gap = Y + 0.8, 3.65, 0.14
    rh = min(0.55, (band - (n - 1) * gap) / n) if n else band
    step = (band - rh) / (n - 1) if n > 1 else 0.0
    ys = [top_y + (band - rh) - i * step for i in range(n)]  # i=0 is the bottom rung
    cnorm = _norm_rung(p["circled"])
    circ = next(
        (
            i
            for i, r in enumerate(rungs)
            if cnorm
            and (_norm_rung(r).startswith(cnorm) or cnorm.startswith(_norm_rung(r)))
        ),
        None,
    )
    bunch = min(3, n)  # the bottom band the room is expected to bunch in
    cy = chip_w = 0.0
    # Edges before nodes (render.py routing rule): rails, bunch bracket and the chip lead are
    # laid first, so each rung's fill covers the line-ends that meet it.
    rail_l, rail_r = rung_l + 0.2, rung_r - 0.2
    line(s, rail_l, top_y - 0.1, rail_l, top_y + band + 0.1, color=NEUTRAL, head=False)
    line(s, rail_r, top_y - 0.1, rail_r, top_y + band + 0.1, color=NEUTRAL, head=False)
    bx = rung_l - 0.25
    b_top, b_bot = ys[bunch - 1], ys[0] + rh
    line(s, bx + 0.12, b_top, bx, b_top, color=NEUTRAL, head=False)
    line(s, bx, b_top, bx, b_bot, color=NEUTRAL, head=False)
    line(s, bx, b_bot, bx + 0.12, b_bot, color=NEUTRAL, head=False)
    if circ is not None:
        cy = ys[circ] + rh / 2
        chip_w = min(
            max(0.3 + 0.12 * len(p["circled"]), 0.9), X + VIS_W - rung_r - 0.35
        )
        line(s, rung_r, cy, rung_r + 0.35, cy, color=GREEN)  # chip lead, covered below
    for i, r in enumerate(rungs):
        box(
            s,
            rung_l,
            ys[i],
            rung_w,
            rh,
            r,
            "neutral_strong" if i == circ else "neutral",
            size=T_DIAG_SMALL_UP,
            bold=(i == circ),
        )
    if circ is not None:
        oval = s.shapes.add_shape(
            MSO_SHAPE.OVAL,
            Inches(rung_l - 0.13),
            Inches(ys[circ] - 0.1),
            Inches(rung_w + 0.26),
            Inches(rh + 0.2),
        )
        _nostyle(oval)
        oval.fill.background()
        oval.line.color.rgb = GREEN
        oval.line.width = Pt(3)
        # The circled-rung chip is one word in a narrow lane: fit it (0-margin, then a point
        # down) rather than break it mid-word.
        csize, ctight = _grid_fit(
            [p["circled"]], chip_w, 0.5, bold=True, start=T_DIAG_SMALL_UP
        )
        box(
            s,
            rung_r + 0.35,
            cy - 0.25,
            chip_w,
            0.5,
            p["circled"],
            "green_strong",
            size=csize,
            bold=True,
            tight=ctight,
        )
    text(
        s,
        X,
        b_top,
        2.0,
        b_bot - b_top,
        [[(p["expected"], {"size": T_DIAG_SMALL_UP, "italic": True, "color": NEUTRAL})]],
        anchor=MSO_ANCHOR.MIDDLE,
    )
    text(
        s,
        X,
        top_y + band + 0.2,
        VIS_W,
        0.9,
        [
            [(p["moved"], {"size": T_DIAG_SMALL_UP, "bold": True, "color": NEUTRAL})],
            [(p["climb"], {"size": T_DIAG_SMALL_UP, "italic": True, "color": NEUTRAL})],
        ],
        space_after=4,
    )


def d_big_stat(s, p, X, Y):
    """one figure set large, what it counts, and the file it was read from.

    The figure is the slide's whole visual. Nothing is added beside it: the genre's own
    rule -- no accent stripe, no underline, no decorative bar -- and the reason the value
    can be set this big without competing with anything.
    """
    if p["value"] == UNKNOWN:
        # The atom marks the figure never measured: the hero band holds a dashed ghost
        # carrying the mark itself, so the room reads "not counted", never a number.
        box(
            s,
            X + VIS_W / 2 - 1.2,
            Y + 0.15,
            2.4,
            1.8,
            UNKNOWN,
            "ghost",
            size=72,
            bold=True,
        )
    else:
        # The figure is often a short phrase, not a numeral; set as large as the 8.8x1.8 hero
        # band allows (measured in the title face, dropping from 96pt) rather than spilling it.
        val_pt, _ = _grid_fit(
            [p["value"]], VIS_W, 1.8, bold=True, start=96, face=TITLE_FONT
        )
        text(
            s,
            X,
            Y + 0.15,
            VIS_W,
            1.8,
            [[(p["value"], {"size": val_pt, "bold": True, "face": TITLE_FONT})]],
            align=PP_ALIGN.CENTER,
            anchor=MSO_ANCHOR.MIDDLE,
        )
    text(
        s,
        X,
        Y + 2.0,
        VIS_W,
        0.6,
        [[(p["caption"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
        align=PP_ALIGN.CENTER,
    )
    # The context boxes share the band between the caption (Y+2.85) and the source line (Y+5.0):
    # at a fixed 0.78in a third box ran 0.51in past Y+5.0 and drew over the source line
    # (deck.pptx slides 49 + 55). Shrink the box height, never the source line's place, so up
    # to two boxes keep 0.78in and any count stays inside the band.
    gap = 0.16
    n = len(p["context"])
    ch = min(0.78, (5.0 - 2.85 - (n - 1) * gap) / n) if n else 0.78
    for i, ln in enumerate(p["context"]):
        box(s, X, Y + 2.85 + i * (ch + gap), VIS_W, ch, ln, "white", size=T_DIAG_SMALL)
    text(
        s,
        X,
        Y + 5.0,
        VIS_W,
        0.5,
        [[(p["source"], {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL})]],
        align=PP_ALIGN.CENTER,
    )


def d_callout(s, p, X, Y):
    """the one line to carry out of the room, and the lines that hold it up."""
    # The tag is a whole clause in a fixed 3.2x0.68 pill: drop it a point (never widen) so it
    # holds its two lines rather than spilling.
    tag_pt, tag_tight = _grid_fit([p["tag"]], 3.2, 0.68, bold=True, start=T_DIAG_SMALL)
    box(
        s,
        X,
        Y + 0.45,
        3.2,
        0.68,
        p["tag"],
        "neutral_strong",
        size=tag_pt,
        bold=True,
        tight=tag_tight,
    )
    box(s, X, Y + 1.4, VIS_W, 2.0, p["line"], "panel_neutral", size=T_BODY, bold=True)
    sh, gap = 0.75, 0.15
    for i, ln in enumerate(p["supports"]):
        box(s, X, Y + 3.6 + i * (sh + gap), VIS_W, sh, ln, "white", size=T_DIAG_SMALL)


def d_ranked_bars(s, p, X, Y):
    """labelled quantities, each bar drawn from the figure it prints.

    The bar length is the value's own number, scaled to the largest in the set -- never an
    eyeballed length, and never a bar for a value that carries no number (`forms.py` refuses
    that as a hole). There is no axis, no tick and no gridline: the figure is printed on the
    bar, so a scale would be a second, weaker statement of the same thing.
    """
    text(
        s,
        X,
        Y + 0.1,
        VIS_W,
        0.5,
        [[(p["header"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    rows = p["rows"]
    mags = [magnitude(v) or 0.0 for _, v in rows]
    top = max(mags) or 1.0
    lw, gx = 3.0, 0.25
    track = VIS_W - lw - gx
    rh, step, y0 = (
        0.78,
        0.92,
        Y + 0.85,
    )  # row tall enough for a 2-line figure beside the bar
    for i, (label, value) in enumerate(rows):
        yy = y0 + i * step
        text(
            s,
            X,
            yy,
            lw,
            rh,
            [[(label, {"size": T_DIAG_SMALL})]],
            anchor=MSO_ANCHOR.MIDDLE,
        )
        w = max(0.5, track * (mags[i] / top))
        bar = box(s, X + lw + gx, yy, w, rh, "", "neutral_strong")
        rest = track - w
        if rest >= 1.3:
            # Room beside the bar: the figure sits in the white, where it cannot be clipped
            # by its own bar's length.
            text(
                s,
                X + lw + gx + w + 0.12,
                yy,
                rest - 0.12,
                rh,
                [[(value, {"size": T_DIAG_SMALL, "bold": True})]],
                anchor=MSO_ANCHOR.MIDDLE,
            )
        else:
            # A near-full bar has no white left, so the figure goes inside it, right-aligned
            # in white -- the one place left on the row that is still the bar's own width.
            tf = bar.text_frame
            tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
            r = tf.paragraphs[0].add_run()
            r.text = value
            _font(r, T_DIAG_SMALL, bold=True, color=WHITE)
    yb = y0 + len(rows) * step + 0.1
    text(
        s,
        X,
        yb,
        VIS_W,
        0.6,
        [[(p["note"], {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL})]],
    )


def d_steps_rail(s, p, X, Y):
    """an ordered procedure, then the thing it produces.

    The ordinals are the renderer's, not the atom's: a step's position in a list it already
    declared is not a claim, which is why the audit (which reads the authored params) never
    sees them.

    One whiteboard column: the rail spans col_w_in(1) between the PADL margins;
    the outcome label is a chip beside the closing edge.
    """
    x0, w = col_x_in(X, 0, 1), col_w_in(1)
    text(
        s,
        x0,
        Y + 0.1,
        w,
        0.5,
        [[(p["header"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    steps = p["steps"]
    n = len(steps)
    band, y0, air = 3.2, Y + 0.8, 0.1
    # Spaced from the rail's own length, never a fixed array (see d_loop_split): a
    # six-step rail and a three-step rail both fill the same band; past four steps the
    # box shrinks so each keeps `air` above the next instead of overlapping it.
    sh = min(0.72, (band - air * (n - 1)) / n)
    gap = (band - sh) / (n - 1) if n > 1 else 0.0
    for i, st in enumerate(steps):
        yy = y0 + i * gap
        box(
            s,
            x0,
            yy,
            w,
            sh,
            f"{i + 1}   {st}",
            "neutral",
            size=T_DIAG_SMALL,
            align=PP_ALIGN.LEFT,
            name=f"node:steps_rail:{i}:c0of1",
            line_pt=NODE_PT,
        )
        if i < n - 1:
            edge(
                s,
                x0 + 0.55,
                yy + sh,
                x0 + 0.55,
                yy + gap,
                name=f"edge:steps_rail:{i}:{i + 1}",
            )
    edge(
        s,
        x0 + 0.55,
        y0 + band,
        x0 + 0.55,
        Y + 4.7,
        color=GREEN,
        name=f"edge:steps_rail:{n - 1}:{n}",
    )
    chip(s, x0 + w / 2, Y + 4.35, p["outcome_label"], w - 1.5, color=GREEN)
    box(
        s,
        x0,
        Y + 4.7,
        w,
        0.85,
        p["outcome"],
        "green_strong",
        bold=True,
        name=f"node:steps_rail:{n}:c0of1",
        line_pt=NODE_PT,
    )


def d_looks_like_is(s, p, X, Y):
    """one subject resolving: what it looks like (a ghost) vs what it actually is, who sets
    it, its scope. Edges drawn before the node boxes, whose fills cover the line-ends."""
    cx = X + VIS_W / 2
    box(
        s,
        X + (VIS_W - 4.6) / 2,
        Y + 0.15,
        4.6,
        0.95,
        p["subject"],
        "neutral_strong",
        bold=True,
    )
    lw, rw, ny, nh = 4.1, 4.1, Y + 2.35, 1.3
    lx, rx = X, X + VIS_W - rw
    lcx, rcx = lx + lw / 2, rx + rw / 2
    line(s, cx, Y + 1.1, lcx, ny, color=NEUTRAL)  # edges first
    line(s, cx, Y + 1.1, rcx, ny, color=GREEN)

    def chip(mx, label):  # white box sized to the label, covering the edge midpoint
        w = 0.16 * len(label) + 0.36
        box(
            s,
            mx - w / 2,
            (Y + 1.1 + ny) / 2 - 0.28,
            w,
            0.56,
            [(label, True)],
            "white",
            size=T_DIAG_SMALL,
        )

    chip((cx + lcx) / 2, "looks like")
    chip((cx + rcx) / 2, "actually is")
    box(s, lx, ny, lw, nh, p["looks_like"], "ghost")
    box(s, rx, ny, rw, nh, p["is"], "green_strong", bold=True)
    text(
        s,
        rx,
        ny + nh + 0.1,
        rw,
        0.8,
        [
            [
                ("set by  ", S | {"bold": True, "color": GREEN}),
                (p["set_by"], S | {"color": INK}),
            ]
        ],
        align=PP_ALIGN.CENTER,
    )
    text(
        s,
        X,
        ny + nh + 1.05,
        VIS_W,
        0.7,
        [[(p["scope"], {"size": T_DIAG, "italic": True, "color": NEUTRAL})]],
        align=PP_ALIGN.CENTER,
    )


def d_timeline(s, p, X, Y):
    """dated points or era spans on one horizontal date axis; time runs left to right.

    Two shapes share the axis. If the atom names an `early` and a `later` marker, they are
    drawn as two labelled first-commits, early left of later -- the only claim is the order,
    never a coordinate. Otherwise a stack of schematic era bars sits in lanes, the `estimated`
    one drawn lighter (a dashed ghost), the rest solid. The positions and the bar count are
    illustrative: the atom names an ordering and a lighter-for-estimated rule, so nothing
    here asserts a measured date. `axis` is the one key both shapes carry (see forms.REQUIRES).
    """
    text(
        s,
        X,
        Y,
        VIS_W,
        0.5,
        [[(p["axis"], {"size": T_DIAG_UP, "bold": True, "color": NEUTRAL})]],
    )
    ax_l, ax_r = X + 0.4, X + VIS_W - 0.4
    span = ax_r - ax_l
    if p.get("early") or p.get("later"):
        # two dated markers, early above the axis at the left, later below it at the right
        if p.get("before"):
            text(
                s,
                X,
                Y + 0.55,
                VIS_W,
                0.85,
                [
                    [
                        (
                            p["before"],
                            {"size": T_DIAG_SMALL_UP, "italic": True, "color": NEUTRAL},
                        )
                    ]
                ],
            )
        ax_y = Y + 3.4
        line(s, ax_l, ax_y, ax_r, ax_y, color=NEUTRAL, width=2.25)  # arrow -> time
        bw, bh = 4.2, 1.5
        for key, frac, hue, above in (
            ("early", 0.25, "amber", True),
            ("later", 0.72, "teal", False),
        ):
            lbl = p.get(key)
            if not lbl:
                continue
            mx = ax_l + span * frac
            line(
                s,
                mx,
                ax_y - 0.18,
                mx,
                ax_y + 0.18,
                color=ACCENT[hue],
                width=2.5,
                head=False,
            )
            bx = min(max(mx - bw / 2, X), X + VIS_W - bw)
            by = ax_y - 0.5 - bh if above else ax_y + 0.5
            box(s, bx, by, bw, bh, lbl, hue, size=T_DIAG_SMALL_UP)
            line(
                s,
                mx,
                ax_y - (0.5 if above else 0.0),
                mx,
                by + (bh if above else 0.0),
                color=ACCENT[hue],
                width=1.5,
                head=False,
            )
    else:
        # a stack of overlapping era bars in lanes, one drawn lighter as estimated
        lab_w = 0.0  # left gutter for lane names; only the measured shape draws them
        rows = p.get("spans")
        if rows:
            # MEASURED lanes: each row is [tool, first vouched date, last vouched date,
            # estimated], one lane per era in start order, x scaled onto the shared date
            # axis. The drawer stays a pure drawing layer: it reads no store.
            from datetime import date as _date

            lo = _date.fromisoformat(min(r[1] for r in rows)).toordinal()
            full = max(_date.fromisoformat(max(r[2] for r in rows)).toordinal() - lo, 1)
            # the tool names are drawn, so they take a left gutter and the `lanes` caption
            # is redundant -- dropping it is what buys seven lanes the height to stay
            # inside CONTENT_BOTTOM.
            lab_w = 2.4
            ax_l = X + lab_w + 0.2
            span = ax_r - ax_l
            lanes = [
                (
                    (_date.fromisoformat(r[1]).toordinal() - lo) / full,
                    (_date.fromisoformat(r[2]).toordinal() - lo) / full,
                    r[0],
                    bool(r[3]),
                )
                for r in rows
            ]
            top, gap = Y + 0.65, 0.07
            laneh = min(0.72, 3.2 / len(lanes) - gap)
        else:
            if p.get("lanes"):
                text(
                    s,
                    X,
                    Y + 0.55,
                    VIS_W,
                    0.5,
                    [
                        [
                            (
                                p["lanes"],
                                {
                                    "size": T_DIAG_SMALL_UP,
                                    "italic": True,
                                    "color": NEUTRAL,
                                },
                            )
                        ]
                    ],
                )
            # illustrative offsets: bars start and end at different points on the axis so
            # they overlap the way eras do; lane 0 is the estimated one.
            lanes = [
                (a, b, "", i == 0)
                for i, (a, b) in enumerate(((0.0, 0.45), (0.3, 0.78), (0.55, 1.0)))
            ]
            top, laneh, gap = Y + 1.15, 0.72, 0.14
        ax_y = top + len(lanes) * (laneh + gap) + 0.05
        line(s, ax_l, ax_y, ax_r, ax_y, color=NEUTRAL, width=2.25)  # arrow -> time
        for i, (a, b, lane_label, est) in enumerate(lanes):
            yy = top + i * (laneh + gap)
            # a span of a few days would otherwise round to an invisible bar; the floor is
            # applied INSIDE the axis, so a row starting on the last date widens leftward
            # rather than off the right edge of the visual box.
            bx = min(ax_l + span * a, ax_r - 0.12)
            bwid = max(min(span * (b - a), ax_r - bx), 0.12)
            if lane_label:
                text(
                    s,
                    X,
                    yy,
                    lab_w,
                    laneh,
                    [[(lane_label, {"size": T_DIAG_SMALL_UP, "color": NEUTRAL})]],
                    anchor=MSO_ANCHOR.MIDDLE,
                )
            if est:
                box(
                    s,
                    bx,
                    yy,
                    bwid,
                    laneh,
                    "" if lane_label else p.get("estimated", ""),
                    "ghost",
                    size=T_DIAG_SMALL_UP,
                )
                if p.get("estimated_note"):
                    text(
                        s,
                        bx + bwid + 0.2,
                        yy,
                        ax_r - (bx + bwid) - 0.2,
                        laneh,
                        [
                            [
                                (
                                    p["estimated_note"],
                                    {
                                        "size": T_DIAG_SMALL_UP,
                                        "italic": True,
                                        "color": NEUTRAL,
                                    },
                                )
                            ]
                        ],
                        anchor=MSO_ANCHOR.MIDDLE,
                    )
            else:
                box(s, bx, yy, bwid, laneh, "", HUE_ORDER[i % len(HUE_ORDER)])
        cap_y = ax_y + 0.2
        for key in ("span_rule", "negative"):
            if p.get(key):
                text(
                    s,
                    X,
                    cap_y,
                    VIS_W,
                    0.7,
                    [
                        [
                            (
                                p[key],
                                {
                                    "size": T_DIAG_SMALL_UP,
                                    "italic": True,
                                    "color": NEUTRAL,
                                },
                            )
                        ]
                    ],
                )
                cap_y += 0.75


def d_budget_gauge(s, p, X, Y):
    """a statusline bar filling toward a limit, the trigger point flagged, and what the
    reader is to take from it printed beneath.

    The fill fraction is schematic -- the atom names a limit and a trigger event, never a
    percentage -- so the bar asserts 'approaching the cliff', not a measured level. The
    limit is a hard edge on the right; the trigger is flagged where the fill currently ends.
    """
    text(
        s,
        X,
        Y + 0.1,
        VIS_W,
        0.6,
        [[(p["bar"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    gx, gw = X + 0.3, VIS_W - 0.6
    gy, gh, frac = Y + 1.9, 1.2, 0.72
    box(s, gx, gy, gw, gh, "", "panel_neutral")  # the empty track
    box(s, gx, gy, gw * frac, gh, "", "amber_strong")  # fill toward the limit
    # the limit: a hard red edge on the right, labelled above it -- or, where the atom never
    # measured it, a dashed edge and a ghost label carrying the unknown mark
    unk = p["limit"] == UNKNOWN
    line(
        s,
        gx + gw,
        gy - 0.25,
        gx + gw,
        gy + gh + 0.25,
        color=NEUTRAL if unk else RED,
        width=3,
        dashed=unk,
        head=False,
    )
    box(s, X + VIS_W - 4.0, Y + 0.9, 4.0, 0.85, p["limit"], "red", size=T_DIAG_SMALL)
    # the trigger: a dashed flag where the fill ends
    tx = gx + gw * frac
    line(s, tx, gy - 0.25, tx, gy + gh, color=INK, width=1.75, dashed=True, head=False)
    tbx = min(max(tx - 2.0, X), X + VIS_W - 4.0)
    box(s, tbx, gy + gh + 0.15, 4.0, 0.9, p["trigger"], "neutral", size=T_DIAG_SMALL)
    text(
        s,
        X,
        Y + 4.2,
        VIS_W,
        1.0,
        [
            [(ln, {"size": T_DIAG_SMALL, "italic": True, "color": INK})]
            for ln in p["reads"]
        ],
        space_after=6,
    )


def d_session_lines(s, p, X, Y):
    """several session series climbing stepwise toward a shared ceiling on one plot.

    The atom names a count of sessions, a staircase shape (ledges and jumps, never a taper)
    and a y-axis read as each session's context re-read as a SHARE OF ITS OWN PEAK -- so
    every series ends at the top edge on its last turn, and nothing here asserts a coordinate.
    The step levels are illustrative: they encode only the ordering the atom states
    (non-decreasing, peaking last), never a measured percentage. Three series, because the
    atom's own words say three.
    """
    text(
        s,
        X,
        Y + 0.1,
        VIS_W,
        0.5,
        [[(p["header"], {"size": T_DIAG, "bold": True, "color": NEUTRAL})]],
    )
    text(
        s,
        X,
        Y + 0.62,
        VIS_W,
        0.4,
        [[(p["lines"], {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL})]],
    )
    # plot frame: y is the share axis (0 at the foot, each session's own peak at the top),
    # x is turns running left to right. The ceiling is a dashed edge the climbs reach.
    px, py = X + 0.35, Y + 1.2
    pw, ph = VIS_W - 0.7, 2.55
    bottom = py + ph
    line(s, px, py, px, bottom, color=NEUTRAL, width=2.0, head=False)  # y (share)
    line(s, px, bottom, px + pw, bottom, color=NEUTRAL, width=2.25)  # x -> turns
    # the edge: each series' own peak, a dashed ceiling the staircases climb to. Its label
    # is derived from the atom's `axis` wording (the phrase after "share of", else the whole
    # read) -- never hardcoded prose, so the words audit sees every word drawn on this plot.
    line(s, px, py, px + pw, py, color=INK, width=1.5, dashed=True, head=False)
    ceiling = p["axis"].split(" share of ", 1)[-1]
    text(
        s,
        px + pw - 3.4,
        py - 0.42,
        3.4,
        0.4,
        [[(ceiling, {"size": T_DIAG_SMALL, "italic": True, "color": INK})]],
        align=PP_ALIGN.RIGHT,
    )
    # Illustrative, non-decreasing step levels per session, each ending at 1.0 (its own peak
    # on its last turn). Different lengths -> the shared turn axis; the last level is always
    # the ceiling. No value is a measured share.
    N_MAX = 8
    sessions = (
        [0.12, 0.12, 0.40, 0.40, 0.68, 1.00],
        [0.20, 0.20, 0.55, 0.80, 1.00],
        [0.10, 0.30, 0.30, 0.30, 0.55, 0.70, 0.70, 1.00],
    )
    for i, levels in enumerate(sessions):
        hue = HUE_ORDER[i % len(HUE_ORDER)]

        def xt(t):
            return px + pw * (t / (N_MAX - 1))

        def yl(lv):
            return bottom - lv * (ph - 0.08)

        pts = []
        for t, lv in enumerate(levels):
            pts.append((xt(t), yl(lv)))
            if t + 1 < len(levels):
                pts.append((xt(t + 1), yl(lv)))  # ledge, then next point jumps
        polyline(s, pts, color=ACCENT[hue], width=2.5)
    # captions: the y-axis meaning, the shape rule, and the no-decline negative.
    text(
        s,
        X,
        bottom + 0.25,
        VIS_W,
        1.6,
        [
            [(p["axis"], {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL})],
            [(p["shape"], {"size": T_DIAG_SMALL, "italic": True, "color": INK})],
            [(p["negative"], {"size": T_DIAG_SMALL, "italic": True, "color": INK})],
        ],
        space_after=6,
    )


FORMS = {
    "big_stat": d_big_stat,
    "callout": d_callout,
    "ranked_bars": d_ranked_bars,
    "steps_rail": d_steps_rail,
    "fan": d_fan,
    "loop_split": d_loop_split,
    "two_paths": d_two_paths,
    "flow_verdict": d_flow_verdict,
    "state_rows": d_state_rows,
    "reframe_map": d_reframe_map,
    "comparison_matrix": d_comparison_matrix,
    "venn": d_venn,
    "hierarchical_layers": d_hierarchical_layers,
    "self_locate_ladder": d_self_locate_ladder,
    "tree_branching": d_tree_branching,
    "looks_like_is": d_looks_like_is,
    "timeline": d_timeline,
    "budget_gauge": d_budget_gauge,
    "session_lines": d_session_lines,
}

# A spec builder decides what is a hole from `forms.DRAWABLE` without importing this
# module (it may lack python-pptx). A drawer added here and not named there would be
# refused as undrawable; a name there with no drawer here would reach `FORMS[...]`.
assert set(FORMS) == set(DRAWABLE), (
    f"FORMS and forms.DRAWABLE disagree: {set(FORMS) ^ set(DRAWABLE)}"
)

# Reverse map for the receipt: the name is recovered from the drawer FUNCTION that ran,
# so the receipt records the dispatch that happened, never a restated spec field.
DRAWER_NAME = {fn: name for name, fn in FORMS.items()}

# Derived from each form's own body, never a restated list: a param renamed in the
# drawing code renames here too, so `render.py --forms` cannot go stale against the drawers.
PARAM = re.compile(r"""p(?:\[|\.get\()["']([a-z_]+)["']""")


def vocabulary():
    """{form name: sorted param keys it reads} for every drawable form."""
    return {
        name: sorted(set(PARAM.findall(inspect.getsource(fn))))
        for name, fn in sorted(FORMS.items())
    }


# ---------- evidence ----------
MD_TOKEN = re.compile(r"(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))")
DATE = re.compile(r"^(\[[^\]]+\])(.*)$", re.S)


def evidence_runs(ev, mode):
    base = {"size": T_EVID, "bold": True, "color": INK}
    m = DATE.match(ev)
    date, rest = (m.group(1), m.group(2)) if m else ("", ev)
    runs = [(date, base | {"color": NEUTRAL})] if date else []
    if mode == "literal":
        return runs + [(rest, base)]
    for part in MD_TOKEN.split(rest):
        if not part:
            continue
        if part.startswith("**"):
            runs.append((part[2:-2], base | {"italic": True}))
        elif part.startswith("[") and "](" in part:
            label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", part).groups()
            runs.append((label, base | {"link": url, "color": NEUTRAL}))
        else:
            runs.append((part, base))
    return runs


# ---------- slides ----------
def notes(slide, lines):
    if lines:
        slide.notes_slide.notes_text_frame.text = "\n".join(lines)


def divider(prs, e, idx=0):
    """A section break: full-bleed in a section hue, the title reversed to white (no minutes).
    The hue cycles hue_order by the divider's position in the deck (idx), so consecutive
    sections never repeat. Atom slides keep ink-on-white -- only the divider carries a band."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0),
        Inches(0),
        Inches(SLIDE_W_IN),
        Inches(SLIDE_H_IN),
    )
    _nostyle(bg)
    bg.fill.solid()
    bg.fill.fore_color.rgb = ACCENT[HUE_ORDER[idx % len(HUE_ORDER)]]
    bg.line.fill.background()
    text(
        s,
        M + 0.6,
        3.9,
        SLIDE_W_IN - 2 * M - 1.2,
        1.6,
        [
            [
                (
                    e["title"],
                    {"size": 60, "bold": True, "face": TITLE_FONT, "color": WHITE},
                )
            ]
        ],
        anchor=MSO_ANCHOR.BOTTOM,
    )
    if e.get("topic"):  # the slot's plain topic, a kicker above the title
        text(
            s,
            M + 0.6,
            3.0,
            SLIDE_W_IN - 2 * M - 1.2,
            0.8,
            [[(e["topic"], {"size": T_BODY, "bold": True, "color": WHITE})]],
            anchor=MSO_ANCHOR.BOTTOM,
        ).name = "divider:topic"
    if e.get("line"):  # v2's one-line slot claim
        text(
            s,
            M + 0.6,
            6.7,
            SLIDE_W_IN - 2 * M - 1.2,
            1.4,
            [[(e["line"], {"size": T_BODY, "color": WHITE})]],
        ).name = "divider:line"
    notes(s, e.get("notes"))


def cover(prs, e):
    """The talk's title, date and room on the first hue, full-bleed like a divider."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0),
        Inches(0),
        Inches(SLIDE_W_IN),
        Inches(SLIDE_H_IN),
    )
    _nostyle(bg)
    bg.fill.solid()
    bg.fill.fore_color.rgb = ACCENT[HUE_ORDER[0]]
    bg.line.fill.background()
    title = e["title"] or "title owed"
    text(
        s,
        M + 0.6,
        2.9,
        SLIDE_W_IN - 2 * M - 1.2,
        3.0,
        [[(title, {"size": 72, "bold": True, "face": TITLE_FONT, "color": WHITE})]],
        anchor=MSO_ANCHOR.BOTTOM,
    )
    line = " · ".join(e[k] or f"{k} owed" for k in ("date", "room"))
    text(
        s,
        M + 0.6,
        6.2,
        SLIDE_W_IN - 2 * M - 1.2,
        0.9,
        [[(line, {"size": 36, "color": WHITE})]],
    )
    notes(s, e.get("notes"))


def intro(prs, e):
    """The demo deck's opener: title, one-line thesis, a six-chip mini-TOC strip in the six
    section hues, and the build's own foot line. Everything sits above the evidence rule so
    proof.py's bounds and band checks measure it like any other slide."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    text(
        s,
        M,
        1.4,
        SLIDE_W_IN - 2 * M,
        1.6,
        [[(e["title"], {"size": 54, "bold": True, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.BOTTOM,
    )
    text(
        s,
        M,
        3.3,
        SLIDE_W_IN - 2 * M,
        1.1,
        [[(e["thesis"], {"size": T_BODY, "color": NEUTRAL})]],
    )
    chips = e["chips"]
    gap = 0.25
    w = (SLIDE_W_IN - 2 * M - gap * (len(chips) - 1)) / max(len(chips), 1)
    for i, name in enumerate(chips):
        hue = HUE_ORDER[i % len(HUE_ORDER)]
        box(
            s,
            M + i * (w + gap),
            5.2,
            w,
            1.0,
            name,
            style=f"{hue}_strong",
            size=T_DIAG_SMALL,
            bold=True,
        )
    text(
        s,
        M,
        7.3,
        SLIDE_W_IN - 2 * M,
        0.6,
        [[(e["foot"], {"size": T_EVID, "color": NEUTRAL})]],
    )
    notes(s, e.get("notes"))


def _page_title(s, title):
    text(
        s,
        M,
        TITLE_Y,
        SLIDE_W_IN - 2 * M,
        TITLE_H,
        [[(title, {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.MIDDLE,
        fit=False,
    ).name = "chrome:title"


def toc(prs, e):
    """The sections in running order, no minutes: the user selects what fits the time. A row is
    [title] or [topic, _, sublines] (the middle cell is never drawn; a topic row is bold); sub-lines share the row's budget."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _page_title(s, "Running order")
    rows = [(r[0], r[2] if len(r) > 2 else []) for r in e["rows"]]
    sub_share = 0.72  # a sub-line's height as a share of a title line's
    weight = sum(1 + sub_share * len(subs) for _t, subs in rows)
    unit = min(1.0, (CONTENT_BOTTOM + 1.5 - CONTENT_Y) / max(weight, 1))
    title_pt = min(T_BODY, int(unit * 72 / 1.35))  # fit the line inside its box
    y = CONTENT_Y
    for i, (title, subs) in enumerate(rows):
        hue = ACCENT[HUE_ORDER[i % len(HUE_ORDER)]]
        text(
            s,
            M,
            y,
            1.0,
            unit,
            [[(f"{i + 1}", {"size": title_pt, "bold": True, "color": hue})]],
        )
        text(s, M + 1.0, y, 13.0, unit, [[(title, {"size": title_pt, "bold": bool(subs)})]])
        y += unit
        if subs:
            sub_h = sub_share * unit
            sub_pt = min(T_EVID, int(sub_h * 72 / 1.35))
            text(
                s,
                M + 1.6,
                y,
                SLIDE_W_IN - 2 * M - 1.6,
                sub_h * len(subs),
                [[(t, {"size": sub_pt, "color": NEUTRAL})] for t in subs],
            )
            y += sub_h * len(subs)
    notes(s, e.get("notes"))


def summary_row_pt(rows: list) -> list[int]:
    """Per [title, claim] row: T_BODY when it fits one line (bold title, regular claim), else the
    one shared size, floor GRID_MIN_PT, at which every row that wraps at T_BODY fits one line."""
    from proof import PX_IN, font

    iw = (SLIDE_W_IN - 2 * M) * SAFE * PX_IN

    def fits(row, pt):
        title, claim = row
        b, r = font(BODY_FONT, True, pt)[0], font(BODY_FONT, False, pt)[0]
        return b.getlength(f"{title}  ") + r.getlength(claim or "claim owed") <= iw

    wraps = [i for i, row in enumerate(rows) if not fits(row, T_BODY)]
    small = next(
        (pt for pt in range(T_BODY - 1, GRID_MIN_PT, -1) if all(fits(rows[i], pt) for i in wraps)),
        GRID_MIN_PT,
    )
    return [small if i in wraps else T_BODY for i in range(len(rows))]


def summary(prs, e):
    """Each section's central claim, one line, in order; rows that wrap at T_BODY step down
    together (summary_row_pt). An owed claim shows red, never blank."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _page_title(s, "Summary")
    paras = []
    sizes = summary_row_pt(e["rows"])
    for i, (title, claim) in enumerate(e["rows"]):
        hue = ACCENT[HUE_ORDER[i % len(HUE_ORDER)]]
        pt = sizes[i]
        said = (
            (claim, {"size": pt})
            if claim
            else ("claim owed", {"size": pt, "bold": True, "color": RED})
        )
        paras.append([(f"{title}  ", {"size": pt, "bold": True, "color": hue}), said])
    # one frame, so the gap between rows is even whether a row wraps or not
    text(
        s,
        M,
        CONTENT_Y,
        SLIDE_W_IN - 2 * M,
        CONTENT_BOTTOM + 1.5 - CONTENT_Y,
        paras,
        space_after=SUMMARY_GAP_PT,
    )
    notes(s, e.get("notes"))


def todo_slide(prs, e):
    """An atom nobody has authored yet. It keeps the deck's slide count honest and is meant
    to be impossible to miss: a short deck reads as finished, a deck full of these does not."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    text(
        s,
        M,
        TITLE_Y,
        SLIDE_W_IN - 2 * M,
        TITLE_H,
        [[(e["title"], {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.MIDDLE,
        fit=False,
    ).name = "chrome:title"
    box(
        s,
        M,
        CONTENT_Y + 0.6,
        SLIDE_W_IN - 2 * M,
        2.4,
        e.get("hole_lines") or ["no visual authored", e["stem"]],
        "red_strong",
        size=T_BODY,
        bold=True,
    )
    if e.get("reveals", 1) > 1:
        text(
            s,
            M,
            CONTENT_Y + 3.3,
            SLIDE_W_IN - 2 * M,
            0.7,
            [
                [
                    (
                        f"{e['reveals']} build slides when authored",
                        {"size": T_DIAG, "color": NEUTRAL},
                    )
                ]
            ],
        )
    line(
        s, EVID_X, RULE_Y, SLIDE_W_IN - M, RULE_Y, color=NEUTRAL, width=1.5, head=False
    ).name = "chrome:rule"
    # a connective's todo seat has no atom to quote; a kind that owes evidence reds without it
    if kinds.KINDS[e["kind"]].evidence and not e.get("evidence"):
        raise SystemExit(f"{e.get('stem')}: kind {e['kind']!r} owes an evidence line")
    if e.get("evidence"):
        text(
            s,
            EVID_X,
            EVID_Y,
            EVID_W,
            EVID_H,
            [evidence_runs(e["evidence"], e.get("evidence_render", "markdown"))],
            fit=False,
        ).name = "chrome:evidence"
    notes(s, e.get("notes"))


def bridge_slide(prs, e):
    """A bridge or callback: a statement slide — the seat's tag and the turn's one sentence.
    No evidence rule, no footer; the anchors reach the receipt, never the slide face."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    w = SLIDE_W_IN - 2 * M
    text(
        s, M, TITLE_Y, w, 0.6, [[(e["tag"], {"size": T_DIAG, "color": NEUTRAL})]]
    ).name = "chrome:tag"
    paras = [[(e["title"], {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]]
    if e.get("previewed"):
        paras.insert(0, [(f"“{e['previewed']}”", {"size": T_BODY, "color": NEUTRAL})])
    text(
        s,
        M,
        CONTENT_Y,
        w,
        RULE_Y - CONTENT_Y,
        paras,
        anchor=MSO_ANCHOR.MIDDLE,
        space_after=18,
    ).name = "bridge:sentence"
    notes(s, e.get("notes"))


# space_after between body paragraphs; reserved from the box before the fit measures.
BODY_GAP_PT = 30


def _body_h(bodies, h):
    return h - len(bodies) * BODY_GAP_PT / 72


def body_box(top=None):
    """The (x, y, w, h) a slide body is drawn in from `top` (default CONTENT_Y; call after set_tier)."""
    top = CONTENT_Y if top is None else top
    return BODY_X, top + 0.1, BODY_W, CONTENT_BOTTOM - top


def spills_at_floor(bodies, w, h):
    """draw_body's measure at GRID_MIN_PT: True when the body overflows the box even there."""
    return not _cell_fits(
        bodies, w, _body_h(bodies, h), False, GRID_MIN_PT, 0, 0, stacked=True
    )


def draw_body(s, bodies, x, y, w, h):
    """Draw the slide body, autofitting like box(): a composed body runs longer than a
    mechanical one, so shrink-then-wrap to the GRID_MIN_PT floor (via _grid_fit, the same
    stacked wrap box()'s cells take) rather than spill it. Past the floor the text still
    overflows -- proof.py's render-fit gate names it; autofit is not a licence to overflow.
    The inter-paragraph gaps are real height, so they come off the box before the measure."""
    pt, _ = _grid_fit(
        bodies, w, _body_h(bodies, h), bold=False, start=T_BODY, stacked=True
    )
    return text(
        s,
        x,
        y,
        w,
        h,
        [[(b, {"size": pt})] for b in bodies],
        space_after=BODY_GAP_PT,
    )


def atom_slide(prs, e, media):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    text(
        s,
        M,
        TITLE_Y,
        SLIDE_W_IN - 2 * M,
        TITLE_H,
        [[(e["title"], {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.MIDDLE,
        fit=False,
    ).name = "chrome:title"
    assert len(e["body"]) <= 4, e["stem"]
    draw_body(s, e["body"], *body_box())

    v = e["visual"]
    # `kind` is optional and defaults to the only value that draws: an entry may omit it
    # or spell it out, and both are correct. There is no image layout on purpose --
    # no picture is ever shipped to the generator, every visual is drawn from a description
    # -- so an entry that names any OTHER kind is refused.
    if v.get("kind", "diagram") != "diagram":
        raise SystemExit(
            f"{e['stem']}: visual kind {v['kind']!r} — only 'diagram' is drawn"
        )
    if v["form"] not in FORMS:
        # A spec builder marks these as "hole" slides, so reaching here means a hand-made
        # spec — read by an authoring turn, so the message names what IS available: a
        # description needing a form render.py lacks is a request to WRITE that form, not
        # to bend the description into one that fits.
        raise SystemExit(
            f"{e['stem']}: no form {v['form']!r}. Known forms: "
            f"{', '.join(sorted(FORMS))}. Write it, or pick one of those."
        )
    # The receipt's evidence of drawing is taken HERE, at the dispatch: the form name
    # comes off the drawer function actually invoked (DRAWER_NAME), and the shape count
    # brackets that one call, so page chrome (title, body, rule, evidence) never pads a
    # drawer that silently drew nothing.
    fn = FORMS[v["form"]]
    before = len(s.shapes)
    if not e["body"] and v["form"] in WIDE_FORMS:
        # a body-less atom slide spans the content width, as a deck2 `visual` slide does
        # (matrix cells did not fit the atom column);
        # it stops above the evidence rule this slide still draws.
        fn(s, v["params"], M, CONTENT_Y, W=SLIDE_W_IN - 2 * M, bottom=RULE_Y - 0.15)
    else:
        fn(s, v["params"], VIS_X, CONTENT_Y)
    drawn, added = DRAWER_NAME[fn], len(s.shapes) - before

    line(
        s, EVID_X, RULE_Y, SLIDE_W_IN - M, RULE_Y, color=NEUTRAL, width=1.5, head=False
    ).name = "chrome:rule"
    text(
        s,
        EVID_X,
        EVID_Y,
        EVID_W,
        EVID_H,
        [evidence_runs(e["evidence"], e.get("evidence_render", "markdown"))],
        fit=False,
    ).name = "chrome:evidence"
    source = source_footer(s, e)
    session_ctx = context_footer(s, e)
    notes(s, e.get("notes"))
    return drawn, added, source, session_ctx


def source_footer(s, e):
    """The number-provenance line for a store-mapped entry: `source: <store>`, once, in the
    footer. Returns the store name it DREW (the receipt's `source`), None when the entry
    carries no store -- so a footer skipped on a mapped entry is visible to reconcile."""
    store = e.get("source")
    if not store:
        return None
    text(
        s,
        SRC_X,
        SRC_Y,
        SRC_W,
        SRC_H,
        [
            [
                (
                    f"source: {store}",
                    {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL},
                )
            ]
        ],
        align=PP_ALIGN.RIGHT,
    ).name = "chrome:source"
    return store


def context_footer(s, e):
    """The authoring-cost column for a keyed entry: `ctx <N>k * <P>% * <T>/turn`, once, on the
    footer band's left. Returns the text it DREW (the receipt's `session_ctx`), None when the
    entry carries no key -- so a column skipped on a keyed entry is visible to reconcile.

    The text is the spec builder's stamp, drawn verbatim: the figures are resolved at build
    time, so nothing here can round or reword a published
    measurement, and the reconcile compares one string against itself across the two processes."""
    ctx = e.get("session_ctx")
    if not ctx:
        return None
    text(
        s,
        CTX_X,
        CTX_Y,
        CTX_W,
        CTX_H,
        [[(ctx, {"size": T_DIAG_SMALL, "italic": True, "color": NEUTRAL})]],
        align=PP_ALIGN.LEFT,
    ).name = "chrome:context"
    return ctx


def build_slide(prs, e):
    """One reveal of a recorded command run: the beats so far, in monospace, non-zero exit red and
    zero exit green. Same title, evidence and notes on every slide; each only ADDS a reveal,
    nothing is ever removed. No diagram -- a recorded run is not an image."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    text(
        s,
        M,
        TITLE_Y,
        SLIDE_W_IN - 2 * M,
        TITLE_H,
        [[(e["title"], {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.MIDDLE,
        fit=False,
    ).name = "chrome:title"
    paras = []
    for kind, txt in e["beats"]:
        if kind == "say":
            style = {"face": MONO_FONT, "italic": True, "color": NEUTRAL}
        elif kind == "cmd":
            txt = f"$ {txt}"
            style = {"face": MONO_FONT, "bold": True}
        elif kind == "exit":
            txt = f"exit {txt}"
            style = {
                "face": MONO_FONT,
                "bold": True,
                "color": GREEN if txt == "exit 0" else RED,
            }
        else:  # out
            txt = f"    {txt}"
            style = {"face": MONO_FONT, "color": NEUTRAL}
        paras.append([(txt, {"size": T_MONO, **style})])
    # T_MONO, not T_DIAG_SMALL: the last reveal holds every beat of the run (up to 19),
    # and 19 lines at 20pt need 7.8in of the 5.6in box -- a count, not a wording, problem.
    text(
        s,
        BODY_X,
        CONTENT_Y + 0.1,
        SLIDE_W_IN - 2 * M,
        CONTENT_BOTTOM - CONTENT_Y,
        paras,
        space_after=2,
    )
    line(
        s, EVID_X, RULE_Y, SLIDE_W_IN - M, RULE_Y, color=NEUTRAL, width=1.5, head=False
    ).name = "chrome:rule"
    text(
        s,
        EVID_X,
        EVID_Y,
        EVID_W,
        EVID_H,
        [evidence_runs(e["evidence"], e.get("evidence_render", "markdown"))],
        fit=False,
    ).name = "chrome:evidence"
    notes(s, e.get("notes"))


# ---------- deck v2 composed kinds ----------
# The gap between a title and its subtitle, the subtitle frame's slack below its measured lines,
# and how far a subtitle pushes the content start below CONTENT_Y.
SUBTITLE_GAP_IN, SUBTITLE_SLACK_IN, SUBTITLE_BODY_GAP_IN = 0.1, 0.05, 0.3


def content_top(e):
    """The y a slide's content starts at: SUBTITLE_BODY_GAP_IN lower when _v2_title draws a subtitle."""
    return (
        CONTENT_Y + SUBTITLE_BODY_GAP_IN
        if e.get("title") and e.get("subtitle")
        else CONTENT_Y
    )


def _v2_title(s, e):
    """`title` in the title zone; returns the y content starts at. An optional `subtitle`
    (kinds.SUBTITLE_KINDS) is one small NEUTRAL line at T_EVID under it: the title box gives up
    the subtitle's measured height and bottom-anchors, the subtitle ends at CONTENT_Y, and content
    starts SUBTITLE_BODY_GAP_IN lower. A title that no longer fits its shortened box is a fit miss."""
    if not e.get("title"):
        return content_top(e)
    w, sub = SLIDE_W_IN - 2 * M, e.get("subtitle")
    sub_h = (
        _wrapped_h([sub], w, T_EVID, False, BODY_FONT)[0] + SUBTITLE_SLACK_IN
        if sub
        else 0.0
    )
    title_h = CONTENT_Y - TITLE_Y - SUBTITLE_GAP_IN - sub_h if sub else TITLE_H
    text(
        s,
        M,
        TITLE_Y,
        w,
        title_h,
        [[(e["title"], {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.BOTTOM if sub else MSO_ANCHOR.MIDDLE,
        fit=False,
    ).name = "chrome:title"
    if sub:
        text(
            s,
            M,
            CONTENT_Y - sub_h,
            w,
            sub_h,
            [[(sub, {"size": T_EVID, "color": NEUTRAL})]],
            fit=False,
        ).name = "chrome:subtitle"
    return content_top(e)


NODE_STYLE = {"box": "neutral", "ghost": "ghost", "verdict": "green_strong"}


def _clip_to_box(cx, cy, hw, hh, dx, dy):
    """The point where the ray from a box centre along (dx, dy) leaves the box; a gap keeps
    the arrowhead off the border. A zero ray (a self-edge) returns the centre."""
    t = min(hw / abs(dx) if dx else 1e9, hh / abs(dy) if dy else 1e9)
    if t >= 1e9:
        return cx, cy
    pad = 0.06 / max(abs(dx), abs(dy), 1e-9)
    return cx + dx * (t + pad), cy + dy * (t + pad)


def draw_canvas(s, p, X, Y):
    """The generator-laid-out v2 form: nodes on canvas.COLS x canvas.ROWS (box / ghost dashed /
    verdict accent), edges between node borders with an optional chip label. Not in FORMS, and
    not `d_`-prefixed: test_deck_form_optional pins every `d_*` here to forms.DRAWABLE."""
    n_cols, n_rows = canvas.COLS, canvas.ROWS
    cw, band = col_w_in(n_cols), (RULE_Y - Y) / n_rows
    nh = min(0.9, band * 0.6)
    centres = {}
    for n in p["nodes"]:
        cx = col_x_in(X, n["col"], n_cols) + cw / 2
        cy = Y + (n["row"] + 0.5) * band
        centres[n["id"]] = (cx, cy)
        kind = n.get("kind", "box")
        box(
            s,
            cx - cw / 2,
            cy - nh / 2,
            cw,
            nh,
            n["label"],
            NODE_STYLE[kind],
            bold=kind == "verdict",
            size=S["size"],
            name=f"node:canvas:{n['id']}",
            line_pt=NODE_PT,
        )
    for i, e in enumerate(p.get("edges") or []):
        (x1, y1), (x2, y2) = centres[e["from"]], centres[e["to"]]
        dx, dy = x2 - x1, y2 - y1
        ax, ay = _clip_to_box(x1, y1, cw / 2, nh / 2, dx, dy)
        bx, by = _clip_to_box(x2, y2, cw / 2, nh / 2, -dx, -dy)
        line(
            s, ax, ay, bx, by, width=EDGE_PT, dashed=bool(e.get("dashed"))
        ).name = f"edge:canvas:{i}"
        if e.get("label"):
            chip(
                s,
                (ax + bx) / 2,
                (ay + by) / 2,
                e["label"],
                cw,
                name=f"chip:canvas:{i}",
            )


def _form_bracket(s, e, v, wide_bottom=None, top=None):
    """atom_slide's dispatch bracket for a composed slide's visual: (form name off the
    drawer that ran, shapes that one call added) -- so chrome never pads a silent drawer.
    `canvas` (scripts/deck2) is dispatched here, BEFORE the FORMS table it is kept out of.
    wide_bottom (a body-less slide) draws a WIDE_FORMS form from the margin across the
    content width, no lower than that y. `top` (default CONTENT_Y) is where the form starts."""
    top = CONTENT_Y if top is None else top
    if v["form"] == "canvas":
        problems = canvas.params_problems(v.get("params") or {})
        if problems:
            raise SystemExit(f"{e['id']}: canvas -- " + "; ".join(problems))
        before = len(s.shapes)
        draw_canvas(s, v["params"], VIS_X, top)
        return "canvas", len(s.shapes) - before
    if v["form"] not in FORMS:
        raise SystemExit(
            f"{e['id']}: no form {v['form']!r}. Known forms: {', '.join(sorted(FORMS))}."
        )
    params = v.get("params") or {}
    problems = params_problems(v["form"], params)
    if problems:
        raise SystemExit(f"{e['id']}: {v['form']} -- " + "; ".join(problems))
    fn = FORMS[v["form"]]
    before = len(s.shapes)
    if wide_bottom is not None and v["form"] in WIDE_FORMS:
        fn(s, params, M, top, W=SLIDE_W_IN - 2 * M, bottom=wide_bottom)
    else:
        fn(s, params, VIS_X, top)
    return DRAWER_NAME[fn], len(s.shapes) - before


# A bulleted statement: gaps after the lead and before the closing, between bullets, and the
# hanging indent the bullet glyph sits in; NOTE_GAP_PT sits between the
# closing and its closing_note.
STATEMENT_GAP_PT, BULLET_GAP_PT, BULLET_INDENT_IN = 18, 8, 0.45
NOTE_GAP_PT = 6


def _wrapped_h(texts, w, pt, bold, face):
    """(height in, line count, ok): texts stacked in a w-wide frame at pt, measured as
    _cell_fits measures; ok is False when one unbreakable word is wider than the frame."""
    from proof import LINE, PX_IN, font, wrapped_lines

    f, _ = font(face, bold, pt)
    iw = w * SAFE * PX_IN
    n, ok = 0, True
    for t in texts:
        words = _units(t)
        if words and max(f.getlength(x) for x in words) > iw:
            ok = False
        n += wrapped_lines(words, f, iw)
    return n * pt * LINE / 72, n, ok


def _bulleted_statement(s, e, x, y, w, h):
    """The lead (`text`) and optional `closing` in the statement's title style, `bullets[]`
    between them in the body style with a hanging bullet glyph, an optional `closing_note` last
    in T_EVID NEUTRAL. Lead and closing keep T_TITLE and the note T_EVID; the bullets shrink
    from T_BODY toward GRID_MIN_PT until the whole stack, note included, fits h, else a fit miss."""
    lead = kinds.paragraphs(e["text"])
    bullets, closing = e.get("bullets") or [], e.get("closing")
    note = e.get("closing_note")
    heads = lead + ([closing] if closing else [])
    head_h, head_n, head_ok = _wrapped_h(heads, w, T_TITLE, True, TITLE_FONT)
    notes_ = [note] if note else []
    note_h, note_n, note_ok = _wrapped_h(notes_, w, T_EVID, False, BODY_FONT)
    # Each paragraph's space_after, in draw order; the last carries none. The measure sums
    # the very list the paragraphs are drawn with, so the two cannot drift.
    afters = [STATEMENT_GAP_PT] * len(lead)
    afters += [BULLET_GAP_PT] * (len(bullets) - 1) + [STATEMENT_GAP_PT] * bool(bullets)
    afters += [NOTE_GAP_PT] * bool(closing)
    afters += [0] * bool(note)
    afters[-1] = 0
    gaps = sum(afters)
    bw = w - BULLET_INDENT_IN
    pt = T_BODY
    for pt in range(T_BODY, min(T_BODY, GRID_MIN_PT) - 1, -1):
        body_h, body_n, body_ok = _wrapped_h(bullets, bw, pt, False, BODY_FONT)
        # One line of slack, as _cell_fits: LibreOffice's wrap drifts a line from PIL's;
        # the drifted line may be a T_TITLE lead/closing line, so slack is the tallest size.
        wrapped = head_n + body_n + note_n > len(heads) + len(bullets) + len(notes_)
        slack = max(T_TITLE, pt) * TITLE_LEAD / 72 if wrapped else 0
        ok = head_ok and body_ok and note_ok
        if ok and head_h + body_h + note_h + gaps / 72 + slack <= h:
            break
    else:
        _miss(heads + bullets + notes_, w, h, pt, True)
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    title = {"size": T_TITLE, "bold": True, "face": TITLE_FONT}
    rows = [(t, title, False) for t in lead] + [
        (b, {"size": pt}, True) for b in bullets
    ]
    if closing:
        rows.append((closing, title, False))
    rows += [(t, {"size": T_EVID, "color": NEUTRAL}, False) for t in notes_]
    for i, ((t, st, bullet), after) in enumerate(zip(rows, afters, strict=True)):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(after)
        if bullet:
            ppr = p._p.get_or_add_pPr()
            ppr.set("marL", str(Inches(BULLET_INDENT_IN)))
            ppr.set("indent", str(-Inches(BULLET_INDENT_IN)))
            etree.SubElement(ppr, qn("a:buFont")).set("typeface", "Arial")
            etree.SubElement(ppr, qn("a:buChar")).set("char", "•")
        r = p.add_run()
        r.text = t
        _font(r, **st)
    return tb


def statement_slide(prs, e):
    """One centred sentence (`text`, or two paragraphs split on a blank line, drawn spaced
    apart); above it the v2 topic `label` in the title slot, else bridge_slide's tag.
    With `bullets[]`, a `closing` line or a `closing_note` the face is _bulleted_statement's stack instead."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    w = SLIDE_W_IN - 2 * M
    if e.get("label"):
        _v2_title(s, {"title": e["label"]})
    elif e.get("tag"):
        text(
            s, M, TITLE_Y, w, 0.6, [[(e["tag"], {"size": T_DIAG, "color": NEUTRAL})]]
        ).name = "chrome:tag"
    if e.get("bullets") or e.get("closing") or e.get("closing_note"):
        _bulleted_statement(
            s, e, M, CONTENT_Y, w, RULE_Y - CONTENT_Y
        ).name = "statement:text"
        notes(s, e.get("notes"))
        return "statement", len(s.shapes)
    text(
        s,
        M,
        CONTENT_Y,
        w,
        RULE_Y - CONTENT_Y,
        [
            [(p, {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]
            for p in kinds.paragraphs(e["text"])
        ],
        anchor=MSO_ANCHOR.MIDDLE,
        space_after=18,
        fit=False,
    ).name = "statement:text"
    notes(s, e.get("notes"))
    return "statement", len(s.shapes)


def quote_slide(prs, e):
    """`quote.text` large and centred, `quote.source` in NEUTRAL beneath it."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    w = SLIDE_W_IN - 2 * M
    q = e["quote"]
    src_h = 1.0
    text(
        s,
        M,
        CONTENT_Y,
        w,
        RULE_Y - CONTENT_Y - src_h,
        [[(f"\u201c{q['text']}\u201d", {"size": T_TITLE, "face": TITLE_FONT})]],
        anchor=MSO_ANCHOR.MIDDLE,
        fit=False,
    ).name = "quote:text"
    text(
        s,
        M,
        RULE_Y - src_h,
        w,
        src_h,
        [[(f"\u2014 {q['source']}", {"size": T_BODY, "color": NEUTRAL})]],
    ).name = "quote:source"
    notes(s, e.get("notes"))
    return "quote", len(s.shapes)


def text_visual_slide(prs, e):
    """Title, `body[]` on the left (BODY_MAX lines), the visual's form at the atom column."""
    if "visual" not in e:
        raise SystemExit(f"{e['id']}: {e['kind']} has no visual")
    body = e["body"]
    if len(body) > kinds.BODY_MAX:
        raise SystemExit(
            f"{e['id']}: text_visual body has {len(body)} lines, cap {kinds.BODY_MAX}"
        )
    s = prs.slides.add_slide(prs.slide_layouts[6])
    top = _v2_title(s, e)
    draw_body(s, body, *body_box(top)).name = "text_visual:body"
    drawn, added = _form_bracket(s, e, e["visual"], top=top)
    notes(s, e.get("notes"))
    return drawn, added


def visual_slide(prs, e):
    """The visual's form at the atom column with `caption` under it; the left half empty --
    except a WIDE_FORMS form, which spans the content width with the caption under it."""
    if "visual" not in e:
        raise SystemExit(f"{e['id']}: {e['kind']} has no visual")
    s = prs.slides.add_slide(prs.slide_layouts[6])
    top = _v2_title(s, e)
    wide = e["visual"]["form"] in WIDE_FORMS
    # A wide form stops above the caption's measured lines, so a long caption shortens the
    # rows instead of overflowing a one-line strip (the column path keeps the space below RULE_Y).
    cap_h = (
        _wrapped_h([e["caption"]], SLIDE_W_IN - 2 * M, T_EVID, False, BODY_FONT)[0]
        + 0.1
        if e.get("caption")
        else 0.0
    )
    drawn, added = _form_bracket(
        s, e, e["visual"], wide_bottom=floor_y(e) - 0.15 - cap_h, top=top
    )
    if e.get("caption"):
        # Under the lowest frame the form drew; fit=False refuses, never shrinks, when no room is left.
        form = list(s.shapes)[len(s.shapes) - added :]
        bottom = max((Emu(sh.top + sh.height).inches for sh in form), default=0.0)
        cap_y = (bottom if wide else max(RULE_Y, bottom)) + 0.15
        text(
            s,
            M if wide else VIS_X,
            cap_y,
            SLIDE_W_IN - 2 * M if wide else VIS_W,
            floor_y(e) - cap_y,
            [[(e["caption"], {"size": T_EVID, "italic": True, "color": NEUTRAL})]],
            fit=False,
        ).name = "visual:caption"
    notes(s, e.get("notes"))
    return drawn, added


def media_slide(prs, e, media):
    """Title, `path` under `media` embedded byte-for-byte at content width, `description[]`
    under it. Returns the picture count: reconcile reds a media slide that drew none."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    top = _v2_title(s, e)
    w = SLIDE_W_IN - 2 * M
    pic = s.shapes.add_picture(
        str(Path(media) / e["path"]), Inches(M), Inches(top), width=Inches(w)
    )
    pic.name = "media:picture"
    y = top + pic.height / 914400 + 0.4
    text(
        s,
        M,
        y,
        w,
        CONTENT_BOTTOM - y,
        [[(line, {"size": T_BODY})] for line in e["description"]],
        space_after=BODY_GAP_PT,
    ).name = "media:description"
    notes(s, e.get("notes"))
    return "media", sum(sh.shape_type == MSO_SHAPE_TYPE.PICTURE for sh in s.shapes)


def compare_slide(prs, e):
    """Two columns, each a `head` box over `rows[]` (ROWS_MAX slots per column) on one y grid,
    so row ri sits beside the row it answers; a null row draws no box (an open gap)."""
    cols = (e["left"], e["right"])
    for c in cols:
        if len(c["rows"]) > kinds.ROWS_MAX:
            raise SystemExit(
                f"{e['id']}: compare column {c['head']!r} has {len(c['rows'])} rows, "
                f"cap {kinds.ROWS_MAX}"
            )
    s = prs.slides.add_slide(prs.slide_layouts[6])
    gap, hh, top = 0.8, 1.05, _v2_title(s, e) + 0.1
    cw = (SLIDE_W_IN - 2 * M - gap) / 2
    step = (RULE_Y - top - hh - 0.2) / kinds.ROWS_MAX
    rh = step - 0.12
    for ci, c in enumerate(cols):
        x = M + ci * (cw + gap)
        box(
            s,
            x,
            top,
            cw,
            hh,
            c["head"],
            "neutral_strong",
            bold=True,
            name=f"compare:head-{ci}",
        )
        for ri, row in enumerate(c["rows"]):
            if row is None:
                continue
            yy = top + hh + 0.2 + ri * step
            pt, tight = _grid_fit([row], cw, rh, bold=False, start=T_DIAG)
            box(
                s,
                x,
                yy,
                cw,
                rh,
                row,
                "white" if ci else "neutral",
                size=pt,
                tight=tight,
                name=f"compare:row-{ci}-{ri}",
            )
    notes(s, e.get("notes"))
    return "compare", len(s.shapes)


def _theme_links(prs):
    """Keep hyperlinks inside the palette: theme hlink/folHlink -> NEUTRAL."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    theme = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    for tag in ("a:hlink", "a:folHlink"):
        el = root.find(".//" + qn(tag))
        for child in list(el):
            el.remove(child)
        etree.SubElement(el, qn("a:srgbClr")).set("val", str(NEUTRAL))
    theme._blob = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone=True
    )


# One drawer per registered kind, resolved from kinds.py here at import: a row naming
# a function this module does not define reds now, never as a misdrawn slide.
DRAWERS = {}
for _k, _row in kinds.KINDS.items():
    if _row.drawer not in globals():
        raise SystemExit(f"kinds.KINDS[{_k!r}]: no drawer {_row.drawer!r} in render.py")
    DRAWERS[_k] = globals()[_row.drawer]


RUNG_Y, RUNG_H, RUNG_SEG_W, RUNG_GAP = 0.25, 0.18, 0.6, 0.08


def rung_anchor(s, e, i):
    """The ladder bar in the strip above the title: `rung` of `rung_total` segments filled."""
    n, total = e.get("rung"), e.get("rung_total")
    if type(n) is not int or type(total) is not int or not 0 <= n <= total:
        raise SystemExit(
            f"slide {i}: rung {n!r} of {total!r} is absent or out of range"
        )
    for k in range(total):
        style = "neutral_strong" if k < n else "white"
        x = M + k * (RUNG_SEG_W + RUNG_GAP)
        box(s, x, RUNG_Y, RUNG_SEG_W, RUNG_H, "", style, name=f"chrome:rung-{k + 1}")
    if label := e.get("rung_label"):
        x = M + total * (RUNG_SEG_W + RUNG_GAP) + 0.2
        run = [(label, {"size": T_DIAG_SMALL, "color": NEUTRAL})]
        h = T_DIAG_SMALL * TITLE_LEAD / 72 + 0.1
        y = RUNG_Y + RUNG_H / 2 - h / 2
        text(
            s, x, y, 5.0, h, [run], anchor=MSO_ANCHOR.MIDDLE
        ).name = "chrome:rung-label"


DATE_W = 5.0  # chrome:date frame, right-aligned to SLIDE_W_IN - M
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def date_text(v) -> str:
    """`2025-08-07` -> `7 Aug 2025`, `2025-06` -> `Jun 2025`, a [a, b] span -> `a → b`."""
    if isinstance(v, list):
        return " → ".join(map(date_text, v))
    y, mo, *d = v.split("-")
    return " ".join([*(str(int(x)) for x in d), MONTHS[int(mo) - 1], y])


def date_chip(s, e, i, span_ok):
    """A composed slide's `date` written out in the rung strip, right-aligned, label-centred.
    The cover's own `date` is not composed and stays the cover line's."""
    if "date" not in e or not kinds.KINDS[e["kind"]].composed:
        return
    if problems := kinds.date_problems(e, span_ok):
        raise SystemExit(f"slide {i}: {problems[0]}")
    run = [(date_text(e["date"]), {"size": T_DIAG_SMALL, "color": NEUTRAL})]
    h = T_DIAG_SMALL * TITLE_LEAD / 72 + 0.1
    y = RUNG_Y + RUNG_H / 2 - h / 2
    x = SLIDE_W_IN - M - DATE_W
    text(
        s, x, y, DATE_W, h, [run], align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE
    ).name = "chrome:date"


# The refrain band: one T_BODY line in a neutral panel across the content width, sitting on the
# bottom margin. Composed forms do draw below RULE_Y (a built slide's lowest shape reaches ~8.9in);
# the band at REFRAIN_Y sits below every composed form's lowest shape, and a visual's caption and
# wide form stop above it via floor_y.
REFRAIN_H = 0.9
REFRAIN_Y = SLIDE_H_IN - 0.5 - REFRAIN_H


def floor_y(e):
    """The lowest y a kind's own frames may reach: the band's top when `refrain` is drawn."""
    return REFRAIN_Y - 0.15 if e.get("refrain") else SLIDE_H_IN - 0.5


def refrain_band(s, e, i):
    """`refrain`, when present, as one quiet band at the slide foot, the same on every kind.
    An evidence-ruled slide (atom, build, todo) owns that strip, so a refrain there reds."""
    if not (r := e.get("refrain")):
        return
    if any(sh.name == "chrome:rule" for sh in s.shapes):
        raise SystemExit(
            f"slide {i}: refrain on a {e['kind']} slide collides with its evidence band"
        )
    box(
        s,
        M,
        REFRAIN_Y,
        SLIDE_W_IN - 2 * M,
        REFRAIN_H,
        r,
        "panel_neutral",
        size=T_BODY,
        name="chrome:refrain",
        fit=False,
    )


def _receipt_entry(i, e, s, drawn, added, source=None, session_ctx=None):
    """One receipt row per slide: evidence of DRAWING, never a copy of the declaration.
    `form` is stamped at the dispatch point -- the name of the drawer function actually
    invoked for an atom, the kind key that selected the drawer for every other slide --
    with `drawn` false and `form` null if no drawer ran. `drawer_shapes` counts only the
    shapes that drawer added (an atom's page chrome sits outside the bracket; a non-atom
    slide is entirely its drawer's product). receipt.declared_form states the spec side
    of the same rule, and reconcile reds a mismatch or a zero-shape drawer on any slide
    that carries a form (`receipt.carries_form`). The
    receipt is the tags' only carrier: the notes pane holds spoken lines only."""
    params = sorted(e["visual"].get("params") or {}) if carries_form(e) else []
    return {
        "index": i,
        "kind": e["kind"],
        "stem": e.get("stem"),
        "form": drawn,
        "drawn": drawn is not None,
        "shapes": len(s.shapes),
        "drawer_shapes": added,
        "params": params,
        "illustration": e.get("illustration"),
        "anchors": e.get("anchors"),  # a connective's provenance, off the slide face
        # The store name the provenance footer drew (source_footer's return), never the
        # spec's own `source` echoed: reconcile reds a mapped entry whose footer is absent.
        "source": source,
        # Same rule for the authoring-cost column: context_footer's return, the text that
        # actually reached the slide -- reconcile reds a keyed entry whose column is absent,
        # and a column drawn under no stamp.
        "session_ctx": session_ctx,
    }


def render(spec, out, media=".", receipt_out=None):
    set_tier(spec.get("tier", THEME["default_tier"]["tier"]))
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 9525), Emu(1080 * 9525)
    _theme_links(prs)
    span_ok = frozenset(spec.get("date_span_ids", ()))
    div_i = 0
    receipt = []
    _FIT_MISSES.clear()
    for i, e in enumerate(spec["slides"]):
        _FIT_AT[:] = [i, e.get("id") or e.get("stem") or e["kind"]]
        # Each branch stamps what it DID: the kind key whose drawer it called (that
        # slide's whole shape count is the drawer's), or, for a form-carrying slide, the
        # form name and drawer-only shape count bracketed around the one drawer call.
        if e["kind"] not in DRAWERS:
            raise SystemExit(f"slide {i}: kind {e['kind']!r} has no row in kinds.KINDS")
        drawer = DRAWERS[e["kind"]]
        if drawer is atom_slide:
            drawn, added, source, session_ctx = atom_slide(prs, e, media)
            receipt.append(
                _receipt_entry(i, e, prs.slides[-1], drawn, added, source, session_ctx)
            )
            rung_anchor(
                prs.slides[-1], e, i
            )  # after the row: the counts stay the drawer's
            refrain_band(prs.slides[-1], e, i)
            date_chip(prs.slides[-1], e, i, span_ok)
            continue
        if drawer is divider:
            divider(prs, e, div_i)
            div_i += 1
            ret = None
        elif drawer is media_slide:
            ret = media_slide(prs, e, media)
        else:
            ret = drawer(prs, e)
        # A v2 composed drawer returns its own (form, bracketed count); every older
        # drawer returns None and the kind key + whole-slide count stand.
        drawn, added = (
            ret if isinstance(ret, tuple) else (e["kind"], len(prs.slides[-1].shapes))
        )
        receipt.append(_receipt_entry(i, e, prs.slides[-1], drawn, added))
        rung_anchor(prs.slides[-1], e, i)
        refrain_band(prs.slides[-1], e, i)
        date_chip(prs.slides[-1], e, i, span_ok)
    _refuse_misses()
    prs.save(out)
    # Beside the deck by default; --receipt=PATH reroutes it.
    receipt_path = (
        Path(receipt_out) if receipt_out else Path(out).with_suffix(".receipt.json")
    )
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8"
    )


def _blank_deck():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 9525), Emu(1080 * 9525)
    _theme_links(prs)
    return prs


def _shapes_outside(prs, labels):
    """Every shape that spills past the slide box OR carries a non-positive dimension,
    measured against the SLIDE_W_IN x SLIDE_H_IN symbols so the check cannot drift from
    the geometry it guards. Two failure classes, tagged distinctly: a SPILLED shape sits
    off-frame; a NEGATIVE-DIM box has collapsed to zero/negative width or height (a
    negative box slips a pure spill test -- left+w < left <= right -- and draws invisibly).
    Inspects each slide's top-level `shapes` only: no drawer emits a GroupShape today, so
    coverage is complete, but a future grouped drawer would hide nested shapes from here."""
    right, bottom = Inches(SLIDE_W_IN), Inches(SLIDE_H_IN)
    outside = []
    for i, s in enumerate(prs.slides):
        for shp in s.shapes:
            left, top, w, h = shp.left, shp.top, shp.width or 0, shp.height or 0
            # A connector's zero extent is by design (a vertical line has width 0); only an
            # area shape with a non-positive side is the corruption this branch names.
            if shp.shape_type != MSO_SHAPE_TYPE.LINE and (w <= 0 or h <= 0):
                outside.append(
                    f"slide {i} ({labels[i]}): NEGATIVE-DIM {shp.shape_type} "
                    f"W={w / 914400:.2f} H={h / 914400:.2f}"
                )
            if left is None or top is None:
                continue
            if left < 0 or top < 0 or left + w > right or top + h > bottom:
                outside.append(
                    f"slide {i} ({labels[i]}): SPILLED {shp.shape_type} "
                    f"L={left / 914400:.2f} T={top / 914400:.2f} "
                    f"R={(left + w) / 914400:.2f} B={(top + h) / 914400:.2f}"
                )
    return outside


def _min_params(name, params):
    """Fixture params trimmed to REQUIRES' declared minimum: list keys sliced to the
    count, scalars kept -- the smallest entry the build promises the drawer can draw."""
    out = dict(params)
    for key, need in REQUIRES[name].items():
        if isinstance(need, int) and isinstance(out.get(key), list):
            out[key] = out[key][:need]
    return out


def _variants(entry):
    """A fixture entry is one param-dict, or a list of dicts -- variants of the SAME form
    (e.g. timeline's marker shape and its era shape), each smoke-rendered on its own slide
    so both branches of a two-shape drawer are exercised."""
    return entry if isinstance(entry, list) else [entry]


def smoke(fixture_path, out):
    """Render one slide per drawable form (or per variant, for a form with several) from a
    fixture of representative params, then assert three things and exit non-zero on any:
    (a) zero holes -- every form's params pass the SAME `params_problems` gate the build
    uses, so a form that could not draw is caught here, not in a deck; (b) every emitted
    shape lies inside the slide box; (c) every form drawn AGAIN at exactly its REQUIRES
    minimum neither raises nor spills, so the declared minimum is a fact the build proves,
    not a convention a drawer can betray."""
    fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
    prs = _blank_deck()
    _FIT_MISSES.clear()

    holes = []
    labels = []
    for name in DRAWABLE:
        entry = fixture.get(name)
        if entry is None:
            holes.append(f"{name}: no fixture params")
            continue
        variants = _variants(entry)
        for j, params in enumerate(variants):
            tag = name if len(variants) == 1 else f"{name}#{j}"
            probs = params_problems(name, params)
            if probs:
                holes.append(f"{tag}: {'; '.join(probs)}")
                continue
            s = prs.slides.add_slide(prs.slide_layouts[6])
            _FIT_AT[:] = [len(prs.slides) - 1, tag]
            text(
                s,
                M,
                TITLE_Y,
                SLIDE_W_IN - 2 * M,
                TITLE_H,
                [[(tag, {"size": T_TITLE, "bold": True, "face": TITLE_FONT})]],
                anchor=MSO_ANCHOR.MIDDLE,
                fit=False,
            )
            FORMS[name](s, params, VIS_X, CONTENT_Y)
            labels.append(tag)
    if holes:
        print(f"HOLES ({len(holes)}): a form could not draw its fixture params")
        for h in holes:
            print(f"  {h}")
        raise SystemExit(1)

    outside = _shapes_outside(prs, labels)
    if outside:
        print(
            f"OUTSIDE SLIDE BOX ({len(outside)}): a shape spills past {SLIDE_W_IN}x{SLIDE_H_IN}in"
        )
        for o in outside:
            print(f"  {o}")
        raise SystemExit(1)

    # (c) the same forms at their declared minimum. Reaching here means the fixture pass
    # found no holes, so every drawable form has fixture params to trim.
    prs_min = _blank_deck()
    crashed = []
    labels_min = []
    for name in DRAWABLE:
        variants = _variants(fixture[name])
        for j, params in enumerate(variants):
            tag = name if len(variants) == 1 else f"{name}#{j}"
            s = prs_min.slides.add_slide(prs_min.slide_layouts[6])
            _FIT_AT[:] = [len(prs_min.slides) - 1, f"{tag} (min)"]
            try:
                FORMS[name](s, _min_params(name, params), VIS_X, CONTENT_Y)
            except Exception as ex:  # noqa: BLE001 -- any raise is a broken promise
                crashed.append(f"{tag}: {type(ex).__name__}: {ex}")
            labels_min.append(tag)
    if crashed:
        print(
            f"MIN-CASE CRASH ({len(crashed)}): a drawer raised at its declared REQUIRES minimum"
        )
        for c in crashed:
            print(f"  {c}")
        raise SystemExit(1)
    outside_min = _shapes_outside(prs_min, labels_min)
    if outside_min:
        print(
            f"MIN-CASE OUTSIDE BOX ({len(outside_min)}): a min-size shape spills past "
            f"{SLIDE_W_IN}x{SLIDE_H_IN}in"
        )
        for o in outside_min:
            print(f"  {o}")
        raise SystemExit(1)

    _refuse_misses()
    prs.save(out)
    n = len(list(prs.slides))
    print(
        f"smoke ............... {n} form(s), zero holes, min-case drawable, "
        f"every shape inside {SLIDE_W_IN}x{SLIDE_H_IN}in"
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--forms"]:
        for name, params in vocabulary().items():
            print(f"{name:<14} {', '.join(params) or '(none)'}")
        sys.exit(0)
    if sys.argv[1:2] == ["--smoke"]:
        set_tier(sys.argv[4] if len(sys.argv) > 4 else THEME["default_tier"]["tier"])
        smoke(sys.argv[2], sys.argv[3])
        sys.exit(0)
    receipt_out = next(
        (a.split("=", 1)[1] for a in sys.argv if a.startswith("--receipt=")), None
    )
    sys.argv = [a for a in sys.argv if not a.startswith("--receipt=")]
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    render(spec, sys.argv[2], sys.argv[4] if len(sys.argv) > 4 else ".", receipt_out)
