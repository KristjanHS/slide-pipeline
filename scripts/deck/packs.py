#!/usr/bin/env python3
"""The fused `deck` pack: one turn proposes the set over the whole pool and owes every
connective, one thread per kept atom and every kept atom body, with the whole deck in view. It carries each atom verbatim and, for an atom whose body
names a picture, a DESCRIPTION built from the file the picture was generated from. No image is
ever shipped: see content/prompts/deck-visuals.md.

Usage: packs.py parsed.json [outdir] --fused
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import content_root  # noqa: E402  (same directory, not installed)

ROOT = content_root.ROOT
MEDIA = ROOT / "content" / "media"
DATA = ROOT / "content" / "measurements" / "data"
OUT = ROOT / "sources" / "deck-upload" / "packs"
DECK = ROOT / "content" / "deck.json"
LADDER = ROOT / "content" / "rungs.json"
TOPICS = ROOT / "content" / "topics"
SIDECARS = ROOT / "content" / "sidecars"
JOURNEY = ROOT / "content" / "journey"
# mirrors build_spec.RESERVE_SLOT (importing it back would be circular): its atoms render
# last, under `## Reserve`, owed nothing until the set promotes one.
RESERVE_SLOT = "reserve"
# the fused whole-deck pack: one turn owes every connective, thread AND atom body.
FUSED_PACK = "deck"

import forms  # noqa: E402

SVG_TEXT = "{http://www.w3.org/2000/svg}text"


def svg_lines(path: Path) -> list[str]:
    """Every text node the SVG draws, in document order -- its labels and its values.

    Read from the drawing's own markup, never from a rendered frame: a value read back off a
    picture is a guess about its own source, and it reaches the slide looking measured.
    """
    root = ElementTree.fromstring(path.read_text())  # nosec B314  # a file this repo wrote
    return [
        "".join(el.itertext()).strip()
        for el in root.iter(SVG_TEXT)
        if "".join(el.itertext()).strip()
    ]


def describe(atom: dict, gif_notes: dict[str, str] | None = None) -> list[str]:
    """The `## Visual source` block for an atom whose body names a picture.
    `gif_notes`: stem -> the line its GIF prints instead of the no-text-source line."""
    out: list[str] = []
    for img in atom["images"]:
        src = (MEDIA / Path(img["src"]).relative_to("../media")).resolve()
        out += [
            "",
            f"**What the atom's own picture shows** — `{src.name}`",
            "",
            f"- alt text (the author's one-line summary): {img['alt']}",
        ]
        if src.suffix == ".svg" and src.exists():
            lines = svg_lines(src)
            out.append(f"- every label and value it draws, in order ({len(lines)}):")
            out += [f"  - `{ln}`" for ln in lines]
            out.append(
                "- draw an equivalent from these values. Add no tick, no axis and no series"
                " that is not in this list."
            )
        elif src.suffix == ".gif":
            if note := (gif_notes or {}).get(atom["stem"]):
                out.append(note)
            else:
                out.append(
                    "- an animation with no text source. Describe only what the atom's own"
                    " prose and alt text support; invent no frame it does not name."
                )
    return out


def _top_decile(store: dict) -> tuple[list[dict], int]:
    s = store["sessions"]
    return s, max(1, len(s) // 10)


def reduce_top_decile_overlap(store: dict) -> dict:
    """How many sessions sit in BOTH top tenths -- by cost share and by turn count."""
    s, k = _top_decile(store)
    by_share = set(sorted(range(len(s)), key=lambda i: -s[i]["share"])[:k])
    by_turns = set(sorted(range(len(s)), key=lambda i: -s[i]["turns"])[:k])
    both = len(by_share & by_turns)
    return {
        "sessions": len(s),
        "top_tenth": k,
        "in_both_top_tenths": both,
        "overlap_share": round(both / k, 2),
    }


def reduce_top_decile_share(store: dict) -> dict:
    """The share of the corpus total held by the costliest tenth of sessions."""
    s, k = _top_decile(store)
    shares = sorted((x["share"] for x in s), reverse=True)
    total = sum(shares)
    return {
        "sessions": len(s),
        "top_tenth": k,
        "top_tenth_share": round(sum(shares[:k]) / total, 3),
        "even_split_share": round(k / len(s), 3),
    }


def reduce_replay_steps(store: dict) -> dict:
    """The replayed session's steps as a rail: label and turn count per step, in order."""
    steps = store["steps"]
    longest = max(steps, key=lambda st: st["turns"])
    return {
        "steps": len(steps),
        "turns": sum(st["turns"] for st in steps),
        "rail": " · ".join(
            f"{st['label']} {st['turns']} turn{'s' if st['turns'] != 1 else ''}"
            for st in steps
        ),
        "longest_step": longest["label"],
        "longest_turns": longest["turns"],
    }


def reduce_series_milestones(store: dict) -> dict:
    """Start, first peak and last point of the line-count series under the policy `SERIES_KEY`."""
    series = store[content_root.policy("SERIES_KEY")]["series"]
    first, last = series[0], series[-1]
    peak = max(series, key=lambda pt: pt["lines"])  # max() keeps the FIRST maximum
    return {
        "points": len(series),
        "start": f"{first['lines']} lines on {first['date']}",
        "peak": f"{peak['lines']} lines on {peak['date']}",
        "last": f"{last['lines']} lines by {last['date']}",
        "cut": peak["lines"] - last["lines"],
    }


def _era_span(era: dict) -> tuple[str, str]:
    """The earliest and latest ISO date any of the era's own records vouch for -- one rule
    for the block and any drawn bars, so the two cannot disagree."""
    lows = [d for d in (era["dateLow"], era["logStart"], era["gitStart"]) if d]
    highs = [d for d in (era["dateHigh"], era["logEnd"], era["gitEnd"]) if d]
    return min(lows), max(highs)


def era_spans(store: dict) -> list[tuple[str, str, str, bool]]:
    """(tool, first vouched date, last vouched date, estimated) per era, in start order.

    Split out of reduce_eras so the drawn lanes and the described rail read one list: the
    `spans` rows authored onto the timeline visual are pinned to this by
    a test, which is what keeps the visual from drifting off the store."""
    return sorted(
        (
            (e["tool"], *_era_span(e), e["dateMethod"] == "estimated")
            for e in store["eras"]
        ),
        key=lambda t: t[1],
    )


def reduce_eras(store: dict) -> dict:
    """The tool eras as a rail in start order: tool, first and last vouched date, estimated
    flag. Dates only -- the store carries no token or cost field this block may state."""
    from datetime import date

    spans = era_spans(store)
    days = {
        t: (date.fromisoformat(hi) - date.fromisoformat(lo)).days
        for t, lo, hi, _ in spans
    }
    longest = max(spans, key=lambda t: days[t[0]])
    return {
        "eras": len(spans),
        "rail": " · ".join(
            f"{t} {lo} to {hi}" + (" (estimated)" if est else "")
            for t, lo, hi, est in spans
        ),
        "first_start": spans[0][1],
        "last_end": max(hi for _, _, hi, _ in spans),
        "estimated": ", ".join(t for t, _, _, est in spans if est) or "none",
        "longest": longest[0],
        "longest_days": days[longest[0]],
    }


REDUCERS = {
    f.__name__: f
    for f in (
        reduce_top_decile_overlap,
        reduce_top_decile_share,
        reduce_replay_steps,
        reduce_series_milestones,
        reduce_eras,
    )
}


# stem -> (store file under content/measurements/data, reducer, form, relation, negative).
# The reducer recomputes the chart's numbers from the committed store at every run: a value
# a reader can re-derive, never a number read back off a drawing. Relation and negative are
# formatted from the reducer's own keys, so a store edit moves every line of the block.
def chart_atoms() -> dict[str, tuple]:
    """The policy `CHART_ATOMS` rows; each row's `reduce` names a REDUCERS entry."""
    return {
        stem: (
            r["store"],
            REDUCERS[r["reduce"]],
            r["form"],
            r["relation"],
            r["negative"],
        )
        for stem, r in content_root.policy("CHART_ATOMS").items()
    }


def store_for(stem: str) -> str | None:
    """The store file a stem's chart is reduced from, or None for an unmapped stem. The one
    place a slide's `source` footer reads its name: CHART_ATOMS, never a hand-typed string."""
    row = chart_atoms().get(stem)
    return row[0] if row else None


_STORES: dict[str, dict] = {}


def load_store(name: str) -> dict:
    if name not in _STORES:
        _STORES[name] = json.loads((DATA / name).read_text(encoding="utf-8"))
    return _STORES[name]


SESSION_STORE = "sessions.json"


def session_ctx_for(fm: dict, stem: str, store: dict | None = None) -> str | None:
    """The context column an atom's `session_cost` key resolves to, or None when it carries no
    key. `{date, ordinal}` is a REFERENCE into the sessions store's `context[]` -- the drawn
    figures are read from the store at every build, never typed into the atom, so a regenerated
    store moves the slide. Raises on a key that resolves to no row: a published key with no
    number behind it must stop the build, not ship a blank footer.

    Integer percent is the ruled precision: `context_tokens` to the
    nearest thousand, `window_share` to a whole percent, `tokens_per_turn` raw.
    """
    key = fm.get("session_cost")
    if not key:
        return None
    date, ordinal = str(key.get("date")), key.get("ordinal")
    rows = (store if store is not None else load_store(SESSION_STORE)).get(
        "context"
    ) or []
    for row in rows:
        if row["date"] == date and row["ordinal"] == ordinal:
            return (
                f"ctx {round(row['context_tokens'] / 1000)}k"
                f" · {round(row['window_share'] * 100)}%"
                f" · {row['tokens_per_turn']}/turn"
            )
    raise KeyError(f"{stem}: session_cost {date}#{ordinal} resolves to no context row")


def chart_describe(atom: dict, store: dict | None = None) -> list[str]:
    """The `### Chart source` block for an atom whose chart is a reduction of a committed store.

    Sibling of describe(): same block shape, read from data instead of a drawing. `store`
    overrides the file read so a test can hand in a fixture.
    """
    name, reduce, form, relation, negative = chart_atoms()[atom["stem"]]
    values = reduce(store if store is not None else load_store(name))
    return [
        "",
        f"**What the atom's own store measures** — `{name}` (recomputed at every run)",
        "",
        f"- form: `{form}`",
        f"- values, each read from `{name}`:",
        *[f"  - {k.replace('_', ' ')}: `{v}`" for k, v in values.items()],
        f"- relation: {relation.format(**values)}",
        f"- negative: {negative.format(**values)}",
        "- draw an equivalent from these values. Add no tick, no axis and no series"
        " that is not in this list.",
    ]


def deck_thesis() -> str | None:
    """The one sentence the whole deck climbs toward -- deck.json `talk.thesis`."""
    return json.loads(DECK.read_text(encoding="utf-8")).get("talk", {}).get("thesis")


def load_ladder() -> list[dict]:
    """The six rungs in climbing order -- content/rungs.json is the one place they are written."""
    rows = json.loads(LADDER.read_text(encoding="utf-8"))["rungs"]
    return sorted(rows, key=lambda r: r["order"])


def slot_rungs() -> dict[str, dict]:
    """Per story slot id, in deck.json order: its rungs.json row plus the slot's `step` and `chip`.
    deck.json owns which slot stands on which rung (a rung may repeat); rungs.json owns the ladder.
    `chip: "topic"` resolves to the slot's `topic` here, so the chip never re-types it; any other
    chip value, or a topic chip on a slot with no topic, is refused."""
    ladder = {r["rung"]: r for r in load_ladder()}
    out = {}
    for s in json.loads(DECK.read_text(encoding="utf-8"))["slots"]:
        if "rung" not in s:
            continue
        if (row := ladder.get(s["rung"])) is None or not s.get("step"):
            raise SystemExit(
                f"deck.json slot {s['id']}: rung {s['rung']!r} not in rungs.json, or no step"
            )
        chip = s.get("chip")
        if chip is not None and (chip != "topic" or not s.get("topic")):
            raise SystemExit(
                f'deck.json slot {s["id"]}: chip {chip!r} is not "topic" on a slot with a topic'
            )
        out[s["id"]] = {**row, "step": s["step"], "chip": chip and s["topic"]}
    return out


def topic_page(stem: str) -> tuple[str, str]:
    """(title, body) of one content/topics/ page, frontmatter stripped."""
    text = (TOPICS / f"{stem}.md").read_text(encoding="utf-8")
    _, fm, body = text.split("---\n", 2)
    title = next(
        ln.split(":", 1)[1].strip() for ln in fm.splitlines() if ln.startswith("title:")
    )
    return title, body.strip()


def demoted(body: str) -> str:
    """A topic body with its headings pushed two levels down, as the pack prints it."""
    return "\n".join(
        "##" + ln if ln.startswith("#") else ln for ln in body.splitlines()
    )


def slot_atoms(slot: dict) -> list:
    return slot["atoms"] + [a for sec in slot["sections"] for a in sec["atoms"]]


def topics_of(atoms: list) -> list[str]:
    seen: list[str] = []
    for a in atoms:
        t = a["frontmatter"].get("topic")
        if t and t not in seen:
            seen.append(t)
    return seen


def storyline() -> list[str]:
    """The vision's ruled North-star paragraphs, one per STORYLINE_LEADS entry that is found."""
    paras = (
        (ROOT / content_root.policy("VISION")).read_text(encoding="utf-8").split("\n\n")
    )
    leads = content_root.policy("STORYLINE_LEADS")
    return [p.strip() for lead in leads for p in paras if p.startswith(lead)]


def sidecars_for(atoms: list) -> list[str]:
    """Every sidecar (ROOT-relative path) whose frontmatter `topic` an atom cites, by path."""
    topics = set(topics_of(atoms))
    return [
        str(p.relative_to(ROOT))
        for p in sorted(SIDECARS.rglob("*.md"))
        if sidecar(p)[0] in topics
    ]


def sidecar(path: Path) -> tuple[str, str]:
    """(topic, body) of one sidecar, frontmatter stripped."""
    _, fm, body = path.read_text(encoding="utf-8").split("---\n", 2)
    topic = next(
        (
            ln.split(":", 1)[1].strip()
            for ln in fm.splitlines()
            if ln.startswith("topic:")
        ),
        "",
    )
    return topic, body.strip()


def chapter_lessons(atoms: list) -> dict[str, str]:
    """Per cited `source_chapter`, its LESSON_HEADINGS sections verbatim; none -> skipped."""
    headings = tuple(content_root.policy("LESSON_HEADINGS"))
    out: dict[str, str] = {}
    for a in atoms:
        ch = a["frontmatter"].get("source_chapter")
        if not ch or ch in out:
            continue
        secs = (JOURNEY / f"{ch}.md").read_text(encoding="utf-8").split("\n## ")
        kept = ["## " + s.strip() for s in secs if f"## {s}".startswith(headings)]
        if kept:
            out[ch] = "\n\n".join(kept)
    return out


TRAILER_SLOT = "open"  # its atoms preview the rungs; each is owed one callback


def connectives_owed(parsed: list, scope: set[str] | None = None) -> dict[str, dict]:
    """Per rung slot in scope: `head` (the open, then its callbacks) and `tail` (the close).
    A callback is owed only while TRAILER_SLOT is in scope too -- its anchor must ship.
    A trailer of rung order n seats in the n-th rung slot in content/deck.json slot order (v1's one-slot-per-rung
    seating, kept now that a rung may own two slots and another none)."""
    story = list(slot_rungs())
    by_rung = {
        r["rung"]: story[r["order"] - 1]
        for r in load_ladder()
        if r["order"] <= len(story)
    }
    live = [s for s in parsed if scope is None or s["id"] in scope]
    out = {
        s["id"]: {
            "head": [{"id": f"bridge--{s['id']}--open", "kind": "bridge"}],
            "tail": [{"id": f"bridge--{s['id']}--close", "kind": "bridge"}],
        }
        for s in live
        if s["id"] in story and slot_atoms(s)
    }
    for s in live:
        for a in slot_atoms(s) if s["id"] == TRAILER_SLOT else []:
            if (seat := by_rung.get(a["frontmatter"]["rung"])) in out:
                out[seat]["head"].append(
                    {
                        "id": f"callback--{a['stem']}",
                        "kind": "callback",
                        "trailer": a["stem"],
                    }
                )
    return out


def context_manifest(pid: str, atoms: list, ctx: dict) -> dict:
    """The sources the fused pack PROMISES to carry -- computed from the context, never from the
    render. It owes every connective, one thread per atom AND every atom body as a slide."""
    return {
        "pack": pid,
        "promises": {
            "thesis": "talk.thesis",
            # the stamp session_ctx_for resolves, for every atom that carries a key
            "session_context": [
                a["stem"] for a in atoms if session_ctx_for(a["frontmatter"], a["stem"])
            ],
            "claims": [c["slot"] for c in ctx["claims"]],
            "ladder": [r["rung"] for r in load_ladder()],
            "rungs": ctx["rungs"],
            "topics": ctx["topics"],
            "storyline": list(content_root.policy("STORYLINE_LEADS")),
            "sidecars": sidecars_for(atoms),
            "lessons": list(chapter_lessons(atoms)),
            "atoms": [a["stem"] for a in atoms],
            "form_params": list(forms.DRAWABLE),
            "pool": ctx["pool"],
            "budget": ctx["budget"],
        },
        "slides_owed": [{"id": a["stem"], "kind": "atom"} for a in atoms]
        + [{"id": c["id"], "kind": c["kind"]} for c in ctx["connectives"]],
        # a thread is never a slide, so it is owed apart.
        "threads_owed": [f"thread--{a['stem']}" for a in atoms],
    }


def missing_promises(md: str, manifest: dict, atoms: list) -> list[str]:
    """Every promised source whose own text is absent from the rendered pack."""
    pr = manifest["promises"]
    claims = {
        s["id"]: s["claim"]
        for s in json.loads(DECK.read_text(encoding="utf-8"))["slots"]
    }
    gone = [f"claim: {sid}" for sid in pr["claims"] if claims[sid] not in md]
    thesis = deck_thesis()
    if pr.get("thesis") and not (thesis and thesis in md):
        gone.append(f"thesis: {pr['thesis']}")
    ladder = {r["rung"]: r for r in load_ladder()}
    gone += [f"ladder: {r}" for r in pr["ladder"] if ladder[r]["here_if"] not in md]
    gone += [f"rung: {r}" for r in pr["rungs"] if f"**{r}** ← this pack" not in md]
    gone += [f"topic: {t}" for t in pr["topics"] if demoted(topic_page(t)[1]) not in md]
    story = {
        lead: p
        for lead in content_root.policy("STORYLINE_LEADS")
        for p in storyline()
        if p.startswith(lead)
    }
    gone += [
        f"storyline: {s}"
        for s in pr["storyline"]
        if s not in story or story[s] not in md
    ]
    gone += [
        f"sidecar: {p}"
        for p in pr["sidecars"]
        if demoted(sidecar(ROOT / p)[1]) not in md
    ]
    lessons = chapter_lessons(atoms)
    gone += [
        f"lessons: {c}" for c in pr["lessons"] if lessons_block(lessons[c]) not in md
    ]
    gone += [
        f"form_params: {f}" for f in pr["form_params"] if form_params_line(f) not in md
    ]
    gone = list(dict.fromkeys(gone))
    by_stem = {a["stem"]: a for a in atoms}
    for stem in pr["session_context"]:
        a = by_stem[stem]
        if session_block(session_ctx_for(a["frontmatter"], stem)) not in md:
            gone.append(f"session_context: {stem}")
    for stem in pr["atoms"]:
        a = by_stem.get(stem)
        if a is None or not all(a[k] and a[k] in md for k in ("prose", "evidence")):
            gone.append(f"atom: {stem}")
    for stem in [s for s in pr["pool"] if s not in pr["atoms"]]:
        a = by_stem.get(stem)
        if a is None or not all(a[k] and a[k] in md for k in ("prose", "evidence")):
            gone.append(f"pool: {stem}")
    if any(line not in md for line in budget_lines(pr["budget"], len(pr["pool"]))):
        gone.append("budget")
    return gone


def render_context(ctx: dict) -> list[str]:
    parts = [
        "## Context — what this pack sits inside",
        "",
        "Read this before the atoms. None of it is an atom, and none of it may be quoted as evidence.",
        "",
        *(
            [
                "### The thesis — the one sentence every slide climbs toward",
                "",
                ctx["thesis"],
                "",
            ]
            if ctx.get("thesis")
            else []
        ),
        *(
            ["### The storyline — ruled, the arc the deck tells", ""]
            + [x for p in ctx["storyline"] for x in (p, "")]
            if ctx.get("storyline")
            else []
        ),
        "### The ladder",
        "",
        "| # | rung | from | unit of instruction | you're here if… | the next move |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in load_ladder():
        name = (
            f"**{r['rung']}** ← this pack" if r["rung"] in ctx["rungs"] else r["rung"]
        )
        parts.append(
            f"| {r['order']} | {name} | {r['from']} | {r['unit']} | {r['here_if']} | {r['next_move']} |"
        )
    parts += ["", "### The narrative — every slot's claim, in running order", ""]
    parts += [f"- `{c['slot']}`: {c['claim']}" for c in ctx["claims"]]
    parts.append("")
    for stem in ctx["topics"]:
        title, body = topic_page(stem)
        parts += [
            f"### Topic `{stem}` — {title} (the whole deck)",
            "",
            demoted(body),
            "",
        ]
    for path in ctx.get("sidecars", []):
        parts += [f"### Sidecar `{path}`", "", demoted(sidecar(ROOT / path)[1]), ""]
    for ch, text in ctx.get("lessons", {}).items():
        parts += [f"### Chapter `{ch}` — what didn't work, what I learned", ""]
        parts += [lessons_block(text), ""]
    return parts + ["---", ""]


def lessons_block(text: str) -> str:
    """A chapter's lesson sections with their `##` pushed under the pack's `###` chapter line."""
    return "\n".join(
        "##" + ln if ln.startswith("#") else ln for ln in text.splitlines()
    )


def item_limits(form: str, key: str) -> str:
    """` (min-max)` for a list key, ` (min+)` when uncapped, "" for a scalar."""
    if (low := forms.REQUIRES[form][key]) is None:
        return ""
    top = forms.MAX_ITEMS.get(form, {}).get(key)
    deep = (
        f", ≤ {forms.BRANCH_CHILDREN_MAX} children each"
        if form == "tree_branching"
        else ""
    )
    return f" ({low}-{top}{deep})" if top else f" ({low}+)"


def form_params_line(form: str) -> str:
    """One form's param keys as the pack prints them -- read off forms.REQUIRES and
    forms.OPTIONAL, never hand-typed. Required keys first, then the optional keys the drawer
    reads with `.get` and draws only when supplied, so a form with `.get` keys is no longer
    under-described in the pack."""
    req = ", ".join(f"`{k}`{item_limits(form, k)}" for k in forms.REQUIRES[form])
    opt = [f"`{k}`" for k in forms.OPTIONAL[form]]
    line = f"- `{form}`: {req}"
    if opt:
        line += " · optional: " + ", ".join(opt)
    return line


def render_form_params() -> list[str]:
    parts = [
        "### Form params",
        "",
        "The `params` keys each drawable form consumes, a list key with its item count:",
        "",
    ]
    parts += [form_params_line(f) for f in forms.DRAWABLE]
    return parts + ["", "---", ""]


def routing_table() -> list[str]:
    """Generated from forms.catalog() at every run -- a hand-copied table is the defect."""
    rows = [f"| {when} | `{form}` | {prio} |" for form, when, prio in forms.catalog()]
    return [
        "## Routing table",
        "",
        "| when | form | priority |",
        "| --- | --- | --- |",
        *rows,
        "",
        "---",
        "",
    ]


def session_block(stamp: str) -> str:
    """The per-atom session line the pack prints -- missing_promises matches this exact text."""
    return f"### Session context (the session this atom was measured in)\n\n{stamp}"


def render_atoms(atoms: list, gif_notes: dict[str, str] | None = None) -> list[str]:
    """One `##` block per atom -- full prose, evidence, notes and described visual."""
    charts = chart_atoms()
    parts: list[str] = []
    for a in atoms:
        fm = a["frontmatter"]
        parts += [
            f"## `{a['stem']}`",
            "",
            f"- title: **{fm['title']}**",
            f"- level: `{fm['level']}` · evidence: `{fm['evidence']}` · rung: `{fm['rung']}`",
            f"- question: {fm['question']}",
            "",
            "### Prose (every fact and number a body line states comes from here)",
            "",
            a["prose"],
            "",
            "### Evidence (quoted verbatim on the slide, never in a label)",
            "",
            f"> {a['evidence']}",
            "",
        ]
        if stamp := session_ctx_for(fm, a["stem"]):
            parts += [session_block(stamp), ""]
        notes = fm.get("notes") or []
        if notes:
            parts += (
                ["### Speaker notes (carried through unchanged)", ""]
                + [f"- {n}" for n in notes]
                + [""]
            )
        # A store-read chart replaces the picture description: one source per atom, never two
        # numbers that can drift apart.
        if a["stem"] in charts:
            parts += ["### Chart source"] + chart_describe(a) + [""]
        elif a["images"]:
            parts += ["### Visual source"] + describe(a, gif_notes) + [""]
        parts += ["---", ""]
    return parts


FUSED_HEADER = """# Pack `deck` — the whole deck, one fused turn

**First, the set:** return `deck_set` — every atom below, reserve included, is kept (seated in a
slot, in running order) or cut, and every slot in `order`; the budget is `## The set budget`. Then owe, over the deck as it
stands, **{n} connective slides** ({b} bridges, {c} callbacks), **one thread per kept atom** AND a
body for every kept atom — the repo recomputes the owed ids over your set. Contracts:
`deck-skeleton.md`, `deck-visuals.md`. Name each atom's form from the routing table below (the
first row true of the atom); its `params` keys are that form's `### Form params` line.

---
"""


def pool_atoms(parsed: list) -> list:
    """Every atom the set chooses from, reserve included, in deck order."""
    return [a for s in parsed for a in slot_atoms(s)]


def set_budget(parsed: list) -> dict:
    """build_spec's set budget over `parsed`; imported here, build_spec imports packs."""
    from build_spec import pin_first, pin_last, slot_floors

    slots = [s["id"] for s in parsed]
    return {
        "keep_atoms": content_root.policy("KEEP_ATOMS"),
        "slot_floor": content_root.policy("SLOT_FLOOR"),
        "floors": slot_floors(parsed),
        "sections": {
            s["id"]: [x["id"] for x in s["sections"]] for s in parsed if s["sections"]
        },
        "pin_first": [i for i in pin_first() if i in slots],
        "pin_last": [i for i in pin_last() if i in slots],
        "rungs": [
            sid
            for sid, r in sorted(slot_rungs().items(), key=lambda kv: kv[1]["order"])
            if sid in slots
        ],
    }


def _ticks(ids: list[str], sep: str) -> str:
    return sep.join(f"`{i}`" for i in ids)


def order_lines(budget: dict) -> list[str]:
    """`order`'s budget lines: every slot once, the present pins at their ends, the rungs ascending."""
    ends = []
    if budget["pin_first"]:
        ends.append(f"{_ticks(budget['pin_first'], ' then ')} first")
    if budget["pin_last"]:
        ends.append(f"{_ticks(budget['pin_last'], ' then ')} last")
    lines = [
        "- `order` names every slot once"
        + (": " + "; ".join(ends) if ends else "")
        + "."
    ]
    if rungs := budget["rungs"]:
        span = [rungs[0], rungs[-1]] if len(rungs) > 1 else rungs
        lines.append(
            f"- {_ticks(span, ' … ')} ascending; every other slot anywhere between."
        )
    return lines


def budget_lines(budget: dict, n_pool: int) -> list[str]:
    """The `## The set budget` lines -- missing_promises matches each one verbatim."""
    return [
        f"- keep exactly **{budget['keep_atoms']}** of the {n_pool} pool atoms and cut the"
        f" other {n_pool - budget['keep_atoms']}.",
        f"- per-slot floor, min({budget['slot_floor']}, the slot's atoms today): "
        + ", ".join(f"`{sid}` {n}" for sid, n in budget["floors"].items()),
        *(
            f"- slot `{sid}` seats a kept atom in one of its sections: "
            + ", ".join(f"`{x}`" for x in secs)
            for sid, secs in budget["sections"].items()
        ),
        "- any other slot takes no `section`; `reserve` is never a seat.",
        *order_lines(budget),
    ]


def skeleton_context(parsed: list) -> dict:
    """The whole-deck ctx: every slot claim, all six rungs, every topic page, every connective,
    the pool's stems and the set budget."""
    deck = json.loads(DECK.read_text(encoding="utf-8"))["slots"]
    owed = connectives_owed(parsed)
    atoms = skeleton_atoms(parsed)
    return {
        "thesis": deck_thesis(),
        "storyline": storyline(),
        "sidecars": sidecars_for(atoms),
        "lessons": chapter_lessons(atoms),
        "claims": [{"slot": s["id"], "claim": s["claim"]} for s in deck],
        "rungs": [r["rung"] for r in load_ladder()],
        "topics": sorted(p.stem for p in TOPICS.glob("*.md")),
        "connectives": [
            c
            for s in deck
            if s["id"] in owed
            for c in owed[s["id"]]["head"] + owed[s["id"]]["tail"]
        ],
        "pool": [a["stem"] for a in pool_atoms(parsed)],
        "budget": set_budget(parsed),
    }


def skeleton_atoms(parsed: list) -> list:
    """Every shipped atom outside RESERVE_SLOT, in deck order."""
    return [a for s in parsed if s["id"] != RESERVE_SLOT for a in slot_atoms(s)]


def render_skeleton(
    parsed: list, ctx: dict, gif_notes: dict[str, str] | None = None
) -> str:
    """The fused pack: header, set budget, context, routing table, form params, every slot with
    its sections, then the reserve."""
    conn = ctx["connectives"]
    parts = [
        FUSED_HEADER.format(
            n=len(conn),
            b=sum(1 for c in conn if c["kind"] == "bridge"),
            c=sum(1 for c in conn if c["kind"] == "callback"),
        ),
        "## The set budget",
        "",
        *budget_lines(ctx["budget"], len(ctx["pool"])),
        "",
        *render_context(ctx),
        *routing_table(),
        *render_form_params(),
    ]
    reserve = []
    for slot in parsed:
        if slot["id"] == RESERVE_SLOT:
            reserve += slot_atoms(slot)
            continue
        if not slot_atoms(slot):
            continue
        parts += [f"## Slot `{slot['id']}` — {slot['title']}", ""]
        parts += render_atoms(slot["atoms"], gif_notes)
        for sec in slot["sections"]:
            parts += [
                f"## Section `{sec['id']}` — {sec['title']} (slot `{slot['id']}`)",
                "",
            ]
            parts += render_atoms(sec["atoms"], gif_notes)
    if reserve:
        parts += ["## Reserve — kept only if you promote it into a slot", ""]
        parts += render_atoms(reserve, gif_notes)
    return "\n".join(parts)


def main(argv: list[str], gif_notes: dict[str, str] | None = None) -> int:
    flags = [a for a in argv if a.startswith("--")]
    argv = [a for a in argv if not a.startswith("--")]
    if flags != ["--fused"] or not argv:
        print("usage: packs.py parsed.json [outdir] --fused", file=sys.stderr)
        return 2
    parsed = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    outdir = Path(argv[1]) if len(argv) > 1 else OUT
    outdir.mkdir(parents=True, exist_ok=True)
    ctx = skeleton_context(parsed)
    atoms = skeleton_atoms(parsed)
    md = render_skeleton(parsed, ctx, gif_notes)
    manifest = context_manifest(FUSED_PACK, atoms, ctx)
    size, cap = len(md.encode()), content_root.policy("PACK_CAP_BYTES")
    print(f"{size} B of PACK_CAP_BYTES {cap}")
    if size > cap:
        print(
            f"  OVER CAP by {size - cap} B -- nothing written",
            file=sys.stderr,
        )
        return 1
    (outdir / f"{FUSED_PACK}.md").write_text(md)
    (outdir / f"{FUSED_PACK}.context.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )
    owed = manifest["slides_owed"]
    print(
        f"wrote fused deck pack: {len(atoms)} atom bodies owed,"
        f" {sum(1 for x in owed if x['kind'] == 'bridge')} bridges +"
        f" {sum(1 for x in owed if x['kind'] == 'callback')} callbacks +"
        f" {len(manifest['threads_owed'])} threads owed"
        f" -> {outdir.relative_to(ROOT)}"
    )
    pool = pool_atoms(parsed)
    gone = [f"{FUSED_PACK}: {mm}" for mm in missing_promises(md, manifest, pool)]
    for line in gone:
        print(f"  PROMISED, NOT CARRIED -- {line}", file=sys.stderr)
    return 1 if gone else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
