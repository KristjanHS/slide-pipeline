#!/usr/bin/env python3
"""The pass-1 pack `deck2.md` + `deck2.context.json`.

The fused pack's context half (`packs.skeleton_context`, `render_context`,
`render_form_params`), atoms as teasers, the index as hints, under the LATEST narrative brief and
the v2 contract; the context file
maps every citable section id to its 1-based inclusive line span in the md. Every sidecar is
packed; the md is refused over `PACK2_CAP_TOKENS` estimated at `MILLI_B_PER_TOK`. Stdlib only.

    pack2.py dist/parsed.json [outdir] [--brief <path>]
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
import canvas  # noqa: E402
import content_root  # noqa: E402
import kinds  # noqa: E402
import narrative  # noqa: E402
import outline  # noqa: E402
import packs  # noqa: E402
import refs  # noqa: E402
import trim2  # noqa: E402
from parse_deck import parse_atom  # noqa: E402

PACK_NAME = "deck2"
NO_BRIEF = "no brief under content/deck/narrative/ - write one first"
CONTRACT_HEADING = "## The v2 contract (not a source — never cite, never quote)"
ATOMS_HEADING = "## Atoms — pool material, never a slide each"
FORM_PARAMS_HEADING = "### Form params"  # closes the last atom's span, carries no id
INDEX_HEADING = "## Index — hints, follow the refs"
ATOMS_DIR = content_root.ROOT / "content/atoms"
PARA_SAFE = 160  # chars; two paragraphs of long words still render at this length

PACK2_HEADER = """# Pack `deck2` — pass 1, the outline of the whole deck

Return ONE outline JSON under `## The v2 contract` (the last section): `brief_version`,
`slides[]`, `dividers` and `summary`. The `## Brief` below is the ruled narrative —
every slide serves one of its key lines. This pack is a map, not the material: atoms are
teasers plus their quotable `evidence` line, and the `## Index` lists hints whose refs point at the rich content. Follow the refs
and grep onward, then cite what you drew on. No slide is an atom: a slide claims one thing in
the brief's arc and cites what carries it, so a pass-1 entry never mirrors one `## ` atom
block. The contract at the end is not a source — never cite it, never quote it.

---
"""

ATOM_RE = re.compile(r"^## `([a-z0-9-]+)`$")
TOPIC_RE = re.compile(r"^### Topic `([^`]+)`")
SIDECAR_RE = re.compile(r"^### Sidecar `([^`]+)`")
CHAPTER_RE = re.compile(r"^### Chapter `([^`]+)`")
KEY_LINE_RE = re.compile(r"^### Key line \[(\d+)\]")
# the FULL headings packs.render_context emits, matched whole, never by prefix
CONTEXT_IDS = {
    "### The thesis — the one sentence every slide climbs toward": "context:thesis",
    "### The storyline — ruled, the arc the deck tells": "context:storyline",
    "### The ladder": "context:ladder",
}


def heading_id(line: str) -> str | None:
    """The section id an emitted md line carries, or None for every other line."""
    if line in CONTEXT_IDS:
        return CONTEXT_IDS[line]
    if m := TOPIC_RE.match(line):
        return f"topic:{m.group(1)}"
    if m := SIDECAR_RE.match(line):
        return f"sidecar:{Path(m.group(1)).stem}"
    if m := CHAPTER_RE.match(line):
        return f"chapter:{m.group(1)}"
    if m := ATOM_RE.match(line):
        return f"atom:{m.group(1)}"
    if m := KEY_LINE_RE.match(line):
        return f"brief:key_lines[{int(m.group(1))}]"
    return None


def section_ids(md_lines: list[str]) -> list[dict]:
    """Every id-bearing heading before the contract with its 1-based inclusive line span; a
    span runs to the next id-bearing heading or to `### Form params` / the `## Index`, the last one to the line
    before the contract. Raises on a duplicate id (two headings would share one span key)."""
    stop = (
        md_lines.index(CONTRACT_HEADING)
        if CONTRACT_HEADING in md_lines
        else len(md_lines)
    )
    out: list[dict] = []
    open_span = False
    for i, line in enumerate(md_lines[:stop]):
        if line in (FORM_PARAMS_HEADING, INDEX_HEADING):
            if open_span:
                out[-1]["lines"][1] = i
            open_span = False
            continue
        if sid := heading_id(line):
            if any(s["id"] == sid for s in out):
                raise ValueError(f"duplicate section id {sid!r} at line {i + 1}")
            if open_span:
                out[-1]["lines"][1] = i
            out.append({"id": sid, "heading": line, "lines": [i + 1, stop]})
            open_span = True
    return out


def index_refs(index: list | None = None) -> set[str]:
    """Every index row's `SECTION_RE` ref, plus `chapter:<stem>` for a `chapter:<stem>#<h>` ref."""
    out = set()
    for r in refs.load_index() if index is None else index:
        ref = (
            r["ref"].partition("#")[0] if r["ref"].startswith("chapter:") else r["ref"]
        )
        if refs.SECTION_RE.match(ref):
            out.add(ref)
    return out


def load_atom(stem: str, atoms_dir: Path = ATOMS_DIR) -> dict:
    """One `content/atoms/<stem>.md` parsed the way `parse_deck.py` parses the bundle."""
    return parse_atom(
        stem, (atoms_dir / f"{stem}.md").read_text(encoding="utf-8").splitlines()
    )


def widen(parsed: list, ctx: dict, ids: set[str]) -> tuple[list, dict]:
    """(atoms, ctx) so the context covers every indexed id: the bundle's pool atoms first in
    their order, then every indexed atom outside it (stem order); `ctx["lessons"]` gains every
    indexed chapter the bundle did not cite (chapter order)."""
    atoms = list(packs.pool_atoms(parsed))
    have = {a["stem"] for a in atoms}
    for stem in sorted(i[len("atom:") :] for i in ids if i.startswith("atom:")):
        if stem not in have:
            atoms.append(load_atom(stem))
    chapters = sorted(i[len("chapter:") :] for i in ids if i.startswith("chapter:"))
    missing = [ch for ch in chapters if ch not in ctx["lessons"]]
    extra = packs.chapter_lessons(
        [{"frontmatter": {"source_chapter": ch}} for ch in missing]
    )
    ctx = {**ctx, "lessons": {**ctx["lessons"], **extra}}
    return atoms, ctx


def est_tokens(size: int) -> int:
    """`size` bytes as tokens at `MILLI_B_PER_TOK`, rounded up, ints only."""
    return -(-size * 1000 // content_root.policy("MILLI_B_PER_TOK"))


def render_brief(brief: dict, label: str, index: list | None = None) -> list[str]:
    """The brief as JSON, then per key line its evidence ids as `id (kind) label → ref`."""
    rows = {r["id"]: r for r in (refs.load_index() if index is None else index)}
    body = {k: v for k, v in brief.items() if k != "answers_log"}
    if "key_lines" in body:  # a stray per-line `minutes` must not reach the generator
        body["key_lines"] = [
            {k: v for k, v in line.items() if k != "minutes"}
            for line in body["key_lines"]
        ]
    parts = [
        f"## Brief — the ruled narrative ({label})",
        "",
        "```json",
        json.dumps(body, indent=2, ensure_ascii=False),
        "```",
        "",
    ]
    for i, line in enumerate(brief.get("key_lines") or []):
        ev = "; ".join(
            f"`{e}` ({rows[e]['kind']}) {rows[e]['label']} → `{rows[e]['ref']}`"
            if e in rows
            else f"`{e}`"
            for e in line.get("evidence") or []
        )
        parts += [
            f"### Key line [{i}] — {line.get('message', '')}",
            "",
            f"- audience_move: {line.get('audience_move', '')}",
            f"- evidence: {ev}",
            "",
        ]
    return parts + ["---", ""]


def render_teasers(atoms: list, index: list) -> list[str]:
    """One `##` block per atom — title, one meta line, question, notes, the index ids whose ref is
    that atom and its Evidence line as a blockquote; never the prose or a visual description."""
    parts: list[str] = []
    for a in atoms:
        fm = a["frontmatter"]
        visual = (
            "chart"
            if a["stem"] in packs.chart_atoms()
            else "image"
            if a["images"]
            else "none"
        )
        ids = [r["id"] for r in index if r["ref"] == f"atom:{a['stem']}"]
        parts += [
            f"## `{a['stem']}`",
            "",
            f"- title: **{fm['title']}**",
            f"- level: `{fm['level']}` · evidence: `{fm['evidence']}` · rung: `{fm['rung']}`"
            f" · visual: {visual}",
            f"- question: {fm['question']}",
            *[f"- note: {n}" for n in fm.get("notes") or []],
            *([f"- index: {', '.join(f'`{i}`' for i in ids)}"] if ids else []),
            "- evidence, the only text a `quote` slide may quote:",
            "",
            f"> {a['evidence']}",
            "",
            "---",
            "",
        ]
    return parts


def render_index(index: list) -> list[str]:
    """Every index row as `id (kind) label → ref`, in file order."""
    return (
        [INDEX_HEADING, ""]
        + [f"- `{r['id']}` ({r['kind']}) {r['label']} → `{r['ref']}`" for r in index]
        + ["", "---", ""]
    )


def render_contract() -> list[str]:
    """The v2 contract, every cap read from its module at render time."""
    deck = {
        s["id"]: s for s in json.loads(packs.DECK.read_text(encoding="utf-8"))["slots"]
    }
    secs = outline.slot_sections()
    rule = (
        "every number, date and month name, digits or words, occurs in a section the slide"
        " cites; never use "
        + ", ".join(f"`{w}`" for w in content_root.policy("BANNED"))
    )
    parts = [
        CONTRACT_HEADING,
        "",
        "### Outline schema",
        "",
        "Top level: `{brief_version, slides[], dividers{slot: line}, summary[[title, claim], …]}` (≥ 1 summary row); `dividers` has exactly one line per slot of the table below;"
        " a row for a slot is titled `<topic> · <title>` from deck.json, one of "
        + ", ".join(f"`{build_spec.summary_title(s)}`" for s in deck.values())
        + " (the build re-derives it); a closing row naming no slot carries no ` · `;"
        " `brief_version` is the `version` of the `## Brief` above. One `slides[]` entry per content slide:",
        "",
        "```json",
        json.dumps(
            content_root.policy("OUTLINE_EXAMPLE"), indent=1, ensure_ascii=False
        ),
        "```",
        "",
        f"- `id` matches `{outline.ID_RE.pattern}`, numbered from `01` within its slot; an insert adds one"
        " letter (`open-00a`, number `00` up to the slot's last); two or more lettered ids with no plain one"
        " (`locate-02a`, `locate-02b`) hold that number together; a slot lists its ids in order;"
        " `slot` is one of the table below.",
        "- `section` is null unless the slot lists sections; then it is one of them or null"
        " (a slide spanning the slot).",
        "- `key_line` is the 0-based index into `key_lines` of the brief; every key line is served by ≥ 1 slide.",
        "- `title` and `claim` are non-empty; `cites` names ≥ 1 section id under §Section-id grammar.",
        f"- `title` is final here and audited in pass 2: {rule}.",
        "",
        "### Slots",
        "",
        "No minutes and no slide count per slot: the user selects what fits the time.",
        "",
        "| slot | sections |",
        "| --- | --- |",
    ]
    for sid, sections in secs.items():
        pin = f" (pin {deck[sid]['pin']})" if deck[sid].get("pin") else ""
        parts.append(
            f"| `{sid}`{pin} | {', '.join(f'`{x}`' for x in sections) or '—'} |"
        )
    parts += [
        "",
        "### Section-id grammar",
        "",
        f"A `cites` entry matches `{outline.OUTLINE_SECTION_RE.pattern}` and names what the slide drew on:"
        " `index:<id>` for a row of the `## Index`, or a raw ref — `atom:<stem>`, `topic:<stem>`,"
        " `sidecar:<stem>`, `chapter:<NN-repo>`, `chapter:<NN-repo>#<## heading>`,"
        " `context:<thesis|storyline|ladder>`, `src:<slug>`, `commit:<repo>@<sha>` — or `brief:key_lines[i]`,"
        f" `brief:speaker.<key>` (key one of {', '.join(f'`{k}`' for k in narrative.SPEAKER_KEYS)}).",
        "",
        "### Following refs",
        "",
        f"- Read and Grep over `content/` and `sources/`; `git -C {content_root.policy('CLONES_DIR')}/<repo> log`"
        " / `show`, read-only.",
        "- A `src:` cite of a passage no index row names adds `src_map {slug: path}` to the return;"
        f" the path sits under {' or '.join(f'`{r}/`' for r in content_root.policy('SRC_ROOTS'))}.",
        "",
        "### Slide entry per kind",
        "",
        f"`kind` is one of {', '.join(f'`{k}`' for k in outline.KINDS)}. Pass 2 returns"
        ' `{"slides": [{"id", "kind", "cites", "notes", …fields of the kind}]}`: one entry per outline slide,'
        " `id` and `kind` unchanged, the title taken from the outline. Fields per kind:",
        "",
        f"- `statement`: `label`, {kinds.LABEL_WORDS[0]}-{kinds.LABEL_WORDS[1]} words naming the topic, drawn as the title,"
        f" + `text`, the lead: one or {kinds.STATEMENT_PARAS} paragraphs (a blank line between), each ≤ {kinds.STATEMENT_PARA_MAX} characters,"
        f" or ≤ {PARA_SAFE} when there are two; beside `bullets` or a `closing`, one paragraph of ≤ {PARA_SAFE};"
        f" a point that runs longer becomes optional `bullets[]` (non-empty strings, each ≤ {kinds.STATEMENT_PARA_MAX} characters)"
        f" drawn as a list under the lead, then an optional `closing` line (≤ {kinds.STATEMENT_PARA_MAX} characters)",
        f"- `text_visual`: `body[]` ≤ {kinds.BODY_MAX} lines, each a full sentence, + `visual {{form, params}}`",
        "- `quote`: `quote {text, source}`, `text` copied word for word from the `## Evidence` block of an atom"
        " the slide cites (the `>` line under that atom above); so a quote slide cites an `atom:<stem>`,"
        " already in the outline; it draws no title",
        "- `visual`: `visual {form, params}` + `caption`",
        f"- `compare`: `left {{head, rows[]}}` + `right {{head, rows[]}}`, ≤ {kinds.ROWS_MAX} rows per column",
        "- every kind: `notes[]` ≥ 1 and `cites[]` equal to or extending the outline entry's",
        f"- in all text of a slide, title and notes included: {rule}",
        "- a `timeline` visual takes `axis`, `early` and `later`, optionally `before`; never return `spans`",
        "",
        "### Canvas",
        "",
        f'`visual.form == "canvas"`: `visual.params` holds both lists, never `visual` itself: `nodes: [{{id, label, col, row, kind}}]`, ≤ {canvas.NODES_MAX} nodes, at most one per cell, `id` letters only and no number word,'
        f" `col` 0–{canvas.COLS - 1}, `row` 0–{canvas.ROWS - 1}, `kind` one of"
        f" {', '.join(f'`{k}`' for k in canvas.NODE_KINDS)}; `edges: [{{from, to, label?, dashed?}}]`"
        " between named nodes, no self-edge.",
        "",
    ]
    return parts


def render(
    parsed: list,
    brief: dict,
    index: list | None = None,
) -> list[str]:
    """The untrimmed `deck2.md` lines for one parsed corpus and one brief, widened so every
    section ref the index names is a section (the card-superset ruling's successor)."""
    index = refs.load_index() if index is None else index
    atoms, ctx = widen(parsed, packs.skeleton_context(parsed), index_refs(index))
    parts: list[str] = [
        PACK2_HEADER,
        *render_brief(brief, f"brief-v{brief.get('version')}", index),
        *packs.render_context(ctx),
        *render_index(index),
        ATOMS_HEADING,
        "",
        *render_teasers(atoms, index),
        *packs.render_form_params(),
        *render_contract(),
    ]
    return "\n".join(parts).rstrip("\n").split("\n")


def build(
    parsed: list,
    brief: dict,
    brief_name: str,
    index: list | None = None,
    manifest: list[dict] | None = None,
) -> tuple[str, dict]:
    """(deck2.md, deck2.context.json): `render`, then `trim2.apply` (the rules, then `manifest`,
    default the tracked `trim.json`) over the context half; the context file carries the
    spans of the trimmed md and the `trim` record. Raises `trim2.TrimError`."""
    before = render(parsed, brief, index)
    spans = section_ids(before)
    manifest = trim2.load_manifest() if manifest is None else manifest
    lines, drops = trim2.apply(before, spans, manifest)
    after = section_ids(lines)
    context = {
        "brief": brief_name,
        "brief_version": brief.get("version"),
        "sections": after,
        "contract_lines": [lines.index(CONTRACT_HEADING) + 1, len(lines)],
        "trim": trim2.report((before, spans), (lines, after), drops),
    }
    return "\n".join(lines) + "\n", context


def resolve_brief(args: list[str]) -> tuple[list[str], Path | None]:
    """(remaining args, brief path): `--brief <path>` or the latest brief, None for `none`."""
    args, given = outline._pop_opt(args, "--brief")
    if given is not None:
        return args, Path(given)
    name = narrative.latest(narrative.NARRATIVE_DIR)
    return args, None if name == "none" else narrative.NARRATIVE_DIR / name


def main(argv: list[str]) -> int:
    try:
        args, brief_path = resolve_brief(list(argv))
    except IndexError:
        args, brief_path = [], None
    if not args or len(args) > 2 or any(a.startswith("--") for a in args):
        print("usage: pack2.py parsed.json [outdir] [--brief <path>]", file=sys.stderr)
        return 2
    if brief_path is None:
        print(NO_BRIEF, file=sys.stderr)
        return 1
    parsed = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    if narrative.is_pre_index(brief):
        print(f"{brief_path.name}: {narrative.PRE_INDEX}", file=sys.stderr)
        return 1
    outdir = Path(args[1]) if len(args) > 1 else packs.OUT
    try:
        md, context = build(parsed, brief, brief_path.name)
    except trim2.TrimError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    size = len(md.encode())
    est, cap = est_tokens(size), content_root.policy("PACK2_CAP_TOKENS")
    print(
        f"{size} B ≈ {est} tokens of PACK2_CAP_TOKENS {cap}"
        f" (MILLI_B_PER_TOK {content_root.policy('MILLI_B_PER_TOK')})"
    )
    print("\n".join(trim2.summary(context["trim"])))
    if est > cap:
        print(
            f"  OVER CAP by {est - cap} tokens -- nothing written",
            file=sys.stderr,
        )
        return 1
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / f"{PACK_NAME}.md").write_text(md, encoding="utf-8")
    (outdir / f"{PACK_NAME}.context.json").write_text(
        json.dumps(context, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    by_prefix: dict[str, int] = {}
    for s in context["sections"]:
        p = s["id"].split(":", 1)[0]
        by_prefix[p] = by_prefix.get(p, 0) + 1
    counts = " · ".join(f"{k} {v}" for k, v in sorted(by_prefix.items()))
    print(
        f"wrote {PACK_NAME} pack: {len(context['sections'])} sections ({counts})"
        f" from brief {brief_path} -> {outdir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
