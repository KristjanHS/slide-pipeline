#!/usr/bin/env python3
"""The pass-1 outline's slot ids, section grammar and refusals.

`problems` is the refusal list over `{brief_version, slides[], dividers, summary, src_map?}`; every
cite resolves (`refs.resolve`); `freeze` writes the slot-ordered outline, merging `src_map` into the map.
Stdlib only; `deck.json` is read at call time so a test can hand in its own copy.

    outline.py validate <outline.json> [--context <deck2.context.json>] [--brief <path>] [--src-map <path>]
    outline.py freeze <return.json> [--context ...] [--brief ...] [--src-map ...] [--out content/deck/outline.json]

`freeze` also writes `outline.context.json` beside `--out`: the tracked copy of the (gitignored)
context the outline was validated against, so `test_real_outline` runs on every clone.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "deck"))
sys.path.insert(0, str(HERE))

import build_spec  # noqa: E402
import content_root  # noqa: E402
import kinds  # noqa: E402
import narrative  # noqa: E402
import packs  # noqa: E402
import refs  # noqa: E402
from refs import REF_RE  # noqa: E402  (one grammar, extended here, never re-typed)

DECK_JSON = content_root.ROOT / "content/deck.json"
CONTEXT_JSON = packs.OUT / "deck2.context.json"
# The one "how do I get a pack" hint: pack2 needs parsed.json, and only its default outdir is read here.
PACK2_HINT = (
    f"run scripts/deck2/pack2.py <parsed.json> - with no outdir it writes"
    f" {packs.OUT.relative_to(content_root.ROOT)}/, the default read here;"
    " `make sample-full` shows the deck-bundle.py -> parse_deck.py -> pack2.py chain"
)
OUTLINE_JSON = content_root.ROOT / "content/deck/outline.json"
SLIDES_DIR = content_root.ROOT / "content/deck/slides"
CONTEXT_SIBLING = (
    "outline.context.json"  # freeze's tracked copy of the context it validated
)
NO_BRIEF = "no brief under content/deck/narrative/ - write one first"
TOP_KEYS = ("brief_version", "slides", "dividers", "summary")
SLIDE_KEYS = ("id", "slot", "section", "kind", "title", "claim", "key_line", "cites")
ID_RE = re.compile(r"^(?P<slot>[a-z0-9-]+?)-(?P<n>\d\d)(?P<sub>[a-z])?$")
# `open-00a`: an insert; skips the 01..N count, its number must be 00..N
# `locate-02a…f` with no plain `locate-02`: a family, holding number 02 in the 01..N ids
assert REF_RE.pattern.endswith(")$"), REF_RE.pattern
OUTLINE_SECTION_RE = re.compile(
    REF_RE.pattern[:-2]
    + r"|index:[a-z0-9-]+|brief:key_lines\[(?P<kl>\d+)\]|brief:speaker\.(?P<sp>[a-z_]+))$"
)
SLUG_RE = re.compile(r"^[a-z0-9-]+$")
# the five composed kinds: kinds.KINDS rows that are composed, unaudited by build_spec and
# carry no atom evidence line (statement, text_visual, quote, visual, compare).
KINDS = tuple(
    k for k, v in kinds.KINDS.items() if v.composed and not v.policy and not v.evidence
)


def _slots(deck_json: Path) -> list[dict]:
    return json.loads(Path(deck_json).read_text(encoding="utf-8"))["slots"]


def slot_ids(deck_json: Path = DECK_JSON) -> list[str]:
    """The deck.json slot ids, in running order."""
    return [s["id"] for s in _slots(deck_json)]


def slot_sections(deck_json: Path = DECK_JSON) -> dict[str, list[str]]:
    """Per slot, its section ids in deck order ([] for a slot with none)."""
    return {
        s["id"]: [x["id"] for x in s.get("sections", [])] for s in _slots(deck_json)
    }


def src_problems(ret_map, map_path) -> tuple[list[str], dict | Path]:
    """(problems, what a `src:` cite resolves against): map ∪ `ret_map` as {slug: path}, or the
    absent map's path so the cite reds 'map absent'. A slug the map holds elsewhere is a refusal."""
    if not isinstance(ret_map, dict) or not all(
        isinstance(k, str) and SLUG_RE.match(k) and isinstance(v, str)
        for k, v in ret_map.items()
    ):
        return ["src_map: must be {slug: path} strings"], Path(map_path)
    if not Path(map_path).is_file():
        return [], Path(map_path)
    held = {
        k: refs._map_path(v)
        for k, v in json.loads(Path(map_path).read_text(encoding="utf-8")).items()
    }
    bad = [
        f"src_map: {k!r} already mapped to {held[k]!r}, not {v!r}"
        for k, v in ret_map.items()
        if k in held and held[k] != v
    ]
    return bad, held | ret_map


def speaker_text(brief: dict, key: str) -> str:
    """`brief.speaker[key]` as text ('' when absent or null); a cited part reads its `text`."""
    v = (brief.get("speaker") or {}).get(key) if isinstance(brief, dict) else None
    v = v.get("text") if isinstance(v, dict) else v
    return v.strip() if isinstance(v, str) else ""


def cite_problem(
    c: str,
    rows: dict,
    n_key_lines: int,
    src,
    tracked_only: bool = False,
    brief: dict | None = None,
    **kw,
) -> str | None:
    """None when cite `c` resolves; an `index:` cite needs the row AND its ref to resolve.
    `tracked_only` passes a `src:`/`commit:` ref unresolved — the gate's HEAD copy has neither."""
    m = OUTLINE_SECTION_RE.match(c)
    if m and m.group("kl") is not None:
        k = int(m.group("kl"))
        return None if k < n_key_lines else f"past the brief's {n_key_lines} key_lines"
    if m and m.group("sp") is not None:
        k = m.group("sp")
        if k not in narrative.SPEAKER_KEYS:
            return f"speaker.{k} not in {narrative.SPEAKER_KEYS}"
        return None if speaker_text(brief or {}, k) else f"brief has no speaker.{k}"
    if c.startswith("index:"):
        row = rows.get(c[len("index:") :])
        if row is None:
            return "not in index"
        c = row.get("ref") if isinstance(row.get("ref"), str) else ""
    if tracked_only and c and not refs.is_tracked(c):
        return None
    return refs.resolve(c, src_map=src, **kw)


def _slide_problems(
    i: int, s, rng: dict, secs: dict, n_key_lines: int, seen: set, resolve
) -> list[str]:
    sid = s.get("id") if isinstance(s, dict) else None
    tag = sid if isinstance(sid, str) and sid else f"slides[{i}]"
    if not isinstance(s, dict):
        return [f"{tag} · not an object"]
    bad = [f"{tag} · missing key: {k}" for k in SLIDE_KEYS if k not in s]
    if bad:
        return bad
    sid, slot = s["id"], s["slot"]
    if not isinstance(sid, str):
        return [f"{tag} · id not a string: {sid!r}"]
    if slot not in rng:
        bad.append(f"{tag} · unknown slot: {slot!r}")
    m = ID_RE.match(sid)
    if not m:
        bad.append(f"{tag} · id not {ID_RE.pattern}: {sid!r}")
    elif m.group("slot") != slot:
        bad.append(f"{tag} · id prefix {m.group('slot')!r} ≠ slot {slot!r}")
    if sid in seen:
        bad.append(f"{tag} · duplicate id")
    seen.add(sid)
    if s["section"] is not None:
        if slot in secs and not secs[slot]:
            bad.append(f"{tag} · section {s['section']!r} on a slot with no sections")
        elif slot in secs and s["section"] not in secs[slot]:
            bad.append(f"{tag} · section {s['section']!r} not in {secs[slot]}")
    if s["kind"] not in KINDS:
        bad.append(f"{tag} · unknown kind: {s['kind']!r} (one of {', '.join(KINDS)})")
    for k in ("title", "claim"):
        if not isinstance(s[k], str) or not s[k].strip():
            bad.append(f"{tag} · empty {k}")
    cites = s["cites"]
    if not isinstance(cites, list) or not cites:
        bad.append(f"{tag} · empty cites")
    else:
        for c in cites:
            if not isinstance(c, str) or not OUTLINE_SECTION_RE.match(c):
                bad.append(f"{tag} · cites {c!r} fails the section-id grammar")
            elif (p := resolve(c)) is not None:
                bad.append(f"{tag} · cites {c!r}: {p}")
    kl = s["key_line"]
    if not isinstance(kl, int) or isinstance(kl, bool) or kl not in range(n_key_lines):
        bad.append(f"{tag} · key_line {kl!r} not in range({n_key_lines})")
    return bad


def problems(
    outline: dict,
    context: dict,
    brief: dict,
    deck_json: Path = DECK_JSON,
    index: list | None = None,
    src_map: Path = refs.SRC_MAP,
    tracked_only: bool = False,
    ordered: bool = True,
    **kw,
) -> list[str]:
    """Every refusal, one line each, `id · problem` where a slide id exists; [] is green.
    `index` defaults to the tracked hint index; `kw` (projects, root) reaches `refs.resolve`.
    `ordered` refuses a slot whose list order of `(n, sub)` descends; `freeze` passes False, then sorts."""
    bad = [f"missing required key: {k}" for k in TOP_KEYS if k not in outline]
    if bad:
        return bad
    rng, secs = slot_ids(deck_json), slot_sections(deck_json)
    ret_map = outline.get("src_map", {})
    bad, src = src_problems(ret_map, src_map)
    rows = refs.load_index() if index is None else index
    by_id = {r.get("id"): r for r in rows if isinstance(r, dict)}
    n_key_lines = len(brief.get("key_lines") or [])

    def resolve(c: str) -> str | None:
        return cite_problem(c, by_id, n_key_lines, src, tracked_only, brief, **kw)

    if brief.get("version") != context.get("brief_version"):
        bad.append(
            f"brief v{brief.get('version')} ≠ context v{context.get('brief_version')}"
            f" - {PACK2_HINT}"
        )
    if outline["brief_version"] != context.get("brief_version"):
        bad.append(
            f"brief_version {outline['brief_version']!r} ≠ context"
            f" {context.get('brief_version')!r}"
        )
    slides = outline["slides"]
    if not isinstance(slides, list):
        return bad + ["slides: not a list"]
    seen: set = set()
    numbers: dict[str, list[int]] = {slot: [] for slot in rng}
    inserts: dict[str, list[tuple[str, int]]] = {slot: [] for slot in rng}
    order: dict[str, list[tuple[tuple[int, str], str]]] = {slot: [] for slot in rng}
    served: set[int] = set()
    for i, s in enumerate(slides):
        bad += _slide_problems(i, s, rng, secs, n_key_lines, seen, resolve)
        if isinstance(s, dict) and s.get("slot") in numbers:
            if isinstance(s.get("id"), str) and (m := ID_RE.match(s["id"])):
                n = int(m.group("n"))
                order[s["slot"]].append(((n, m.group("sub") or ""), s["id"]))
                if m.group("sub"):
                    inserts[s["slot"]].append((s["id"], n))
                else:
                    numbers[s["slot"]].append(n)
            served.add(s.get("key_line"))
    # No slide-count gate per slot or section: the user selects what fits the time.
    for slot in rng:
        # A family (>= 2 lettered ids, no plain one: `locate-02a…f`) holds its number in the
        # 01..N ids; every other insert (`open-00a`, `open-03a`) sits beside a held number.
        lettered = [n for _, n in inserts[slot]]
        family = {
            n
            for n in lettered
            if n and lettered.count(n) > 1 and n not in numbers[slot]
        }
        held = sorted(numbers[slot] + list(family))
        if held != list(range(1, len(held) + 1)):
            bad.append(f"{slot} · ids not 01..{len(held):02d}")
        top = len(held)
        bad += [
            f"{sid} · insert past {slot}-{top:02d}"
            for sid, n in inserts[slot]
            if n > top
        ]
        seq = order[slot]
        bad += [
            f"{sid} · out of id order after {prev}"
            for (pk, prev), (k, sid) in zip(seq, seq[1:])
            if ordered and k < pk
        ]
    for i in range(n_key_lines):
        if i not in served:
            bad.append(f"brief:key_lines[{i}] · served by no slide")
    div = outline["dividers"]
    keys = set(div) if isinstance(div, dict) else None
    if keys != set(rng):
        bad.append(f"dividers: keys must be exactly the slots {sorted(rng)}")
    elif not all(isinstance(v, str) and v.strip() for v in div.values()):
        bad.append("dividers: values must be non-empty strings")
    rows = outline["summary"]
    ok = isinstance(rows, list) and all(
        isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) for x in r)
        for r in rows
    )
    if not ok:
        bad.append("summary: rows must be [title, claim] pairs")
    elif not rows:
        bad.append("summary: needs ≥ 1 [title, claim] row")
    else:
        slots = _slots(deck_json)
        for title, _claim in rows:
            slot = build_spec.summary_slot(title, slots)
            if slot is None and " · " in title:
                bad.append(
                    f"summary: {title!r} names no deck.json slot title after ' · '"
                )
            elif slot and slot.get("topic") and " · " not in title:
                bad.append(f"summary: {title!r} lacks its '<topic> · <title>' form")
    cited = {c for s in slides if isinstance(s, dict) for c in s.get("cites") or []}
    if isinstance(ret_map, dict):
        bad += [
            f"src_map: {k!r} cited by no slide"
            for k in ret_map
            if f"src:{k}" not in cited
        ]
    for i, line in enumerate(brief.get("key_lines") or []):
        for ev in line.get("evidence") or []:
            if not isinstance(ev, str) or ev not in by_id:
                bad.append(f"brief:key_lines[{i}] · evidence {ev!r} not in the index")
    return bad


def freeze(
    outline: dict, context: dict, brief: dict, deck_json: Path = DECK_JSON, **kw
) -> tuple[list[str], dict]:
    """(problems, frozen): `brief_version` stamped from the context when absent (the brief
    the pack was built from; a brief-vs-context drift is its own refusal), `slides` sorted by
    (deck.json slot order, id), `src_map` dropped (main merges it); a red return freezes nothing."""
    out = json.loads(json.dumps(outline))
    if isinstance(out, dict):
        out.setdefault("brief_version", context.get("brief_version"))
    bad = problems(out, context, brief, deck_json, ordered=False, **kw)
    if bad:
        return bad, {}
    order = {slot: i for i, slot in enumerate(slot_ids(deck_json))}
    out["slides"] = sorted(out["slides"], key=lambda s: (order[s["slot"]], s["id"]))
    return [], {
        k: out[k] for k in TOP_KEYS
    }  # contract keys only, no fixture `_comment`


def merge_src_map(ret_map: dict, map_path: Path) -> None:
    """Add the return's `{slug: path}` to the map as `{slug: {path}}` rows (`problems` refused a clash)."""
    path = Path(map_path)
    held = json.loads(path.read_text(encoding="utf-8"))
    held |= {k: {"path": v} for k, v in ret_map.items() if k not in held}
    path.write_text(json.dumps(held, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _pop_opt(args: list[str], flag: str) -> tuple[list[str], str | None]:
    if flag not in args:
        return args, None
    i = args.index(flag)
    if i + 1 >= len(args):
        raise IndexError(flag)
    return args[:i] + args[i + 2 :], args[i + 1]


def load_slides(slides_dir: Path) -> tuple[dict, list[str]]:
    files, bad = {}, []
    for p in sorted(Path(slides_dir).glob("*.json")):
        try:
            entry = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            bad.append(f"{p.stem} · unreadable JSON ({e})")
            continue
        if isinstance(entry, dict):
            files[p.stem] = entry
        else:
            bad.append(f"{p.stem} · not an object")
    return files, bad


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    usage = (
        "usage: outline.py validate <outline.json> [--context <deck2.context.json>]"
        " [--brief <path>] [--src-map <path>] | freeze <return.json> [--context ...] [--brief ...]"
        " [--src-map ...] [--out <path>]"
    )
    try:
        args, ctx_arg = _pop_opt(list(argv), "--context")
        args, brief_arg = _pop_opt(args, "--brief")
        args, out_arg = _pop_opt(args, "--out")
        args, map_arg = _pop_opt(args, "--src-map")
    except IndexError:
        print(usage, file=sys.stderr)
        return 2
    if len(args) != 2 or args[0] not in ("validate", "freeze"):
        print(usage, file=sys.stderr)
        return 2
    cmd, src = args[0], Path(args[1])
    if brief_arg is None:
        name = narrative.latest(narrative.NARRATIVE_DIR)
        if name == "none":
            print(NO_BRIEF, file=sys.stderr)
            return 1
        brief_arg = narrative.NARRATIVE_DIR / name
    ctx_path = Path(ctx_arg) if ctx_arg else CONTEXT_JSON
    for p in (src, ctx_path, Path(brief_arg)):
        if not Path(p).is_file():
            print(f"error: no file at {p}", file=sys.stderr)
            return 1
    outline, context, brief = _load(src), _load(ctx_path), _load(brief_arg)
    map_path = Path(map_arg) if map_arg else refs.SRC_MAP
    if cmd == "validate":
        bad = problems(outline, context, brief, src_map=map_path)
        if bad:
            print("\n".join(bad))
            return 1
        print(f"ok {src}: {len(outline['slides'])} slides")
        return 0
    bad, frozen = freeze(outline, context, brief, src_map=map_path)
    if bad:
        print("\n".join(bad))
        return 1
    if outline.get("src_map"):
        merge_src_map(outline["src_map"], map_path)
        print(f"src_map: {len(outline['src_map'])} slugs merged -> {map_path}")
    out = Path(out_arg) if out_arg else OUTLINE_JSON
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(frozen, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    sibling = out.with_name(CONTEXT_SIBLING)
    sibling.write_text(
        json.dumps(context, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    slots = {s["slot"] for s in frozen["slides"]}
    print(f"frozen {len(frozen['slides'])} slides across {len(slots)} slots -> {out}")
    print(f"context copied -> {sibling}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
