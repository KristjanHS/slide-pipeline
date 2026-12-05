#!/usr/bin/env python3
"""Read a built deck back and measure it. The proof is geometry, never an eyeball.

Usage: proof.py deck.pptx [--json report.json]
       proof.py --build deck.pptx FIT_CEILING RENDERDIR -- the build tail: counted holes, render-fit ratchet
       proof.py --render deck.pptx OUTDIR       -- LibreOffice pptx -> PDF -> one PNG per slide
       proof.py --sheet deck.pptx OUTDIR        -- --render, then OUTDIR/contact-sheet.png, labelled
                                                   and stamped with the fonts the fit was measured in

Text that does not fit its box is the first defect slide guides look for, and they look
for it the same way: render to an image and stare at it. `--render` gives the eye that image (LibreOffice Impress); the checks
below are the gate, because every coordinate -- ours and LibreOffice's -- can be MEASURED:

  1. bounds       -- no shape leaves the slide.
  2. negative-dim -- no area shape has a collapsed or negative side; a connector LINE's
                     zero extent is by design and exempt.
  3. band         -- no diagram shape crosses into the evidence band at the foot of the slide,
                     which is the one collision the drawers' hand-tuned geometry can produce
                     (a fifth row in a stack still fits its own box while landing on the rule).
  4. render-fit   -- every word LibreOffice laid out in the rendered PDF stays inside its shape
                     and is a whole source token (no mid-word break).
  5. overlap      -- no two text shapes' drawn words collide (grid.ink_overlap); no ceiling.

FONT HONESTY. LibreOffice lays text out in the font fontconfig resolves for the theme's faces,
and so does render.py's size picker (`font()` below). Carlito and Caladea are metric-compatible
with Calibri and Cambria, so they count as parity; anything else (DejaVu, say) would measure fit in
the wrong metrics, so every measuring path -- `font()`, `--build`, `--sheet` --
REFUSES a non-parity family and names it (`check_fonts`). The plain audit only reports it.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import ImageFont
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grid import LEAD_FRAC, ink_collisions, paired, zone_hits  # noqa: E402  (same directory, not installed)

EMU_IN = 914400
PX_IN = 96.0
LINE = 1.22  # PowerPoint's single line spacing, near enough for a fit check
# The reserved chrome zones live in grid.py (ZONES), built from the same inch values
# render.py draws the chrome from -- one source, no drift. Diagram text may not enter
# any of them: zone_hits measures the LAST TEXT LINE LibreOffice
# drew, not the shape box -- a tall container whose short text stops above the rule is
# fine, an overflowing box that stops above it is not. A slide is "chromed" (the zones
# apply) only when it draws the evidence rule, stamped `chrome:rule` by render.py;
# dividers and pages draw full-bleed and are exempt.
PARITY = {"Calibri": ("Calibri", "Carlito"), "Cambria": ("Cambria", "Caladea")}


def resolve(face: str, bold: bool) -> tuple[str, str]:
    """(font file, the family fontconfig actually gave us) for a theme face."""
    q = f"{face}:bold" if bold else face
    if not shutil.which("fc-match"):
        sys.exit("error: fc-match missing - apt install fontconfig")
    out = subprocess.run(
        ["fc-match", "-f", "%{file}\t%{family}", q], capture_output=True, text=True
    ).stdout
    path, _, family = out.partition("\t")
    return path.strip(), family.strip()


_cache: dict = {}


def require_parity(face: str, family: str) -> None:
    """Refuse to measure a theme face in a family that is not metric-compatible with it."""
    if face in PARITY and family not in PARITY[face]:
        raise SystemExit(
            f"error: {face} resolves to {family!r}, not {' / '.join(PARITY[face])} - text fit would be "
            "measured in the wrong metrics. apt install fonts-crosextra-carlito fonts-crosextra-caladea"
        )


def check_fonts() -> dict:
    """{face: resolved family} for the theme faces, refusing any that is not at parity."""
    sub = {}
    for face in PARITY:
        _, family = resolve(face, False)
        require_parity(face, family)
        sub[face] = family
    return sub


def font(face: str, bold: bool, pt: float):
    key = (face, bold, round(pt, 1))
    if key not in _cache:
        path, family = resolve(face, bold)
        require_parity(face, family)
        _cache[key] = (ImageFont.truetype(path, int(pt * PX_IN / 72)), family)
    return _cache[key]


def wrapped_lines(words: list[str], f, width_px: float) -> int:
    """How many lines this text takes at this width. One long word never wraps: it overruns,
    which is a fit failure, and returning 1 for it lets the WIDTH check be the one to say so."""
    if not words:
        return 1
    lines, cur = 1, ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if cur and f.getlength(trial) > width_px:
            lines, cur = lines + 1, w
        else:
            cur = trial
    return lines


def audit(path: Path) -> dict:
    prs = Presentation(str(path))
    sw, sh = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
    findings = []
    for i, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if shape.left is None or shape.width is None:
                continue
            x, y = shape.left / EMU_IN, shape.top / EMU_IN
            w, h = shape.width / EMU_IN, shape.height / EMU_IN
            what = (
                shape.text_frame.text[:48] if shape.has_text_frame else ""
            ) or shape.shape_type
            if x < -0.01 or y < -0.01 or x + w > sw + 0.01 or y + h > sh + 0.01:
                findings.append(
                    {
                        "slide": i,
                        "check": "bounds",
                        "detail": f"{x:.2f},{y:.2f} {w:.2f}x{h:.2f} leaves the {sw:.0f}x{sh:.0f} slide",
                        "what": str(what),
                    }
                )
            # A collapsed/negative box slips the bounds test (x+w < x <= sw) yet draws
            # invisibly; a LINE's zero extent is by design (a vertical line has width 0),
            # so only an area shape with a non-positive side is the corruption.
            if shape.shape_type != MSO_SHAPE_TYPE.LINE and (w <= 0 or h <= 0):
                findings.append(
                    {
                        "slide": i,
                        "check": "negative-dim",
                        "detail": f"{w:.2f}x{h:.2f} box has a non-positive side",
                        "what": str(what),
                    }
                )
    _, family = resolve("Calibri", False)
    _, serif = resolve("Cambria", False)
    return {
        "deck": str(path),
        "slides": len(prs.slides._sldIdLst),
        "measured_with": {"Calibri": family, "Cambria": serif},
        "findings": findings,
    }


HOLE_MARKERS = ("form not drawn yet", "no visual authored")


def count_holes(path: Path) -> int:
    """HOLE slides -- the loud red marker box -- read back from the built .pptx, never the spec."""
    return sum(
        any(
            s.has_text_frame and any(m in s.text_frame.text for m in HOLE_MARKERS)
            for s in slide.shapes
        )
        for slide in Presentation(str(path)).slides
    )


def build_gate(path: Path, fit_ceiling: int, render_dir: Path) -> int:
    """The build tail: holes counted, render-fit findings counted beside them.

    A hole never fails the build; render-fit findings past the ratchet do."""
    check_fonts()
    holes = count_holes(Path(path))
    rf_pdf = render_dir / f"{path.stem}.pdf"
    if not rf_pdf.exists() or rf_pdf.stat().st_mtime < path.stat().st_mtime:
        print(
            f"error: {rf_pdf} missing or older than {path} - run --render first",
            file=sys.stderr,
        )
        return 1
    fit = render_fit(rf_pdf, Presentation(str(path)))
    print(
        f"holes ........ {holes} undrawn + {len(fit)} render-fit (ceiling {fit_ceiling})"
    )
    for f in fit:
        print(f"    slide {f['slide']:>3}  {f['detail']}  :: {f['what']}")
    if len(fit) > fit_ceiling:
        print(
            f"error: {len(fit)} render-fit holes > ceiling {fit_ceiling}. Fix the overflow; "
            "after an editorial fix, lower the FIT_CEILING argument passed to --build.",
            file=sys.stderr,
        )
        return 1
    ov = text_overlaps(rf_pdf, Presentation(str(path)))
    print(f"overlap ...... {len(ov)} text-on-text collision(s)")
    for f in ov:
        print(f"    slide {f['slide']:>3}  {f['detail']}  :: {f['what']}")
    if ov:
        print(
            f"error: {len(ov)} text overlap(s). Move the drawer that collides; there is no ceiling.",
            file=sys.stderr,
        )
        return 1
    return 0


_WORD_RE = re.compile(
    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>(.*?)</word>',
    re.S,
)
_PAGE_RE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', re.S)


def bbox_pages(pdf: Path) -> list[tuple[float, float, list]]:
    """Per page: (width_pt, height_pt, [(text, x0, y0, x1, y1), ...]) from pdftotext -bbox-layout.

    LibreOffice does not hyphenate here, so a page's words concatenate back to the source text."""
    p = subprocess.run(
        ["pdftotext", "-bbox-layout", str(pdf), "-"], capture_output=True, text=True
    )
    if p.returncode:
        raise SystemExit(
            f"error: pdftotext failed on {pdf} (exit {p.returncode}): {p.stderr.strip()}"
        )
    out = p.stdout
    pages = []
    for pw, ph, body in _PAGE_RE.findall(out):
        words = [
            (html.unescape(t), float(a), float(b), float(c), float(d))
            for a, b, c, d, t in _WORD_RE.findall(body)
        ]
        pages.append((float(pw), float(ph), words))
    return pages


def mid_word_break(tokens: list[str], frags: list[str]) -> bool:
    """True when a source token is split so a break lands between two alphanumerics.

    Consecutive fragments (reading order) rebuild each token; a break at a hyphen or
    punctuation (`file-and-data`) is legitimate, one inside a word ("manipula"|"tion") is not.
    A reconstruction that does not add up means attribution is imperfect -- no finding."""
    i = 0
    for tok in tokens:
        acc, pieces = "", []
        while i < len(frags) and len(acc) < len(tok):
            pieces.append(frags[i])
            acc += frags[i]
            i += 1
        if acc != tok:
            return False
        if any(a[-1].isalnum() and b[0].isalnum() for a, b in zip(pieces, pieces[1:])):
            return True
    return False


def _assign(slide, words, kx, ky) -> tuple[list, dict[int, list]]:
    """(text shapes as (text, (x, y, w, h), source tokens, name), {shape index: its drawn
    words in inches}) -- each pdftotext word attributed to the one shape that drew it."""
    shapes = []
    for s in slide.shapes:
        if not s.has_text_frame or s.left is None or s.width is None:
            continue
        toks = s.text_frame.text.split()
        if toks:
            box = (
                s.left / EMU_IN,
                s.top / EMU_IN,
                s.width / EMU_IN,
                s.height / EMU_IN,
            )
            shapes.append((s.text_frame.text, box, toks, s.name or ""))
    assigned: dict[int, list] = {}
    for txt, xa, ya, xb, yb in words:
        x0, y0, x1, y1 = xa * kx, ya * ky, xb * kx, yb * ky
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        cands = [j for j, sh_ in enumerate(shapes) if any(txt in t for t in sh_[2])]
        if not cands:
            continue

        def cdist(j, cx=cx, cy=cy):  # to box centre: separates overlapping containers
            bx, by, bw, bh = shapes[j][1]
            return abs(cx - (bx + bw / 2)) + abs(cy - (by + bh / 2))

        def edist(
            j, cx=cx, cy=cy
        ):  # to box edge: a word outside every box is nearest its own
            bx, by, bw, bh = shapes[j][1]
            dx = max(bx - cx, 0.0, cx - (bx + bw))
            dy = max(by - cy, 0.0, cy - (by + bh))
            return dx * dx + dy * dy

        def holds(j, cx=cx, cy=cy):
            bx, by, bw, bh = shapes[j][1]
            return bx <= cx <= bx + bw and by <= cy <= by + bh

        containers = [j for j in cands if holds(j)]
        pick = min(containers, key=cdist) if containers else min(cands, key=edist)
        assigned.setdefault(pick, []).append((txt, x0, y0, x1, y1))
    return shapes, assigned


def text_overlaps(pdf: Path, prs) -> list[dict]:
    """One finding per pair of text shapes whose DRAWN words collide (grid.ink_overlap): frames
    may nest (a note inside a row box), so the frame never decides."""
    sw, sh = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
    findings = []
    for i, (slide, (pw, ph, words)) in enumerate(slide_pages(pdf, prs), 1):
        shapes, assigned = _assign(slide, words, sw / pw, sh / ph)
        for j, k, depth in ink_collisions(assigned):
            findings.append(
                {
                    "slide": i,
                    "check": "overlap",
                    "detail": f"{shapes[j][3]!r} and {shapes[k][3]!r} draw text "
                    f"over each other by {depth:.2f}in",
                    "what": f"{shapes[j][0][:32]} / {shapes[k][0][:32]}",
                }
            )
    return findings


def slide_pages(pdf: Path, prs) -> list[tuple]:
    """(slide, (w_pt, h_pt, words)) per slide; refuses a PDF whose page count is not the deck's."""
    return paired(list(prs.slides), bbox_pages(pdf), str(pdf))


def render_fit(pdf: Path, prs) -> list[dict]:
    """Findings from the layout LibreOffice actually drew: a word box leaving its shape by
    > 0.02in, or a source token broken mid-word. One finding per text shape, like `audit`."""
    sw, sh = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
    findings = []
    for i, (slide, (pw, ph, words)) in enumerate(slide_pages(pdf, prs), 1):
        chromed = has_rule(slide)
        shapes, assigned = _assign(slide, words, sw / pw, sh / ph)
        for j, (txt, (bx, by, bw, bh), toks, name) in enumerate(shapes):
            ws = assigned.get(j)
            if not ws:
                continue
            reasons = []
            # Horizontal boxes are tight glyph advances (0.02in bleed); pdftotext reports the
            # LINE box vertically, so its leading -- LEAD_FRAC of the line height -- is not ink
            # outside the shape. A big title clears its box by ~4% of line height and fits.
            worst = 0.0
            for _, x0, y0, x1, y1 in ws:
                vtol = max(0.02, LEAD_FRAC * (y1 - y0))
                over = max(
                    bx - x0 if bx - x0 > 0.02 else 0.0,
                    x1 - (bx + bw) if x1 - (bx + bw) > 0.02 else 0.0,
                    by - y0 if by - y0 > vtol else 0.0,
                    y1 - (by + bh) if y1 - (by + bh) > vtol else 0.0,
                )
                worst = max(worst, over)
            if worst > 0.0:
                reasons.append(f"a word leaves the box by {worst:.2f}in")
            if mid_word_break(toks, [w[0] for w in ws]):
                reasons.append("a source token is broken mid-word")
            if reasons:
                findings.append(
                    {
                        "slide": i,
                        "check": "render-fit",
                        "detail": "; ".join(reasons),
                        "what": txt[:48],
                    }
                )
            if chromed:
                for zone, hit in zone_hits(name, (bx, by, bw, bh), ws):
                    findings.append(
                        {
                            "slide": i,
                            "check": "chrome",
                            "detail": f"a text line reaches {hit:.2f}in into the {zone} zone",
                            "what": txt[:48],
                        }
                    )
    return findings


def has_rule(slide) -> bool:
    """True when the slide draws the evidence rule, by IDENTITY: render.py stamps the
    rule connector `chrome:rule` on every slide that draws one (atom, build, todo).
    No positional fallback -- a rule-shaped line at the wrong y is not chrome."""
    return any(s.name == "chrome:rule" for s in slide.shapes)


def render(pptx: Path, outdir: Path) -> int:
    """pptx -> PDF (soffice) -> slide-NN.png (pdftoppm). Refuses a page count != slide count."""
    if not shutil.which("soffice"):
        print(
            "error: soffice missing - apt install libreoffice-impress", file=sys.stderr
        )
        return 1
    if not (shutil.which("pdfinfo") and shutil.which("pdftoppm")):
        print(
            "error: pdfinfo/pdftoppm missing - apt install poppler-utils",
            file=sys.stderr,
        )
        return 1
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("slide-*.png"):
        old.unlink()
    pdf = outdir / f"{pptx.stem}.pdf"
    pdf.unlink(missing_ok=True)
    outdir.mkdir(
        parents=True, exist_ok=True
    )  # soffice writes nothing into a missing --outdir
    # A private profile per run: two soffice runs on one profile drop one conversion.
    with tempfile.TemporaryDirectory(prefix="soffice-profile-") as profile:
        conv = subprocess.run(
            [
                "soffice",
                f"-env:UserInstallation={Path(profile).as_uri()}",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(outdir),
                str(pptx),
            ],
            capture_output=True,
            text=True,
        )
    if conv.returncode:
        print(
            f"error: soffice pdf conversion failed (exit {conv.returncode}): "
            f"{conv.stderr.strip()}",
            file=sys.stderr,
        )
        return 1
    slides = len(Presentation(str(pptx)).slides)
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    pages = next(
        (int(ln.split()[1]) for ln in info.splitlines() if ln.startswith("Pages:")), 0
    )
    if pages != slides:
        print(
            f"error: {pdf} has {pages} page(s), {pptx} has {slides} slide(s)",
            file=sys.stderr,
        )
        return 1
    subprocess.run(
        ["pdftoppm", "-png", "-r", "72", str(pdf), str(outdir / "slide")], check=True
    )
    print(f"render ........ {outdir}/slide-*.png  ({pages} slides)")
    return 0


def contact_sheet(pptx: Path, outdir: Path) -> int:
    """`--render`, then every slide PNG on one labelled sheet, headed by the fonts the fit was
    measured in -- the eye's view of what the gate measured, never a substitute for it."""
    from PIL import Image, ImageDraw

    sub = check_fonts()
    if render(pptx, outdir):
        return 1
    pngs = sorted(outdir.glob("slide-*.png"))
    if not pngs:
        print(f"error: no slide-*.png in {outdir} after render", file=sys.stderr)
        return 1
    cols, tw, pad, label_h, head_h = 4, 320, 12, 18, 40
    with Image.open(pngs[0]) as first:
        th = round(first.height * tw / first.width)
    rows = -(-len(pngs) // cols)
    sheet = Image.new(
        "RGB",
        (cols * (tw + pad) + pad, head_h + rows * (th + label_h + pad) + pad),
        "white",
    )
    d = ImageDraw.Draw(sheet)
    fonts = ", ".join(f"{face} -> {fam}" for face, fam in sub.items())
    d.text(
        (pad, 12),
        f"{pptx.name} · {len(pngs)} slides · measured with {fonts} (parity)",
        fill="black",
    )
    for i, p in enumerate(pngs):
        r, c = divmod(i, cols)
        x, y = pad + c * (tw + pad), head_h + r * (th + label_h + pad)
        with Image.open(p) as im:
            sheet.paste(im.convert("RGB").resize((tw, th)), (x, y + label_h))
        d.text((x, y + 2), f"{i + 1:02d}", fill="black")
        d.rectangle(
            [x, y + label_h, x + tw - 1, y + label_h + th - 1], outline="#999999"
        )
    out = outdir / "contact-sheet.png"
    sheet.save(out)
    print(f"sheet ......... {out}  ({len(pngs)} slides; {fonts})")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--render"]:
        return render(Path(argv[1]), Path(argv[2]))
    if argv[:1] == ["--sheet"]:
        return contact_sheet(Path(argv[1]), Path(argv[2]))
    if argv[:1] == ["--build"]:
        return build_gate(Path(argv[1]), int(argv[2]), Path(argv[3]))
    deck = Path(argv[0])
    rep = audit(deck)
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(json.dumps(rep, indent=1))
    sub = rep["measured_with"]
    print(f"proof ......... {rep['deck']}  ({rep['slides']} slides)")
    print(f"measured with . Calibri -> {sub['Calibri']}, Cambria -> {sub['Cambria']}")
    if (
        sub["Calibri"] not in PARITY["Calibri"]
        or sub["Cambria"] not in PARITY["Cambria"]
    ):
        print("                not metric-compatible: render-fit is an approximation,")
        print("                not a measurement of what PowerPoint will show.")
    by = {}
    for f in rep["findings"]:
        by.setdefault(f["check"], []).append(f)
    for check in ("bounds", "negative-dim"):
        hits = by.get(check, [])
        print(f"{check:<13} {len(hits)} finding(s)")
        for f in hits:
            print(f"    slide {f['slide']:>3}  {f['detail']}  :: {f['what']}")
    if "--pdf" in argv:
        rf = render_fit(Path(argv[argv.index("--pdf") + 1]), Presentation(str(deck)))
        print(f"{'render-fit':<13} {len(rf)} finding(s)")
        for f in rf:
            print(f"    slide {f['slide']:>3}  {f['detail']}  :: {f['what']}")
        ov = text_overlaps(Path(argv[argv.index("--pdf") + 1]), Presentation(str(deck)))
        print(f"{'overlap':<13} {len(ov)} finding(s)")
        for f in ov:
            print(f"    slide {f['slide']:>3}  {f['detail']}  :: {f['what']}")
        if "--strict" in argv and (rf or ov):  # opt-in: render-fit/overlap fail too
            return 1
    else:
        print(f"{'render-fit':<13} (not rendered)")
    return 1 if rep["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
