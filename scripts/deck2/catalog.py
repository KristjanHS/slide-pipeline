#!/usr/bin/env python3
"""Every content/atoms/ file as one deck2 slide, for picking additions to the deck.

    catalog.py [--out dist/atom-catalog]

Writes <out>/outline.json + <out>/slides/ + <out>/media.json, runs spec2 over them, then <out>/index.md (slide # ·
atom · rung · slot · in deck (cited by the current outline) · audit count). Exit 1 on a spec2 refusal or a missing atom slide.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "deck"))
sys.path.insert(0, str(HERE))

import content_root  # noqa: E402
import outline  # noqa: E402
import refs  # noqa: E402
import spec2  # noqa: E402

ATOMS = content_root.ROOT / "content/atoms"
AUTHORED = content_root.ROOT / "content/deck/authored"
OUT = content_root.ROOT / "dist/atom-catalog"
FRONT = re.compile(r"\s*---\n(.*?)\n---\n", re.S)


def load_atoms(atoms_dir: Path = ATOMS) -> dict[str, tuple[dict, str]]:
    """stem -> (frontmatter, full text)."""
    out = {}
    for p in sorted(Path(atoms_dir).glob("*.md")):
        text = p.read_text(encoding="utf-8")
        m = FRONT.match(text)
        if not m:
            raise ValueError(f"atom {p.stem}: no frontmatter")
        out[p.stem] = (yaml.safe_load(m.group(1)), text)
    return out


def authored_visuals(authored_dir: Path = AUTHORED) -> dict[str, dict]:
    """atom key -> its v1 `visual` {form, params}, first file (sorted) wins."""
    out: dict[str, dict] = {}
    for p in sorted(Path(authored_dir).glob("*.json")):
        for key, entry in json.loads(p.read_text(encoding="utf-8")).items():
            v = entry.get("visual") if isinstance(entry, dict) else None
            if key not in out and isinstance(v, dict) and v.get("form"):
                out[key] = {"form": v["form"], "params": v.get("params") or {}}
    return out


def build(
    atoms: dict[str, tuple[dict, str]],
    visuals: dict[str, dict],
    slot_order: list[str],
    brief_version,
) -> tuple[dict, dict[str, dict]]:
    """(outline doc, slide id -> filed slide): one slide per atom, id = the atom stem."""

    def rank(stem: str):
        fm = atoms[stem][0]
        return (slot_order.index(fm["slot"]), fm.get("order", 0), stem)

    rows, files = [], {}
    for stem in sorted(atoms, key=rank):
        fm, text = atoms[stem]
        cite = f"atom:{stem}"
        kind = "visual" if stem in visuals else "quote"
        rows.append(
            {
                "id": stem,
                "slot": fm["slot"],
                "section": fm.get("section"),
                "kind": kind,
                "title": fm["title"],
                "claim": fm["title"],
                "key_line": None,
                "cites": [cite],
            }
        )
        f = {"id": stem, "kind": kind, "title": fm["title"], "cites": [cite]}
        f["notes"] = list(fm.get("notes") or [])
        if kind == "visual":
            f["visual"] = visuals[stem]
        else:
            src = fm.get("quote_from") or fm.get("quote_source") or ""
            f["quote"] = {"source": str(src), "text": spec2.evidence(text)}
        files[stem] = f
    return {"brief_version": brief_version, "slides": rows}, files


def deck_atoms() -> set[str]:
    """Atom stems any outline row, filed slide or the media slide cites."""
    rows = {r.get("id"): r for r in refs.load_index() if isinstance(r, dict)}
    docs = [
        outline._load(outline.OUTLINE_JSON)["slides"],
        [outline._load(spec2.MEDIA_JSON)],
    ]
    docs.append(
        [json.loads(p.read_text()) for p in sorted(outline.SLIDES_DIR.glob("*.json"))]
    )
    out = set()
    for doc in docs:
        for s in doc:
            for c in s.get("cites") or []:
                ref = spec2.ref_of(c, rows) or c
                if ref.startswith("atom:"):
                    out.add(ref[len("atom:") :])
    return out


def index_md(spec: dict, atoms: dict, in_deck: set[str], audit: Counter) -> str:
    lines = [
        "# atom catalog — slide # is the zero-padded number in dist/atom-catalog/slide-*.png",
        "",
        "| # | atom | rung | slot | in deck | audit |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    width = len(str(len(spec["slides"])))  # pdftoppm pads to the last page's digits
    for n, s in enumerate(spec["slides"], 1):
        if s.get("id") in atoms:
            fm = atoms[s["id"]][0]
            used = "yes" if s["id"] in in_deck else "no"
            lines.append(
                f"| {n:0{width}d} | `{s['id']}` | {fm['rung']} | {fm['slot']} | {used} | {audit[s['id']]} |"
            )
    return "\n".join(lines) + "\n"


def missing_slides(spec: dict, atoms: dict) -> list[str]:
    """Atom stems with no filed (non-`todo`) slide in the assembled spec."""
    filed = {s.get("id") for s in spec["slides"] if s.get("kind") != "todo"}
    return sorted(set(atoms) - filed)


def main(argv: list[str]) -> int:
    args, out = outline._pop_opt(list(argv), "--out")
    if args:
        print("usage: catalog.py [--out <dir>]", file=sys.stderr)
        return 2
    out = Path(out or OUT)
    ctx = outline.CONTEXT_JSON
    if not ctx.is_file():
        print(f"error: no {ctx} - {outline.PACK2_HINT}", file=sys.stderr)
        return 1
    atoms = load_atoms()
    doc, files = build(
        atoms,
        authored_visuals(),
        outline.slot_ids(),
        outline._load(ctx).get("brief_version"),
    )
    slides_dir, spec_path = out / "slides", out / "spec.json"
    shutil.rmtree(slides_dir, ignore_errors=True)
    slides_dir.mkdir(parents=True)
    spec_path.unlink(missing_ok=True)
    (out / "outline.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    for sid, f in files.items():
        (slides_dir / f"{sid}.json").write_text(
            json.dumps(f, indent=1, ensure_ascii=False)
        )
    # media.json's `after` names a deck outline id; the catalog's ids are atom stems, so the
    # media slide goes to its slot's end.
    media = {k: v for k, v in outline._load(spec2.MEDIA_JSON).items() if k != "after"}
    (out / "media.json").write_text(json.dumps(media, indent=1, ensure_ascii=False))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        spec2.main(
            ["--outline", str(out / "outline.json"), "--slides", str(slides_dir)]
            + ["--out", str(spec_path), "--yield", str(out / "yield.md")]
            + ["--media", str(out / "media.json")]
        )
    report = buf.getvalue()
    print(report, end="")
    if not spec_path.is_file():
        print("error: spec2 refused the catalog - nothing to render", file=sys.stderr)
        return 1
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if gone := missing_slides(spec, atoms):
        print(f"error: no filed slide for {len(gone)} atoms: {gone}", file=sys.stderr)
        return 1
    got = len(atoms)
    audit = Counter(ln.split(" · ", 1)[0] for ln in report.splitlines() if " · " in ln)
    (out / "index.md").write_text(index_md(spec, atoms, deck_atoms(), audit))
    flagged = sum(1 for a in atoms if audit[a])
    print(f"wrote {out / 'index.md'}: {got} atom slides, {flagged} with audit problems")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
