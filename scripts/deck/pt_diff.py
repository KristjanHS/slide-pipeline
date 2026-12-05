#!/usr/bin/env python3
"""Per-shape point-size report between two builds of one deck: the pt change pptx_same.py can
only call DIFFERS. Exit 1 when the shape counts differ, never on a pt change.

    pt_diff.py <old.pptx | REV:path> <new.pptx>
"""

import io
import subprocess
import sys

from pptx import Presentation


def load(arg: str):
    if ":" in arg:
        data = subprocess.run(
            ["git", "show", arg], capture_output=True, check=True
        ).stdout
        return Presentation(io.BytesIO(data))
    return Presentation(arg)


def sizes(prs) -> list[list[tuple[str, float | None, int]]]:
    """Per slide, per shape: (name, max run pt, left margin EMU)."""
    out = []
    for slide in prs.slides:
        row = []
        for shp in slide.shapes:
            pts, margin = [], None
            if shp.has_text_frame:
                margin = shp.text_frame.margin_left
                pts = [
                    r.font.size.pt
                    for p in shp.text_frame.paragraphs
                    for r in p.runs
                    if r.font.size
                ]
            row.append((shp.name, max(pts) if pts else None, margin))
        out.append(row)
    return out


def main(old: str, new: str) -> int:
    a, b = sizes(load(old)), sizes(load(new))
    if [len(s) for s in a] != [len(s) for s in b]:
        print(
            f"shape counts differ: {sum(map(len, a))} vs {sum(map(len, b))} over {len(a)} vs {len(b)} slides"
        )
        return 1
    changed = 0
    for i, (sa, sb) in enumerate(zip(a, b)):
        for (name, pa, ma), (_, pb, mb) in zip(sa, sb):
            if pa != pb or ma != mb:
                changed += 1
                tight = "  margins tight" if ma and not mb else ""
                print(
                    f"slide {i} {name}: {pa:g} → {pb:g} pt{tight}"
                    if pa and pb
                    else f"slide {i} {name}: {pa} → {pb}{tight}"
                )
    print(f"total: {changed} shape(s) changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
