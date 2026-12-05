#!/usr/bin/env python3
"""File a pass-2 slot return as-is, one `<id>.json` per entry.

No content check here — spec2's audit is the only gate; merge2 only refuses what it cannot file.

    merge2.py <return.json> [--outline content/deck/outline.json] [--out content/deck/slides] [--src-map <path>]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import outline  # noqa: E402
import refs  # noqa: E402


def dump(entry: dict) -> str:
    return json.dumps(entry, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def owed(outline_doc: dict, out: Path) -> list[str]:
    return [
        s["id"]
        for s in outline_doc["slides"]
        if not (out / f"{s['id']}.json").is_file()
    ]


def main(argv: list[str]) -> int:
    usage = "usage: merge2.py <return.json> [--outline <path>] [--out <dir>] [--src-map <path>]"
    try:
        args, outline_arg = outline._pop_opt(list(argv), "--outline")
        args, out_arg = outline._pop_opt(args, "--out")
        args, map_arg = outline._pop_opt(args, "--src-map")
    except IndexError:
        print(usage, file=sys.stderr)
        return 2
    if len(args) != 1:
        print(usage, file=sys.stderr)
        return 2
    src = Path(args[0])
    try:
        ret = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: {src} unreadable as JSON ({e}) - nothing filed", file=sys.stderr)
        return 1
    if not isinstance(ret, dict) or not isinstance(ret.get("slides"), list):
        print(f"error: {src} has no slides[] - nothing filed", file=sys.stderr)
        return 1
    out = Path(out_arg) if out_arg else outline.SLIDES_DIR
    out.mkdir(parents=True, exist_ok=True)
    filed = 0
    for n, entry in enumerate(ret["slides"], 1):
        sid = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(sid, str) or not outline.SLUG_RE.match(sid):
            print(f"entry {n} · no id, not filed")
            continue
        (out / f"{sid}.json").write_text(dump(entry), encoding="utf-8")
        filed += 1
    if isinstance(ret.get("src_map"), dict) and ret["src_map"]:
        map_path = Path(map_arg) if map_arg else refs.SRC_MAP
        outline.merge_src_map(ret["src_map"], map_path)
        print(f"src_map: {len(ret['src_map'])} slugs merged -> {map_path}")
    print(f"filed {filed} -> {out}")
    left = owed(
        outline._load(Path(outline_arg) if outline_arg else outline.OUTLINE_JSON), out
    )
    print(f"owed: {' '.join(left) if left else 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
