"""Structural geometry verifier for the whiteboard forms.

    python3 scripts/deck/geometry.py verify deck.pptx [--min-slides=N]

`--min-slides=N` (default 1) is the vacuity floor: fewer than N slides carrying
any stamped shape is itself a finding, so a deck whose stamps were renamed or
never drawn cannot verify green by being invisible to the checks below.

Stdlib only (zipfile + xml.etree), so it runs without `.venv`. It keys off the shape names
render.py stamps in the four whiteboard drawers (steps_rail, loop_split,
two_paths, flow_verdict):

    node:<form>:<i>            a node; edges may land on it
    node:<form>:<i>:c<j>of<n>  a node that owns whiteboard column j of n
    edge:<form>:<a>:<b>        a connector: its begin must land on node a, its
                               end on node b; '-' skips an end that lands in
                               free space (a loop-back's corner segments)

Per slide that carries any stamped shape it asserts:
    (a) every stamped edge endpoint lands on its named node's box (± TOL_PX);
    (b) every column node sits at col_x_px(j, n) with width col_px(n) -- the
        formula col = (INNER - (N-1)*GUT)/N on the 1600-px grid, scaled by the
        deck's own sldSz (EMU_PER_PX = slide_width / PX_GRID).

Exit 0 with a one-line count; exit 1 naming slide + shape on any finding.
"""

import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grid import PX_GRID, col_px, col_x_px  # noqa: E402  (same directory, not installed)

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}
TOL_PX = 3  # "a few px": Inches()->EMU rounding never costs even one

NODE = re.compile(r"^node:([a-z_0-9]+):(\d+)(?::c(\d+)of(\d+))?$")
EDGE = re.compile(r"^edge:([a-z_0-9]+):(\d+|-):(\d+|-)$")


def parse_shapes(xml_bytes):
    """Every p:sp / p:cxnSp with a name and an a:xfrm, as flat dicts in EMU."""
    root = ET.fromstring(xml_bytes)  # nosec B314  # XML from a pptx this repo built
    out = []
    for kind in ("sp", "cxnSp"):
        for el in root.iter(f"{{{NS['p']}}}{kind}"):
            cnv = el.find(".//p:cNvPr", NS)  # first cNvPr is the shape's own
            xfrm = el.find(".//a:xfrm", NS)
            if cnv is None or xfrm is None:
                continue
            off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
            if off is None or ext is None:
                continue
            out.append(
                {
                    "name": cnv.get("name", ""),
                    "x": int(off.get("x")),
                    "y": int(off.get("y")),
                    "cx": int(ext.get("cx")),
                    "cy": int(ext.get("cy")),
                    "flipH": xfrm.get("flipH") == "1",
                    "flipV": xfrm.get("flipV") == "1",
                }
            )
    return out


def endpoints(sh):
    """(begin, end) of a connector in EMU: the xfrm box corners, un-flipped."""
    x, y, cx, cy = sh["x"], sh["y"], sh["cx"], sh["cy"]
    begin = (x + cx if sh["flipH"] else x, y + cy if sh["flipV"] else y)
    end = (x if sh["flipH"] else x + cx, y if sh["flipV"] else y + cy)
    return begin, end


def verify(path, min_slides=1):
    findings = []
    n_slides = n_nodes = n_edges = 0
    with zipfile.ZipFile(path) as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))  # nosec B314  # own pptx
        epx = int(pres.find("p:sldSz", NS).get("cx")) / PX_GRID  # EMU per grid px
        tol = TOL_PX * epx
        slides = sorted(
            (n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.search(r"\d+", n).group()),
        )
        for sname in slides:
            num = int(re.search(r"\d+", sname).group())
            nodes, cols, edges = {}, [], []
            for sh in parse_shapes(z.read(sname)):
                m = NODE.match(sh["name"])
                if m:
                    nodes[(m.group(1), int(m.group(2)))] = sh
                    if m.group(3) is not None:
                        cols.append((sh, int(m.group(3)), int(m.group(4))))
                    continue
                m = EDGE.match(sh["name"])
                if m:
                    edges.append((sh, m.group(1), m.group(2), m.group(3)))
            if not nodes and not edges:
                continue
            n_slides += 1
            n_nodes += len(nodes)
            n_edges += len(edges)
            for sh, j, n in cols:
                want_x, want_w = col_x_px(j, n) * epx, col_px(n) * epx
                if abs(sh["x"] - want_x) > tol:
                    findings.append(
                        f"slide {num} shape {sh['name']}: column left off the "
                        f"formula by {abs(sh['x'] - want_x) / epx:.1f}px"
                    )
                if abs(sh["cx"] - want_w) > tol:
                    findings.append(
                        f"slide {num} shape {sh['name']}: column width off the "
                        f"formula by {abs(sh['cx'] - want_w) / epx:.1f}px"
                    )
            for sh, form, a, b in edges:
                for want, (ex, ey) in zip((a, b), endpoints(sh)):
                    if want == "-":
                        continue
                    node = nodes.get((form, int(want)))
                    if node is None:
                        findings.append(
                            f"slide {num} shape {sh['name']}: no node:{form}:{want} on the slide"
                        )
                        continue
                    inside_x = node["x"] - tol <= ex <= node["x"] + node["cx"] + tol
                    inside_y = node["y"] - tol <= ey <= node["y"] + node["cy"] + tol
                    if not (inside_x and inside_y):
                        findings.append(
                            f"slide {num} shape {sh['name']}: endpoint misses node:{form}:{want}"
                        )
    # A verifier that saw nothing verified nothing: fewer stamped slides than the
    # caller promised (--min-slides) is a finding, so a
    # renamed stamp or a drawer that stopped stamping cannot green this vacuously.
    if n_slides < min_slides:
        findings.append(
            f"geometry: only {n_slides} stamped slide(s), expected >= {min_slides}"
        )
    if findings:
        for f in findings:
            print(f)
        return 1
    print(
        f"geometry ............. {n_slides} slide(s), {n_nodes} node(s), {n_edges} edge(s): "
        "columns on the formula, every stamped endpoint on its node"
    )
    return 0


def main(argv):
    usage = "usage: geometry.py verify deck.pptx [--min-slides=N]"
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = [a for a in argv[1:] if a.startswith("--")]
    min_slides = 1
    for f in flags:
        if f.startswith("--min-slides="):
            min_slides = int(f.split("=", 1)[1])
        else:
            print(usage)
            return 2
    if len(args) != 2 or args[0] != "verify":
        print(usage)
        return 2
    return verify(args[1], min_slides)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
