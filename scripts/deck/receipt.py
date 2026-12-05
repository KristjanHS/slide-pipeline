#!/usr/bin/env python3
"""Reconcile a deck spec against the render receipt (stdlib only, no python-pptx).

Usage:
  receipt.py reconcile spec.json receipt.json

`render.py` writes `<out>.receipt.json` beside every deck it draws: one entry per slide,
in order, with the form the dispatch selected and `drawer_shapes` counting only the shapes
that drawer added (page chrome excluded). Reconcile exits 0 when every spec slide's declared form matches the
drawer invoked at the same index AND every form-carrying slide's (`carries_form`: atom,
text_visual, visual) drawer added at least one shape AND every store-mapped atom slide (spec `source`) had its provenance footer drawn
(receipt `source` equal) AND every keyed atom slide (spec `session_ctx`) had its authoring-cost
column drawn (receipt `session_ctx` equal, and no column drawn without one); it exits 1 naming
each slide whose form is missing or differs, whose drawer never ran or added 0 shapes, whose
source footer or context column is absent, whose media slide drew no picture, or when the two slide counts disagree.
"""

import json
import sys
from pathlib import Path


def carries_form(entry: dict) -> bool:
    """True when the slide's drawer IS the form its `visual` names (atom, text_visual,
    visual); a hole keeps the visual the old path refused and draws todo_slide instead."""
    return "visual" in entry and entry.get("kind") != "hole"


def declared_form(entry: dict) -> str:
    """What the spec says this slide draws: the visual's form for a form-carrying slide, the
    kind itself for every page/divider/todo/hole/build/statement/quote/compare slide. Within one render the receipt's
    `form` is stamped off the same spec entry the dispatch read, so the form arm is no
    independent witness of the drawing -- it catches a receipt gone stale against a
    re-emitted spec, and the count arm catches slide drift; a drawer that never ran or
    drew nothing is caught only by `drawn`/`drawer_shapes`."""
    if carries_form(entry):
        return entry["visual"]["form"]
    return entry["kind"]


def reconcile(spec_path: str, receipt_path: str) -> int:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    slides = spec["slides"]
    problems = []
    if len(slides) != len(receipt):
        problems.append(
            f"slide count: spec has {len(slides)}, receipt has {len(receipt)}"
        )
    for i, entry in enumerate(slides):
        want = declared_form(entry)
        who = entry.get("stem") or entry.get("kind", "?")
        if i >= len(receipt):
            problems.append(f"slide {i} ({who}): form {want!r} missing from receipt")
            continue
        row = receipt[i]
        got = row.get("form")
        if got != want:
            problems.append(
                f"slide {i} ({who}): spec declares {want!r}, receipt drew {got!r}"
            )
        elif entry.get("kind") == "media" and not row.get("drawer_shapes"):
            problems.append(f"slide {i} ({who}): media slide drew no picture")
        # A form-carrying slide owes shapes from its DRAWER, not just page chrome: a
        # drawer patched into a no-op still returns, so the zero is the only witness.
        elif carries_form(entry):
            if not row.get("drawn"):
                problems.append(f"slide {i} ({who}): no drawer ran (drawn false)")
            elif row.get("drawer_shapes", 0) == 0:
                problems.append(
                    f"slide {i} ({who}): drawer {got!r} added 0 shapes -- page chrome only"
                )
            # Number provenance: a store-mapped entry owes the footer
            # line, and the receipt's `source` is the store the footer DREW -- a spec
            # `source` with no matching receipt value is a slide whose numbers went out
            # with their store unnamed.
            else:
                if entry.get("source") and row.get("source") != entry["source"]:
                    problems.append(
                        f"slide {i} ({who}): store-mapped ({entry['source']}) but no source "
                        f"footer drawn (receipt source {row.get('source')!r})"
                    )
                # Authoring cost: the spec stamps the column text an atom's
                # `session_cost` key resolved to, and the receipt carries what the renderer
                # DREW. Both directions red -- a stamp the drawing dropped ships a keyed slide
                # with no column, and a column under no stamp is text the renderer invented.
                stamped, drew = entry.get("session_ctx"), row.get("session_ctx")
                if stamped and drew != stamped:
                    problems.append(
                        f"slide {i} ({who}): keyed ({stamped!r}) but no context column "
                        f"drawn (receipt session_ctx {drew!r})"
                    )
                elif drew and not stamped:
                    problems.append(
                        f"slide {i} ({who}): context column {drew!r} drawn under no spec stamp"
                    )
    if problems:
        print(f"RECEIPT MISMATCH ({len(problems)}): the drawing left the spec")
        for p in problems:
            print(f"  {p}")
        return 1
    print(f"receipt ............. {len(slides)} slide(s), every declared form drawn")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] != ["reconcile"] or len(sys.argv) != 4:
        print("usage: receipt.py reconcile spec.json receipt.json", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(reconcile(sys.argv[2], sys.argv[3]))
