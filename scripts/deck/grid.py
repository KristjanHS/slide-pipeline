"""Whiteboard grid constants.

Stdlib-only on purpose: render.py (the python-pptx side) and geometry.py (the
zipfile + xml.etree verifier) both import THIS module, so the drawn columns and
the asserted columns cannot drift apart. Values are px on the 1600-px design
grid; EMU_PER_PX = slide_width_emu / PX_GRID scales them to the built deck.
"""

PX_GRID = 1600  # design grid width in px; EMU_PER_PX = slide_width / PX_GRID
PADL = 40  # margin px each side of the diagram region
GUT = 16  # gutter px between node columns
NODE_PT = 2.0  # node border weight
EDGE_PT = 2.2  # edge stroke weight

# The diagram region render.py hands every drawer (VIS_X / VIS_W), in grid px.
# render.py asserts at import that its inch values still land on these, so the
# verifier's absolute column positions are the renderer's own.
VIS_X_PX = 832  # render.py VIS_X 10.4in on the 20in slide (80 grid px / in)
VIS_W_PX = 704  # render.py VIS_W 8.8in


def col_px(n: int) -> float:
    """The whiteboard column formula in grid px: col = (INNER - (N-1)*GUT) / N."""
    inner = VIS_W_PX - 2 * PADL
    return (inner - (n - 1) * GUT) / n


def col_x_px(i: int, n: int) -> float:
    """Left edge of column i of n, grid px from the slide's left edge."""
    return VIS_X_PX + PADL + i * (col_px(n) + GUT)


# ---------- reserved chrome zones ----------
# One source for the slide chrome geometry, in inches on the 20x11.25in slide:
# render.py DRAWS the title box, evidence rule, evidence band and source footer
# from these, and zone_hits below MEASURES against the same values, so the drawn
# chrome and the asserted zones cannot drift apart.
CONTENT_Y_MIN_IN = 2.4  # render.py CONTENT_Y_MIN: the title zone's floor
RULE_Y_IN = 8.45  # render.py RULE_Y: the evidence rule
EVID_Y_IN = 8.75  # render.py EVID_Y/EVID_H: the evidence band text box
EVID_H_IN = 1.9
SRC_Y_IN = EVID_Y_IN + EVID_H_IN  # render.py SRC_Y/SRC_H: the provenance footer
SRC_H_IN = 0.4
LEAD_FRAC = 0.12  # a pdftotext word box is a LINE box; this much leading is not ink

ZONES = (
    ("title", 0.0, CONTENT_Y_MIN_IN),
    ("evidence band", RULE_Y_IN, SRC_Y_IN),
    ("source footer", SRC_Y_IN, SRC_Y_IN + SRC_H_IN),
)


def zone_hits(name: str, box, ws) -> list[tuple[str, float]]:
    """(zone name, depth) for every reserved zone this shape's drawn text lines enter.

    Chrome exempts itself by IDENTITY, never by position: render.py stamps the
    reserved shapes `chrome:*` (title, rule, evidence band, source footer). Every
    other shape is measured by its word LINE boxes `ws` -- (text, x0, y0, x1, y1)
    in inches -- with LEAD_FRAC of each line's height discounted as leading, so
    neither the shape's box edge nor where it happens to sit ever decides."""
    if name.startswith("chrome:"):
        return []
    by = box[1]
    hits = []
    for zone, top, bottom in ZONES:
        depth = 0.0  # how far past the zone's near edge the deepest line reaches
        for _, _x0, y0, _x1, y1 in ws:
            lead = LEAD_FRAC * (y1 - y0)
            lo, hi = y0 + lead, y1 - lead
            if hi <= top or lo >= bottom:
                continue
            depth = max(
                depth, min(hi, bottom) - top if by < top else bottom - max(lo, top)
            )
        if depth > 0.02:
            hits.append((zone, depth))
    return hits


def ink_overlap(a, b) -> float:
    """How deep (in) any drawn word LINE of shape `a` collides with one of shape `b`, leading
    discounted as in zone_hits; 0.0 when no pair intersects past 0.02in on both axes."""
    worst = 0.0
    for _, ax0, ay0, ax1, ay1 in a:
        la = LEAD_FRAC * (ay1 - ay0)
        for _, bx0, by0, bx1, by1 in b:
            lb = LEAD_FRAC * (by1 - by0)
            dx = min(ax1, bx1) - max(ax0, bx0)
            dy = min(ay1 - la, by1 - lb) - max(ay0 + la, by0 + lb)
            if dx > 0.02 and dy > 0.02:
                worst = max(worst, min(dx, dy))
    return worst


def ink_collisions(drawn: dict) -> list[tuple]:
    """(a, b, depth) for every pair of keys in {shape: its drawn word boxes} whose words collide."""
    keys = sorted(drawn)
    hits = []
    for n, a in enumerate(keys):
        for b in keys[n + 1 :]:
            depth = ink_overlap(drawn[a], drawn[b])
            if depth:
                hits.append((a, b, depth))
    return hits


def paired(slides: list, pages: list, pdf: str) -> list[tuple]:
    """zip(slides, pages), refusing a PDF (a partial write) that is not one page per slide."""
    if len(pages) != len(slides):
        raise SystemExit(
            f"error: {pdf} parsed to {len(pages)} page(s), the deck has {len(slides)} "
            "slide(s) - re-run --render"
        )
    return list(zip(slides, pages))
