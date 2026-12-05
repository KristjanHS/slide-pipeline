#!/usr/bin/env python3
"""Merge one pass-2 return into the authored store, or refuse it whole.

Usage: pass2_merge.py <pack> <return.json>

The return is one turn's answer for the fused `deck` pack: a JSON object keyed by atom stem or
skeleton id, plus its `deck_set`. A bad set, a stray, an unknown form or a malformed stem list
writes NOTHING; a short return merges what came back, names the still-owed stems on stdout, and
exits non-zero.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import content_root  # noqa: E402  (same directory, not installed)

PARSED = content_root.ROOT / "dist" / "parsed.json"

from build_spec import (  # noqa: E402  (same directory)
    ANCHORS,
    AUTHORED,
    DECK_SET,
    DECK_SET_KEY,
    SKELETON,
    apply_set,
    load_authored,
    load_set,
    set_refusals,
)
from forms import catalog  # noqa: E402  (same directory, not installed)
from packs import (  # noqa: E402
    FUSED_PACK,
    context_manifest,
    skeleton_atoms,
    skeleton_context,
)

# The keys a pass-2 turn owns; every other key of an authored entry survives the merge.
FIELDS = ("body", "visual", "handoff")
# A returned skeleton id MAY carry any of these -- a bridge/callback owns
# title/notes/anchors, a thread owns line/toward. The merge OVERLAYS only the keys the return
# actually carries onto the original entry: an unreturned structural field survives untouched (a
# short `{body, visual}` return does not strip the original's title/notes/anchors/line/toward),
# and `kind` -- absent from this list -- is never overwritten either.
SKELETON_FIELDS = (
    "body",
    "visual",
    "handoff",
    "title",
    "notes",
    "anchors",
    "line",
    "toward",
)
SKELETON_IDS = ("bridge--", "callback--", "thread--")
# Admitted non-stem keys: declared shape pairs (validated, written nowhere) and the set.
SAME_SHAPE = "same_shape"
NON_STEM = (SAME_SHAPE, DECK_SET_KEY)
# The stem lists a cut empties from; each keeps at least this many or the entry is re-owed.
STEM_LISTS = ("anchors", "toward")


def set_path(directory: Path) -> Path:
    return directory.parent / DECK_SET.name


def stripped(sid: str, entry: dict, cut: set) -> tuple[dict, bool]:
    """`entry` with every cut stem out of its stem lists, and whether one fell below its need."""
    need = {"anchors": ANCHORS.get(sid.split("--")[0], 0), "toward": 1}
    lists = {
        k: [x for x in entry[k] if x not in cut]
        for k in STEM_LISTS
        if isinstance(entry.get(k), list)
    }
    return {**entry, **lists}, any(len(v) < need[k] for k, v in lists.items())


def resolve_set(ret: dict, directory: Path | None):
    """The returned set, else the stored one beside `directory`, else None."""
    if DECK_SET_KEY in ret:
        return ret[DECK_SET_KEY]
    return load_set(set_path(directory or AUTHORED))


def owed_stems(pack: str, parsed: list, deck_set: dict | None = None) -> list[str]:
    """Every atom body, connective AND thread, off the manifest over the APPLIED set.
    Any pack but FUSED_PACK refuses."""
    if pack != FUSED_PACK:
        raise SystemExit(f"unknown pack: {pack} (only {FUSED_PACK!r} is authored)")
    live = apply_set(parsed, deck_set)
    manifest = context_manifest(pack, skeleton_atoms(live), skeleton_context(live))
    return [s["id"] for s in manifest["slides_owed"]] + manifest["threads_owed"]


def refusals(pack: str, ret: dict, owed: list[str], origin: dict) -> list[str]:
    """Every reason to write NOTHING: strays, unknown forms, no-holding-file. A short return is
    no refusal (still_owed reports the gap)."""
    forms = {f for f, _, _ in catalog()}
    entries = {sid: e for sid, e in ret.items() if sid not in NON_STEM}
    problems = [f"{sid}: not owed by pack {pack}" for sid in entries if sid not in owed]
    problems += [
        f"{sid}: no authored file holds this stem"
        for sid in entries
        if sid in owed and sid not in origin and not sid.startswith(SKELETON_IDS)
    ]
    problems += [
        f"{SAME_SHAPE}: {stem} is not owed by pack {pack}"
        for pair in (ret.get(SAME_SHAPE) or [])
        for stem in pair
        if stem not in owed
    ]
    problems += [
        f"{sid}: {k} is not a list of stems"
        for sid, e in entries.items()
        if sid.startswith(SKELETON_IDS)
        for k in STEM_LISTS
        if k in e
        and not (isinstance(e[k], list) and all(isinstance(x, str) for x in e[k]))
    ]
    return problems + [
        f"{sid}: form {(e.get('visual') or {}).get('form')!r} is not in forms.catalog()"
        for sid, e in entries.items()
        if sid in owed
        and not sid.startswith(SKELETON_IDS)
        and (e.get("visual") or {}).get("form") not in forms
    ]


def still_owed(
    pack: str, ret: dict, parsed: list, directory: Path | None = None
) -> list[str]:
    """The owed stems this return did NOT carry, or carried but the strip left short -- named on
    stdout by main so a short return exits non-zero without discarding what did come back."""
    deck_set = resolve_set(ret, directory)
    cut = set((deck_set or {}).get("cut") or [])
    stored, _ = load_authored(directory or AUTHORED)
    returned = {
        s
        for s, e in ret.items()
        if s not in NON_STEM
        and not (
            s.startswith(SKELETON_IDS)
            and stripped(s, {**stored.get(s, {}), **e}, cut)[1]
        )
    }
    return [s for s in owed_stems(pack, parsed, deck_set) if s not in returned]


def merge(
    pack: str, ret: dict, parsed: list, directory: Path | None = None
) -> list[str]:
    """Audit the set, then the return against the manifest over it; only clean, write each stem
    into the authored file that HOLDS it (a new skeleton id into SKELETON). Returns the hard
    refusals (write nothing); a short return still writes its subset and returns []."""
    directory = directory or AUTHORED
    deck_set = resolve_set(ret, directory)
    if deck_set is None:
        return [f"{DECK_SET_KEY}: none returned and none stored"]
    problems = set_refusals(deck_set, parsed)
    if problems:
        return problems
    _, origin = load_authored(directory)
    problems = refusals(pack, ret, owed_stems(pack, parsed, deck_set), origin)
    if problems:
        return problems
    cut = set(deck_set["cut"])
    atoms = {sid: e for sid, e in ret.items() if sid not in NON_STEM}
    target = {sid: origin.get(sid) or SKELETON for sid in atoms}
    for name in sorted(set(target.values())):
        path = directory / name
        entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        for sid in [s for s in atoms if target[s] == name]:
            returned = atoms[sid]
            if sid.startswith(SKELETON_IDS):
                # Overlay only the returned structural keys onto the ORIGINAL, so an unreturned
                # title/notes/anchors/line/toward survives; `kind` is never overwritten. The
                # MERGED entry is stripped, so a stored list naming a cut stem loses it too.
                merged = {
                    **entries.get(sid, {"kind": sid.split("--")[0]}),
                    **{k: returned[k] for k in SKELETON_FIELDS if k in returned},
                }
                entries[sid] = stripped(sid, merged, cut)[0]
            else:
                kept = {k: v for k, v in entries[sid].items() if k not in FIELDS}
                entries[sid] = {
                    **kept,
                    **{k: returned[k] for k in FIELDS if k in returned},
                }
        path.write_text(
            json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    if DECK_SET_KEY in ret:
        set_path(directory).write_text(
            json.dumps(deck_set, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return []


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        raise SystemExit("usage: pass2_merge.py <pack> <return.json>")
    parsed = json.loads(PARSED.read_text(encoding="utf-8"))
    ret = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    problems = merge(argv[0], ret, parsed)
    for p in problems:
        print(f"REFUSED {argv[0]} :: {p}", file=sys.stderr)
    if problems:
        return 1
    n = len([s for s in ret if s not in NON_STEM])
    print(f"merged {n} atom(s) from pack {argv[0]} into the authored store")
    # a short return: the subset is merged above, the gap is named here and
    # the run still exits non-zero so the remaining stems are re-authored.
    still = still_owed(argv[0], ret, parsed)
    if still:
        print(f"still owed by pack {argv[0]}: {' '.join(still)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
