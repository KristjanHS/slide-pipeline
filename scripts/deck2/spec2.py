#!/usr/bin/env python3
"""The frozen outline + the filed pass-2 slides -> the v2 deck spec, each
filed slide audited against the text of its cited sections only. Stdlib only until a filed
text_visual body is measured: that imports render (python-pptx, so run it under .venv).

    spec2.py [--outline <path>] [--slides <dir>] [--context <deck2.context.json>] [--pack <deck2.md>]
             [--out dist/deck2-spec.json] [--yield dist/deck2-yield.md] [--media <media.json>]
"""

from __future__ import annotations

import functools
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "deck"))
sys.path.insert(0, str(HERE))

import audit  # noqa: E402
import build_spec  # noqa: E402
import content_root  # noqa: E402
import kinds  # noqa: E402
import narrative  # noqa: E402
import outline  # noqa: E402
import packs  # noqa: E402
import refs  # noqa: E402

PACK_MD = outline.CONTEXT_JSON.with_name("deck2.md")
OUT_SPEC = content_root.ROOT / "dist/deck2-spec.json"
OUT_YIELD = content_root.ROOT / "dist/deck2-yield.md"
MEDIA_JSON = (
    content_root.ROOT / "content/deck/media.json"
)  # the one repo-pinned slide, after its `after` slide, else its slot's last
WHERE = "its cited sections"
FACE_SKIP = (
    "id",
    "kind",
    "cites",
    "form",
    "path",
    "slot",
)  # never copy on the slide face
EVIDENCE_RE = re.compile(r"^#{2,3} Evidence\s*$", re.M)
SMALL_INT = re.compile(r"^number (\d+) not in ")


def split(entry: dict, fits) -> tuple[list[dict], list[str]]:
    """(slides, problems): body[] at BODY_MAX / rows[] at ROWS_MAX, then trailing body lines move on
    while `fits(lines)` is False; each overflow chunk is a `<id>-c<k>` `(cont.)` slide."""
    pieces, problems = [], []
    if entry["kind"] == "text_visual" and entry.get("body"):
        chunks, i = [list(entry["body"])], 0
        while i < len(chunks):
            cur = chunks[i]
            while len(cur) > kinds.BODY_MAX or (len(cur) > 1 and not fits(cur, entry)):
                if i + 1 == len(chunks):
                    chunks.append([])
                chunks[i + 1].insert(0, cur.pop())
            if len(cur) == 1 and not fits(cur, entry):
                problems.append("line spills at GRID_MIN_PT alone")
            i += 1
        pieces = [{"body": c} for c in chunks]
    elif entry["kind"] == "compare" and "left" in entry and "right" in entry:
        cols = {c: entry[c] for c in ("left", "right")}
        n = max(len(c.get("rows") or []) for c in cols.values())
        pieces = [
            {
                k: {**c, "rows": (c.get("rows") or [])[a : a + kinds.ROWS_MAX]}
                for k, c in cols.items()
            }
            for a in range(0, n, kinds.ROWS_MAX)
        ]
        if any(
            r and all(x is None for x in r)
            for p in pieces
            for r in (c["rows"] for c in p.values())
        ):
            problems.append("a compare piece has an all-null column")
    if len(pieces) < 2:
        return [entry], problems
    head = {k: v for k, v in entry.items() if k != "refrain"}  # the last piece's band
    cont = {k: v for k, v in head.items() if k != "notes"}
    out = [
        {**head, **pieces[0]},
        *(
            {
                **cont,
                **p,
                "id": f"{entry['id']}-c{k}",
                "title": f"{entry['title']} (cont.)",
            }
            for k, p in enumerate(pieces[1:], 1)
        ),
    ]
    if "refrain" in entry:
        out[-1]["refrain"] = entry["refrain"]
    return out, problems


@functools.cache
def _render(tier: str):
    import render  # python-pptx lives in .venv: only a filed text_visual reaches this import

    render.set_tier(tier)
    return render


def floor_fits(tier: str):
    """render's own fit predicate at GRID_MIN_PT over the body box `entry` draws in, for split()."""

    def fits(lines: list[str], entry: dict | None = None) -> bool:
        r = _render(tier)
        return not r.spills_at_floor(lines, *r.body_box(r.content_top(entry or {}))[2:])

    return fits


def texts(obj, key=None):
    if key in FACE_SKIP:
        return
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from texts(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from texts(v)


def squash(s: str) -> str:
    return " ".join(s.split())


def evidence(atom_md: str) -> str:
    """An atom's Evidence block, blockquote marks dropped, whitespace squashed."""
    m = EVIDENCE_RE.search(atom_md)
    if not m:
        return ""
    rest = atom_md[m.end() :]
    nxt = re.search(r"^#{1,3} ", rest, re.M)
    return squash(
        re.sub(r"^>\s?", "", rest[: nxt.start()] if nxt else rest, flags=re.M)
    )


def refusals(
    doc: dict, files: dict, rows: dict, n_key_lines: int, brief: dict | None = None
) -> list[str]:
    by_id = {s["id"]: s for s in doc["slides"]}
    bad = []
    for sid, f in files.items():
        o = by_id.get(sid)
        if o is None:
            bad.append(f"{sid} · not in the outline")
            continue
        if f.get("kind") != o["kind"]:
            bad.append(f"{sid} · kind {f.get('kind')!r} ≠ outline {o['kind']!r}")
        bad += [f"{sid} · {p}" for p in shape_problems(f)]
        cites = f.get("cites") if isinstance(f.get("cites"), list) else []
        if dropped := [c for c in o["cites"] if c not in cites]:
            bad.append(f"{sid} · cites drop the outline's {dropped}")
        for c in cites:
            if not isinstance(c, str) or not outline.OUTLINE_SECTION_RE.match(c):
                bad.append(f"{sid} · cites {c!r} fails the section-id grammar")
            elif p := outline.cite_problem(
                c, rows, n_key_lines, refs.SRC_MAP, brief=brief
            ):
                bad.append(f"{sid} · cites {c!r}: {p}")
    return bad


def media_refusals(
    media: dict, rows: dict, n_key_lines: int, slides: list | None = None
) -> list[str]:
    mid = media.get("id", "media.json")
    bad = [] if media.get("kind") == "media" else [f"{mid} · kind must be 'media'"]
    if media.get("slot") not in {s["id"] for s in outline._slots(outline.DECK_JSON)}:
        bad.append(f"{mid} · slot {media.get('slot')!r} not in deck.json")
    if "after" in media and not isinstance(media["after"], str):
        bad.append(f"{mid} · after {media['after']!r} must be a slide id string")
    elif "after" in media and media["after"] not in {
        s.get("id") for s in slides or [] if s.get("slot") == media.get("slot")
    }:
        bad.append(
            f"{mid} · after {media['after']!r} names no outline slide in its slot"
        )
    if "date" in media:
        bad.append(f"{mid} · date {media['date']!r}: a media slide draws no chip")
    bad += [f"{mid} · {p}" for p in kinds.subtitle_problems(media)]
    for c in media.get("cites") or [None]:
        if p := c and outline.cite_problem(c, rows, n_key_lines, refs.SRC_MAP):
            bad.append(f"{mid} · cites {c!r}: {p}")
        elif not c:
            bad.append(f"{mid} · no cites")
    return bad


def _strs(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def shape_problems(f: dict) -> list[str]:
    """The lists split() chunks must be lists of strings: a bare string would split per char.
    A statement owes its `label`, paragraph, bullet, closing and closing_note caps
    (`kinds.statement_problems`); any kind its optional `refrain` cap, `date` shape and `subtitle`
    kind + cap (`kinds.refrain_problems`, `date_problems`, `subtitle_problems`)."""
    return (
        _kind_problems(f)
        + kinds.refrain_problems(f)
        + kinds.date_problems(f, frozenset(content_root.policy("DATE_SPAN_IDS")))
        + kinds.subtitle_problems(f)
    )


def _kind_problems(f: dict) -> list[str]:
    if f.get("kind") == "statement":
        return kinds.statement_problems(f)
    if f.get("kind") == "text_visual" and not _strs(f.get("body")):
        return ["body must be a list of strings"]
    if f.get("kind") == "compare":
        # A null row is an open gap beside the other column's row (eyeball-5 pairing).
        cols = [f.get(side) for side in ("left", "right") if side in f]
        rows = [c.get("rows", []) if isinstance(c, dict) else None for c in cols]
        if not all(
            isinstance(r, list) and all(x is None or isinstance(x, str) for x in r)
            for r in rows
        ):
            return ["compare column rows must be a list of strings or nulls"]
        if any(r and all(x is None for x in r) for r in rows):
            return ["compare column rows are all null"]
    return []


def ref_of(cite: str, rows: dict) -> str | None:
    """The `REF_RE` ref a cite reads through (an `index:` row's ref), else None."""
    if cite.startswith("index:"):
        cite = rows.get(cite[len("index:") :], {}).get("ref")
    return cite if isinstance(cite, str) and refs.REF_RE.fullmatch(cite) else None


def source(cite: str, spans: dict, pack: list[str], brief: dict, rows: dict) -> str:
    """One cite's text: its pack span, its brief key line, and what `refs.read` returns."""
    parts = []
    if cite in spans:
        a, b = spans[cite]
        parts.append("\n".join(pack[a - 1 : b]))
    m = outline.OUTLINE_SECTION_RE.match(cite)
    kl = brief.get("key_lines") or []
    if m and m.group("kl") is not None and int(m.group("kl")) < len(kl):
        parts.append(" ".join(build_spec.texts_in(kl[int(m.group("kl"))])))
    if m and m.group("sp") is not None:
        parts.append(outline.speaker_text(brief, m.group("sp")))
    if (ref := ref_of(cite, rows)) and (t := refs.read(ref)):
        parts.append(t)
    return "\n".join(parts)


def audit_slide(entry: dict, src_of, rows: dict) -> list[str]:
    cites = entry.get("cites") or []
    src = "\n".join(src_of(c) for c in cites)
    params = (entry.get("visual") or {}).get("params") or {}
    spans = params.get("spans")
    unpinned = (
        {
            **entry,
            "visual": {
                **entry["visual"],
                "params": {k: v for k, v in params.items() if k != "spans"},
            },
        }
        if spans is not None
        else entry
    )  # span dates are bar positions pinned to the policy's TIMELINE_STORE below, not face text
    face = list(texts({k: v for k, v in unpinned.items() if k != "date"}))
    dates = dict.fromkeys(
        kinds.date_values(entry.get("date"))
    )  # one line per date, below
    bad = [f"date {d} not in {WHERE}: the date field" for d in dates if d not in src]
    bad += [
        p
        for t in face
        for p in audit._unsourced(t, src, WHERE)
        if not ((m := SMALL_INT.match(p)) and int(m.group(1)) < 2)
    ]
    lanes = [
        r[0] for r in spans or [] if isinstance(r, list) and r and isinstance(r[0], str)
    ]
    bad += audit._words(face + lanes)
    store = content_root.policy("TIMELINE_STORE") if spans is not None else None
    if spans is not None and spans != [
        list(t) for t in packs.era_spans(packs.load_store(store))
    ]:
        bad.append(f"timeline spans ≠ packs.era_spans({store})")
    if entry["kind"] == "quote":
        q = entry.get("quote")
        text = squash(q.get("text") or "") if isinstance(q, dict) else ""
        blocks = [
            evidence(refs.read(r) or "")
            for c in cites
            if (r := ref_of(c, rows)) and r.startswith("atom:")
        ]
        if not text or not any(text in b for b in blocks):
            bad.append(f"quote not verbatim in a cited atom's Evidence block: {text}")
    return bad


def media_at(seq: list[dict], media: dict) -> int:
    """Insert index: after media.json's `after` slide and its `-c<k>` pieces, else the end."""
    a = media.get("after")
    hits = [
        i
        for i, s in enumerate(seq)
        if a and (s.get("id") == a or str(s.get("id")).startswith(f"{a}-c"))
    ]
    return hits[-1] + 1 if hits else len(seq)


def assemble(
    doc: dict,
    files: dict,
    context: dict,
    pack: list[str],
    brief: dict,
    rows: dict,
    fits,
    media: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """(slides, problems): cover, toc, per deck.json slot a divider + its outline slides, summary."""
    slots = outline._slots(outline.DECK_JSON)
    rungs = build_spec.rung_keys(slots)
    holes: list = []
    opening, closing = build_spec.pages(slots, holes)
    if "summary" in doc:
        retitled = build_spec.retitle(doc["summary"], slots)
        closing = [{"kind": "summary", "notes": [], "rows": retitled}]
    total = {"rung_total": rungs[slots[0]["id"]]["rung_total"]}
    opening = [{**s, "rung": 0, **total} for s in opening]
    closing = [{**s, **total, "rung": total["rung_total"]} for s in closing]
    spans = {s["id"]: s["lines"] for s in context["sections"]}

    def src_of(c: str) -> str:
        return source(c, spans, pack, brief, rows)

    problems = [f"{where} · {what}" for where, what in holes]
    slides = opening
    dividers = doc.get("dividers") or {}
    for slot in slots:
        d = {**build_spec.head(slot, []), "slot": slot["id"]}
        if dividers.get(slot["id"]):
            d["line"] = dividers[slot["id"]]
        body = [d]
        for o in (s for s in doc["slides"] if s["slot"] == slot["id"]):
            f = files.get(o["id"])
            if f is None:
                hole = ["no slide filed yet", o["id"]]
                body.append(
                    {
                        "kind": "todo",
                        "id": o["id"],
                        "title": o["title"],
                        "hole_lines": hole,
                    }
                )
                continue
            entry = {**f, "id": o["id"], "kind": o["kind"], "title": o["title"]}
            problems += [f"{o['id']} · {p}" for p in audit_slide(entry, src_of, rows)]
            pieces, spills = split(entry, fits)
            problems += [f"{o['id']} · {p}" for p in spills]
            body.extend(pieces)
        if media and media["slot"] == slot["id"] and len(body) > 1:
            face = {k: v for k, v in media.items() if k != "after"}  # a slide id
            problems += [
                f"{media['id']} · {p}" for p in audit_slide(face, src_of, rows)
            ]
            body.insert(media_at(body, media), face)
        slides += [{**s, **rungs[slot["id"]]} for s in body]
    return slides + closing, problems


def yield_md(
    doc: dict, files: dict, context: dict, rows: dict, media: dict | None = None
) -> str:
    """One row per context section id with the slide ids citing it through `ref_of`
    (a `chapter:` ref cut at `#`), once per slide; uncited ids last."""
    by = {s["id"]: [] for s in context["sections"]}
    cites_of = []
    for o in doc["slides"]:
        f = files.get(o["id"])
        cites = f.get("cites") if f and isinstance(f.get("cites"), list) else o["cites"]
        cites_of.append((o["id"], cites))
    if media:
        at = media_at([{"id": sid} for sid, _ in cites_of], media)
        cites_of.insert(at, (media.get("id"), media.get("cites") or []))
    for sid, cites in cites_of:
        for c in cites:
            ref = ref_of(c, rows) or c
            ref = ref.partition("#")[0] if ref.startswith("chapter:") else ref
            if ref in by and sid not in by[ref]:
                by[ref].append(sid)
    cited = [k for k, v in by.items() if v]
    rows = [f"| `{k}` | {' '.join(by[k])} |" for k in cited]
    rows += [f"| `{k}` | — |" for k in by if not by[k]]
    return "\n".join(
        [
            f"# deck2 yield — {len(cited)} of {len(by)} context sections cited",
            "",
            "| section | cited by |",
            "| --- | --- |",
            *rows,
            "",
        ]
    )


def main(argv: list[str]) -> int:
    usage = (
        "usage: spec2.py [--outline <path>] [--slides <dir>] [--context <path>]"
        " [--pack <path>] [--out <path>] [--yield <path>] [--media <media.json>]"
    )
    opts = {}
    args = list(argv)
    try:
        for flag in (
            "--outline",
            "--slides",
            "--context",
            "--pack",
            "--out",
            "--yield",
            "--media",
        ):
            args, opts[flag] = outline._pop_opt(args, flag)
    except IndexError:
        print(usage, file=sys.stderr)
        return 2
    if args:
        print(usage, file=sys.stderr)
        return 2
    outline_path = Path(opts["--outline"] or outline.OUTLINE_JSON)
    ctx_path = Path(opts["--context"] or outline.CONTEXT_JSON)
    pack_path = Path(opts["--pack"] or PACK_MD)
    if not outline_path.is_file():
        print(
            f"error: no outline at {outline_path} - it is authored, not packed: a model's"
            " outline return, filed by scripts/deck2/outline.py freeze <return.json>",
            file=sys.stderr,
        )
        return 1
    if not ctx_path.is_file():
        print(f"error: no context at {ctx_path} - {outline.PACK2_HINT}", file=sys.stderr)
        return 1
    doc, context = outline._load(outline_path), outline._load(ctx_path)
    if doc.get("brief_version") != context.get("brief_version"):
        print(
            f"brief_version {doc.get('brief_version')!r} ≠ context"
            f" {context.get('brief_version')!r} - {outline.PACK2_HINT}",
            file=sys.stderr,
        )
        return 1
    brief_path = narrative.NARRATIVE_DIR / str(context.get("brief", ""))
    brief = outline._load(brief_path) if brief_path.is_file() else {}
    rows = {r.get("id"): r for r in refs.load_index() if isinstance(r, dict)}
    files, bad = outline.load_slides(Path(opts["--slides"] or outline.SLIDES_DIR))
    media_path = Path(opts["--media"] or MEDIA_JSON)
    if not media_path.is_file():
        print(f"error: no media slide at {media_path}", file=sys.stderr)
        return 1
    media = outline._load(media_path)
    n_kl = len(brief.get("key_lines") or [])
    bad += refusals(doc, files, rows, n_kl, brief) + media_refusals(
        media, rows, n_kl, doc["slides"]
    )
    if bad:
        print("\n".join(bad))
        return 1
    if files and not pack_path.is_file():
        print(f"error: no pack at {pack_path} - {outline.PACK2_HINT}", file=sys.stderr)
        return 1
    pack = pack_path.read_text(encoding="utf-8").splitlines() if files else []
    tier = build_spec.THEME["default_tier"]["tier"]
    fits = floor_fits(tier)
    slides, problems = assemble(doc, files, context, pack, brief, rows, fits, media)
    spans = sorted(content_root.policy("DATE_SPAN_IDS"))
    spec = {"tier": tier, "date_span_ids": spans, "slides": slides}
    out = Path(opts["--out"] or OUT_SPEC)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    ypath = Path(opts["--yield"] or OUT_YIELD)
    ypath.parent.mkdir(parents=True, exist_ok=True)
    ypath.write_text(yield_md(doc, files, context, rows, media), encoding="utf-8")
    todo = sum(s["kind"] == "todo" for s in slides)
    print(f"wrote {out}: {len(slides)} slides, {len(files)} filed, {todo} todo")
    print(f"wrote {ypath}")
    if problems:
        print("\n".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
