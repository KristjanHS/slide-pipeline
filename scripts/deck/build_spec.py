#!/usr/bin/env python3
"""Assemble the deck spec from the authored visual entries, and audit every one of them.

Usage: build_spec.py parsed.json spec.json [slot,slot|all] [--partial] [--tier=S|B]

The spec is built from the MANIFEST -- every slide the bundle plans -- and never from
whatever happens to be authored. An atom with no entry becomes a loud `todo` slide, so the
deck always carries its full slide count and an unfinished pack is visible in the deck
itself rather than showing up as a deck that is quietly too short. The bridges and callbacks
`connectives_owed()` computes are planned and todo-filled the same way.

Authored entries are DATA, not code: `content/deck/authored/*.json`, one file per pack,
keyed by slide id, each carrying its `kind`. Nothing in this file is authored per slide.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import content_root  # noqa: E402  (same directory, not installed)

AUTHORED = content_root.ROOT / "content/deck/authored"
THEME = json.loads((HERE / "theme.json").read_text())
DECK = content_root.ROOT / "content" / "deck.json"
# The cut rank: a fixed order. BEATS, RATIO_TARGET, KEEP_ATOMS, SLOT_FLOOR and MACHINE_NOTE
# are read at call time through content_root.policy().
CUT_RANKS = ("core", "support", "spare")
# deck.json's appendix slot: stays in the pptx, sits outside the ratio's population.
RESERVE_SLOT = "reserve"
# The fused turn's clean `deck_set`, beside authored/ -- never in it (load_authored globs *.json).
DECK_SET = content_root.ROOT / "content/deck/deck-set.json"
DECK_SET_KEY = "deck_set"


def _pinned(where: str) -> list[str]:
    """deck.json's slot ids pinned `where`, in list order; read at call time, never at import."""
    slots = json.loads(DECK.read_text(encoding="utf-8"))["slots"]
    return [s["id"] for s in slots if s.get("pin") == where]


def pin_first() -> list[str]:
    """A set's `order` opens with these."""
    return _pinned("first")


def pin_last() -> list[str]:
    """A set's `order` closes with these."""
    return _pinned("last")


from kinds import KINDS  # noqa: E402  (same directory, not installed)
from audit import (  # noqa: E402, F401  (same directory; re-exported for every `b.` importer)
    ISO_DATE,
    LEAK,
    MONTH,
    _licence,
    _unsourced,
    _words,
    banned,
)
from forms import (  # noqa: E402  (same directory, not installed)
    DRAWABLE,
    FIGURE_FIELD,
    TOPOLOGIES,
    UNKNOWN,
    UNKNOWN_MARK,
    leaks,
    machine_notes,
    params_problems,
    route,
)
from packs import (  # noqa: E402  (same directory, not installed)
    chart_atoms,
    chart_describe,
    connectives_owed,
    load_ladder,
    session_ctx_for,
    skeleton_atoms,
    slot_rungs,
    store_for,
)


# A thread is pass 1's plan for one atom -- loaded and audited, never a slide, in no ratio.
THREAD = "thread"
SKELETON = "skeleton.json"


# ---- the authored entries, loaded as data ----
def load_authored(directory: Path = AUTHORED) -> tuple[dict, dict]:
    """slide id -> entry, and slide id -> the pack file it came from. Duplicates are refused."""
    entries, origin = {}, {}
    for path in sorted(directory.glob("*.json")):
        for stem, entry in json.loads(path.read_text()).items():
            if stem in entries:
                raise SystemExit(
                    f"slide {stem} authored twice: {origin[stem]} and {path.name}"
                )
            if entry.get("kind") not in ("atom", THREAD, *ANCHORS):
                raise SystemExit(
                    f"slide {stem} in {path.name}: kind {entry.get('kind')!r} is not one of "
                    f"{'|'.join(('atom', THREAD, *ANCHORS))}"
                )
            topo = entry.get("topology")
            if topo is not None and topo not in TOPOLOGIES:
                raise SystemExit(
                    f"atom {stem} in {path.name}: topology {topo!r} is not one of "
                    f"{'|'.join(TOPOLOGIES)}"
                )
            entries[stem], origin[stem] = entry, path.name
    return entries, origin


def load_set(path: Path | None = None) -> dict | None:
    """The stored deck_set, or None when no set has landed yet."""
    path = path or DECK_SET
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def slot_floors(parsed: list) -> dict[str, int]:
    """Per non-reserve slot: min(SLOT_FLOOR, its atom count today)."""
    return {
        s["id"]: min(content_root.policy("SLOT_FLOOR"), len(slot_atoms(s)))
        for s in parsed
        if s["id"] != RESERVE_SLOT
    }


def machine_note() -> re.Pattern:
    """A receipt tag or provenance line in the notes pane: a build problem on any slide kind."""
    return re.compile(content_root.policy("MACHINE_NOTE"))


SECTION_N = re.compile(r"^Section \d+ — ")


def apply_set(parsed: list, deck_set: dict | None) -> list:
    """Drop cut stems, seat kept ones, order each place by kept rank and the slots by `order`; an
    unnamed stem or an unknown seat stays put, and a slot or section the set empties is dropped."""
    if not deck_set:
        return parsed
    kept, cut = deck_set.get("kept") or [], set(deck_set.get("cut") or [])
    places = {(s["id"], None) for s in parsed} | {
        (s["id"], sec["id"]) for s in parsed for sec in s["sections"]
    }
    seat = {k["stem"]: (k.get("slot"), k.get("section")) for k in kept}
    rank = {k["stem"]: i for i, k in enumerate(kept)}
    buckets: dict = {p: [] for p in places}
    for slot, sec, a in walk(parsed, {s["id"] for s in parsed}):
        if a is not None and a["stem"] not in cut:
            own = (slot["id"], sec["id"] if sec else None)
            buckets[seat[a["stem"]] if seat.get(a["stem"]) in places else own].append(a)
    for atoms in buckets.values():
        atoms.sort(key=lambda a: rank.get(a["stem"], len(rank)))
    out = []
    for s in parsed:
        secs = [
            {**sec, "atoms": buckets[(s["id"], sec["id"])]}
            for sec in s["sections"]
            if buckets[(s["id"], sec["id"])] or not sec["atoms"]
        ]
        new = {**s, "atoms": buckets[(s["id"], None)], "sections": secs}
        if slot_atoms(new) or not slot_atoms(s):
            out.append(new)
    at = {sid: i for i, sid in enumerate(deck_set["order"])}
    # the bundle numbers each title by its deck.json seat; renumber by the running order
    return [
        {**s, "title": SECTION_N.sub(f"Section {i} — ", s["title"], count=1)}
        for i, s in enumerate(sorted(out, key=lambda s: at[s["id"]]), 1)
    ]


def set_refusals(deck_set, parsed: list) -> list[str]:
    """Every reason the returned/stored set cannot stand, each line prefixed `deck_set: `."""
    p = f"{DECK_SET_KEY}: "
    kept, cut, order = (
        (deck_set.get("kept"), deck_set.get("cut"), deck_set.get("order"))
        if isinstance(deck_set, dict)
        else (None, None, None)
    )
    if not (
        isinstance(kept, list)
        and isinstance(cut, list)
        and all(isinstance(k, dict) and isinstance(k.get("stem"), str) for k in kept)
        and all(isinstance(k.get("slot"), str) for k in kept)
        and all(isinstance(c, str) for c in cut)
        and isinstance(order, list)
        and all(isinstance(o, str) for o in order)
    ):
        return [p + "not {kept: [{stem, slot, section?}], cut: [stem], order: [slot]}"]
    pool = [a["stem"] for s in parsed for a in slot_atoms(s)]
    stems = [k["stem"] for k in kept]
    named = stems + cut
    problems = [p + f"unknown stem {s}" for s in dict.fromkeys(named) if s not in pool]
    problems += [
        p + f"{s} listed twice"
        for lst in (stems, cut)
        for s in dict.fromkeys(lst)
        if lst.count(s) > 1
    ]
    problems += [p + f"{s} both kept and cut" for s in dict.fromkeys(stems) if s in cut]
    problems += [p + f"{s} neither kept nor cut" for s in pool if s not in named]
    by_id = {s["id"]: s for s in parsed}
    for k in kept:
        slot, sec = by_id.get(k["slot"]), k.get("section")
        secs = [x["id"] for x in slot["sections"]] if slot else []
        if slot is None or slot["id"] == RESERVE_SLOT:
            problems.append(p + f"{k['stem']}: unknown or reserve slot {k['slot']!r}")
        elif secs and sec not in secs:
            problems.append(
                p + f"{k['stem']}: slot {slot['id']} needs a section of {secs}"
            )
        elif not secs and sec is not None:
            problems.append(p + f"{k['stem']}: slot {slot['id']} takes no section")
    keep = content_root.policy("KEEP_ATOMS")
    if len(kept) != keep:
        problems.append(p + f"{len(kept)} kept, KEEP_ATOMS is {keep}")
    seated = [k.get("slot") for k in kept]
    problems += [
        p + f"slot {sid} keeps {seated.count(sid)}, under its floor {floor}"
        for sid, floor in slot_floors(parsed).items()
        if seated.count(sid) < floor
    ]
    return problems + [p + line for line in order_refusals(order, parsed)]


def order_refusals(order: list[str], parsed: list) -> list[str]:
    """Every reason `order` cannot run the talk: each slot once, the pins at their ends, no climb-down."""
    ids = [s["id"] for s in parsed]
    problems = [
        f"order names unknown slot {o}" for o in dict.fromkeys(order) if o not in ids
    ]
    problems += [
        f"order names {o} twice" for o in dict.fromkeys(order) if order.count(o) > 1
    ]
    problems += [f"order misses slot {i}" for i in ids if i not in order]
    if problems:
        return problems
    first = [i for i in pin_first() if i in ids]
    last = [i for i in pin_last() if i in ids]
    if order[: len(first)] != first:
        problems.append(f"order must start {first}")
    if order[len(order) - len(last) :] != last:
        problems.append(f"order must end {last}")
    ladder, reached = {sid: r["order"] for sid, r in slot_rungs().items()}, 0
    for sid in order:
        if (n := ladder.get(sid)) is not None:
            if n < reached:
                problems.append(f"order climbs down at {sid}: rung {n} after {reached}")
            reached = max(reached, n)
    return problems


# ---- the audit: the slide may add no word the atom does not have ----
def strings_in(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings_in(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings_in(v)


def norm(s: str) -> str:
    s = s.replace("`", "").replace("’", "'").replace("\n", " ")
    return re.sub(r"\s+", " ", s).lower()


def atom_text(atom: dict) -> str:
    """The atom's own words, normalised: what every entry string must be found in."""
    # Scope is prose + the Evidence quote + title + notes ONLY: the commentary paragraph
    # parse_deck keeps as "ev_commentary" (after the blockquote) is invisible here, so a
    # figure or phrase that lives only there reds "not in atom" -- move it into the prose.
    fm = atom["frontmatter"]
    return norm(
        " ".join(
            [
                atom["prose"],
                atom["evidence"],
                fm["title"],
                " ".join(fm.get("notes") or []),
                # A store-read chart admits the numbers and labels its block carries -- the
                # data file the description names (deck-visuals.md, "The audit binds the
                # description too"). A value in neither the atom nor the store still reds.
                # Only the value, relation and negative lines: the block's fixed prose
                # ("draw an equivalent...") must not become an admitted fragment.
                *(
                    ln
                    for ln in (
                        chart_describe(atom) if atom.get("stem") in chart_atoms() else []
                    )
                    if ln.startswith(("  - ", "- relation:", "- negative:"))
                ),
            ]
        )
    )


# The policy tables, derived from the one registry (kinds.py), never restated here.
# A kind with no policy row reds in audit(): it is never waved through.
KIND_POLICY = {k: r.policy for k, r in KINDS.items() if r.policy}
ANCHORS = {k: r.anchors for k, r in KINDS.items() if r.anchors}
PAGES = tuple(k for k, r in KINDS.items() if r.page)
PAGE_READS_ATOMS = tuple(k for k, r in KINDS.items() if r.page_reads_atoms)


RUNG_KEYS = (
    "rung",
    "rung_total",
    "rung_label",
)  # the anchor's stamps: chrome, never copy


def texts_in(obj):
    """strings_in, plus every bare number as its text."""
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        yield str(obj)
    elif isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from texts_in(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from texts_in(v)


def audit_interpretive(entry: dict, atoms: dict) -> list[str]:
    """A bridge or callback: its own sentence, no number, no date, anchored on shipped atoms."""
    kind = entry["kind"]
    texts = [
        t for k, v in entry.items() if k not in ("kind", "anchors") for t in texts_in(v)
    ]
    problems = _licence(kind, texts)
    anchors = entry.get("anchors") or []
    if len(anchors) != ANCHORS[kind] or len(set(anchors)) != len(anchors):
        problems.append(
            f"{kind} names {len(anchors)} anchors, owes {ANCHORS[kind]} distinct"
        )
    problems += [
        f"{kind} anchor does not resolve: {a}" for a in anchors if a not in atoms
    ]
    return problems


def audit_thread(tid: str, entry: dict, stems: set[str]) -> list[str]:
    """A thread plans one atom's link: its own line, no number, no date, toward another stem."""
    own = tid.removeprefix(f"{THREAD}--")
    line, toward = entry.get("line"), entry.get("toward") or []
    problems = [] if own in stems else [f"thread names no shipped atom: {own}"]
    if not isinstance(line, str) or not line.strip():
        return problems + ["thread carries no line"]
    problems += _licence(THREAD, [line])
    if not toward:
        problems.append("thread names no toward stem")
    problems += [f"thread points at itself: {t}" for t in toward if t == own]
    return problems + [
        f"thread toward does not resolve: {t}" for t in toward if t not in stems
    ]


def skeleton_short(parsed: list, entries: dict, origin: dict) -> list[str]:
    """Once skeleton.json exists, every connective and thread pass 1 owes, not yet authored."""
    if SKELETON not in origin.values():
        return []
    owed = [
        c["id"]
        for seats in connectives_owed(parsed).values()
        for c in seats["head"] + seats["tail"]
    ] + [f"{THREAD}--{a['stem']}" for a in skeleton_atoms(parsed)]
    return [i for i in owed if i not in entries]


def audit_page(entry: dict, atoms: dict, deck_src: str) -> list[str]:
    """Cover, TOC, Summary: a number or date must be in deck.json (Summary: or a shipped atom)."""
    skip = ("kind", *RUNG_KEYS)
    texts = [t for k, v in entry.items() if k not in skip for t in texts_in(v)]
    src, where = deck_src, "deck.json"
    if entry["kind"] in PAGE_READS_ATOMS:
        src = " ".join([deck_src, *(atom_text(a) for a in atoms.values())])
        where = "deck.json or a shipped atom"
    return _words(texts) + [p for t in texts for p in _unsourced(norm(t), src, where)]


def audit_seat(entry: dict, owed: dict, slot_stems: set[str]) -> list[str]:
    """A bridge anchors in its own slot at least once; a callback anchors on its own trailer."""
    anchors = entry.get("anchors") or []
    if "trailer" in owed:
        return (
            []
            if anchors == [owed["trailer"]]
            else [f"callback anchor is not its trailer {owed['trailer']}: {anchors}"]
        )
    if slot_stems.intersection(anchors):
        return []
    return [f"bridge names no anchor in its own slot {entry['slot']}: {anchors}"]


def connective(
    owed: dict, slot: dict, entries: dict, shipped: dict
) -> tuple[dict, list]:
    """One owed bridge or callback: its authored entry audited, or a todo slide in its seat."""
    sid, kind = owed["id"], owed["kind"]
    seat = sid.rsplit("--", 1)[-1] if kind == "bridge" else "callback"
    common = {"stem": sid, "slot": slot["id"], "section": None, "reveals": 1}
    au = entries.get(sid)
    if au is None or au["kind"] != kind:
        todo = {
            **common,
            "kind": "todo",
            "title": f"{slot['title']} — {seat}",
            "notes": [],
            "hole_lines": [f"no {kind} authored", sid],
        }
        return todo, []
    # the seat's stamps win: an entry cannot re-home itself, nor pre-empt stamp()'s rung
    e = {**{k: v for k, v in au.items() if k not in RUNG_KEYS}, **common}
    e["tag"] = f"{slot['title']} · {seat.upper()}"
    if kind == "callback":  # the trailer atom's own title, the line the callback echoes
        trailer = shipped.get(sid.split("--", 1)[1], {})
        e["previewed"] = trailer.get("frontmatter", {}).get("title")
    stems = {a["stem"] for a in slot_atoms(slot)}
    # the audit reads the AUTHORED face: the seat keys stamped above are not the turn's words
    return e, audit(au, shipped) + audit_seat(e, owed, stems) + talk_track(e)


def audit(entry: dict, atoms: dict, deck_src: str = "") -> list[str]:
    """Problems with one slide, by the policies its kind owes. `atoms` is stem -> shipped atom;
    a bare atom dict is still taken, for the entry it belongs to."""
    # Shape before policy: every downstream audit iterates `body` and `notes` as lists, and a
    # STRING iterates too -- one character per "line" -- so a turn that wrote `body` as one
    # newline-joined string passed every policy here and crashed render.py's 4-line cap instead.
    # Name it at the gate; the audits below may then assume the shape.
    for key in ("body", "notes"):
        val = entry.get(key)
        if val is not None and not isinstance(val, list):
            return [f"{key} must be a list of lines, got {type(val).__name__}"]
    kind = entry.get("kind", "atom")
    if kind == "hole":
        kind = "atom"
    if kind not in KIND_POLICY:
        return [f"no audit policy for kind {kind!r}"]
    if "interpretive" in KIND_POLICY[kind]:
        return audit_interpretive(entry, atoms)
    if "page" in KIND_POLICY[kind]:
        return audit_page(entry, atoms, deck_src)
    if "frontmatter" in atoms:
        return audit_atom(entry, atoms)
    if entry.get("stem") not in atoms:
        return [f"atom does not resolve: {entry.get('stem')}"]
    return audit_atom(entry, atoms[entry["stem"]])


def audit_atom(entry: dict, atom: dict) -> list[str]:
    """`quote` on the evidence block, `composed` on the body, fragment membership on the labels."""
    src = atom_text(atom)
    problems = []
    if norm(entry["evidence"]) != norm(atom["evidence"]):
        problems.append(f"evidence is not the atom's own line: {entry['evidence']}")
    params = entry["visual"].get("params", {})
    labels = list(strings_in(params))
    face = list(entry["body"]) + labels
    # A figure the atom marks as never measured is drawn as the unknown mark or not at all:
    # any other value there is a plausible stand-in the room would read as a measurement.
    form = entry["visual"].get("form")
    field = FIGURE_FIELD.get(form)
    if field and UNKNOWN_MARK.search(src) and params.get(field) != UNKNOWN:
        problems.append(
            f"atom marks the figure unknown; param {field!r} must be the unknown mark "
            f"{UNKNOWN!r}, got: {params.get(field)}"
        )
    # A drawable form whose params its drawer cannot consume is a render-time crash the build
    # must never hand a reader. `params_problems` is the same refusal render.py's hole audit
    # runs; running it here reds the spec build on the entry (an `axis`-only `timeline`, say)
    # instead of letting the crash surface later at render time. An undrawable form is a
    # counted hole by design (see forms.py), so this fires only for a form with a drawer.
    if form in DRAWABLE:
        problems += params_problems(form, params)
    # the delivery refusal: template or scaffold text is named, not reported as a wording slip
    problems += _words(
        face + [entry["title"], entry["evidence"]] + list(entry["notes"])
    )
    for i, t in enumerate(face):
        if t == UNKNOWN:
            continue  # the unknown mark, in any field, stands for no atom fragment by design
        problems += _unsourced(t, src, "atom")
        if re.search(r"[\"“”]", t):
            problems.append(f"quotation mark outside evidence: {t}")
        if i < len(entry["body"]):
            continue  # a body line is composed: its sentence is the turn's, its facts the atom's
        for frag in re.split(r" — | · |, |; ", t):
            f = norm(frag).rstrip(".")
            if f and f not in src:
                problems.append(f"fragment not in atom: '{frag}'  (from: {t})")
    return problems


def is_composed(slide: dict, atom_texts: list[str]) -> bool:
    """The ruled measure: composed = the kind's registry flag AND, on an atom-derived slide,
    one sentence no single atom contains verbatim. todo, dividers and pages never are."""
    row = KINDS.get(slide["kind"])
    if row is None or not row.composed or slide["kind"] == "todo":
        return False
    if not row.evidence:  # a bridge/callback face is the turn's own, audited so
        return True
    texts = slide.get("body") or [t for _, t in slide.get("beats") or []]
    return any(all(norm(t) not in a for a in atom_texts) for t in texts if t)


def composed_ratio(slides: list) -> tuple[int, int, int]:
    """(composed, population, reserve) units. One unit per stem -- a reveal run or over-cap
    split counts once; only kinds KINDS marks composable join the population, so dividers,
    pages and todos sit outside it. Reserve units sit outside it too, counted apart."""
    units: dict = {}
    for i, s in enumerate(slides):
        row = KINDS.get(s["kind"])
        u = units.setdefault(s.get("stem") or f"#{i}", [False, False, False])
        u[0] = u[0] or bool(s.get("composed"))
        u[1] = u[1] or s.get("slot") == RESERVE_SLOT
        u[2] = u[2] or bool(row and row.composed)
    main = [c for c, r, e in units.values() if e and not r]
    return sum(main), len(main), sum(1 for _, r, _ in units.values() if r)


def ratio_below(slides: list) -> bool:
    """The gate main() folds into its exit code; an empty population has nothing to gate."""
    done, n, _ = composed_ratio(slides)
    return bool(n) and 100 * done / n < content_root.policy("RATIO_TARGET")


def ratio_lines(slides: list) -> list[str]:
    """The split report() prints, plus a FAIL line when ratio_below() refuses the spec."""
    done, n, n_res = composed_ratio(slides)
    pct = 100 * done / n if n else 100.0
    out = [
        f"composed ...... {done}/{n} unit(s) ({pct:.1f}%), reserve {n_res} uncounted"
    ]
    if ratio_below(slides):
        gate = content_root.policy("RATIO_TARGET")
        out.append(f"FAIL composed ratio {pct:.1f}% is below the {gate}% gate")
    return out


def bridge_lines(slides: list, parsed: list) -> list[str]:
    """A bridge whose anchors all sit in ONE slot never crosses: a WARN, never a gate."""
    home = {a["stem"]: s["id"] for s in parsed for a in slot_atoms(s)}
    return [
        f"WARN {s['stem']}: anchors all in '{slots.pop()}'"
        for s in slides
        if s["kind"] == "bridge"
        and len(slots := {home.get(a) for a in s.get("anchors") or []}) == 1
    ]


def talk_track(slide: dict) -> list[str]:
    """A drawn atom slide owes spoken notes; a machine-shaped note line (a receipt tag,
    a provenance line, MACHINE_NOTE) is a problem on ANY kind -- the pane holds
    spoken lines only. build() calls this per audited entry (atom or hole); the dividers,
    todo slides and pages it assembles itself never pass through here, so its
    post-assembly sweep runs the same machine_notes check on those kinds."""
    problems = machine_notes(slide, machine_note())
    if slide["kind"] == "atom" and not any(n.strip() for n in slide["notes"]):
        problems.append(f"no talk track: {slide['stem']}")
    return problems


# ---- the manifest: what the deck plans, before anyone authors anything ----
def head(container: dict, atoms: list) -> dict:
    """A divider: the section title, kicked by the slot's `topic` -- no minutes, the user selects what fits the time."""
    d = {"kind": "divider", "title": container["title"], "notes": []}
    return {**d, "topic": container["topic"]} if container.get("topic") else d


def pages(parsed: list, holes: list) -> tuple[list, list]:
    """Cover + TOC to open a full deck, Summary to close it. A field deck.json lacks is a hole."""
    deck = json.loads(DECK.read_text())
    # A slot's `claim` is its through-line sentence; the Summary row is one line wide, so a long
    # claim may carry an optional shorter `summary` for that row alone. Absent one, the claim rides.
    talk, claims, rows_text, topics = (
        deck.get("talk", {}),
        {s["id"]: s.get("claim") for s in deck["slots"]},
        {s["id"]: s.get("summary") or s.get("claim") for s in deck["slots"]},
        {s["id"]: s.get("topic") for s in deck["slots"]},
    )
    cover = {
        "kind": "cover",
        "notes": [],
        **{k: talk.get(k) for k in ("title", "date", "room")},
    }
    for k in ("title", "date", "room"):
        if not talk.get(k):
            holes.append(("cover", f"deck.json talk has no {k}"))
    toc = {
        "kind": "toc",
        "notes": [],
        "rows": [
            [t, None, [s["title"]]] if (t := topics.get(s["id"])) else [s["title"]]
            for s in parsed
            if s["id"] != RESERVE_SLOT
        ],
    }
    rows = [
        [summary_title({"title": s["title"], "topic": topics.get(s["id"])}), rows_text.get(s["id"])]
        for s in parsed
    ]
    holes.extend(
        ("summary", f"deck.json slot {s['id']!r} has no claim")
        for s in parsed
        if not claims.get(s["id"])
    )
    return [cover, toc], [{"kind": "summary", "notes": [], "rows": rows}]


def summary_title(slot: dict) -> str:
    """A slot's Summary row title: `<topic> · <title>`, the bare title for a slot with no topic."""
    return " · ".join(filter(None, (slot.get("topic"), slot["title"])))


def summary_slot(title: str, slots: list) -> dict | None:
    """The deck.json slot a Summary row title names by its title half (after the last ` · `)."""
    half = title.rsplit(" · ", 1)[-1]
    return next((s for s in slots if s["title"] == half), None)


def retitle(rows: list, slots: list) -> list:
    """Outline Summary rows, each slot-naming title rebuilt from deck.json (summary_title), so a
    topic edit there reaches the row; a row naming no slot (a closing line) rides as written."""
    return [
        [summary_title(s), claim] if (s := summary_slot(title, slots)) else [title, claim]
        for title, claim in rows
    ]


def walk(parsed: list, scope: set[str]):
    """Yield (slot, section|None, atom) for the requested slots, in running order."""
    for slot in parsed:
        if slot["id"] not in scope:
            continue
        yield slot, None, None
        for a in slot["atoms"]:
            yield slot, None, a
        for sec in slot["sections"]:
            yield slot, sec, None
            for a in sec["atoms"]:
                yield slot, sec, a


def split_body(e: dict, cap: int) -> list[dict]:
    """An over-cap body becomes more slides, never a smaller font; parts after the first reveal once."""
    body = e["body"]
    if len(body) <= cap:
        return [e]
    return [
        {**e, "body": body[i : i + cap], "reveals": e["reveals"] if i == 0 else 1}
        for i in range(0, len(body), cap)
    ]


def build_reveals(entry: dict, steps: list) -> list[dict]:
    """An authored tape atom is a run of BUILD slides: slide i carries the beats of reveals 1..i,
    same title, evidence and notes on each; nothing is ever removed, each slide adds one reveal."""
    common = {
        k: v for k, v in entry.items() if k not in ("body", "visual", "reveals", "kind")
    }
    out, beats = [], []
    for i, step in enumerate(steps, 1):
        beats = beats + [[kind, text] for kind, text in step]
        out.append(
            {**common, "kind": "build", "reveals": 1, "reveal": i, "beats": list(beats)}
        )
    return out


def rung_label(row: dict) -> str:
    """The anchor's label copy for a slot_rungs row: its `chip` if set, else `planning · plan + critique`."""
    return row.get("chip") or f"{row['rung']} · {row['step']}"


def rung_keys(parsed: list) -> dict[str, dict]:
    """Per slot id: the rungs reached by that slot, in deck order -- 0 before the climb, 6 after.
    A slot may repeat the rung before it; a lower rung is a climb-down and refused."""
    ladder, total = slot_rungs(), len(load_ladder())
    out, reached = {}, 0
    for s in parsed:
        keys: dict = {"rung_total": total}
        if row := ladder.get(s["id"]):
            if row["order"] < reached:
                raise SystemExit(
                    f"deck order climbs down at {s['id']}: rung {row['order']} after {reached}"
                )
            reached = row["order"]
            keys["rung_label"] = rung_label(row)
        out[s["id"]] = {"rung": reached, **keys}
    return out


def build(
    parsed: list,
    scope: set[str],
    tier: str = THEME["default_tier"]["tier"],
    full: bool = False,
    cut: frozenset = frozenset(),
    tapes: dict | None = None,
) -> tuple[dict, list, dict, list, list]:
    """`tapes`: stem -> its reveal steps, supplied by the caller; a taped atom becomes build slides."""
    cap = THEME["tiers"][tier]["BULLETS_MAX"]["n"]
    tapes = tapes or {}
    reveals = {stem: len(steps) for stem, steps in tapes.items()}
    entries, origin = load_authored()
    # An authored atom entry the manifest no longer plans is stale data: red, never skip.
    planned = {a["stem"] for _, _, a in walk(parsed, {s["id"] for s in parsed}) if a}
    for stem, e in entries.items():
        if e["kind"] == "atom" and stem not in planned and stem not in cut:
            raise SystemExit(
                f"atom {stem} in {origin[stem]}: the bundle ships no atom with this stem"
            )
    if short := skeleton_short(parsed, entries, origin):
        raise SystemExit(
            f"{SKELETON} returns short of pass 1: {len(short)} owed, first {short[0]}"
        )
    slides, table, problems, missing, holes = [], [], {}, [], []
    for tid, e in entries.items():
        if e["kind"] != THREAD or tid.removeprefix(f"{THREAD}--") in cut:
            continue
        if probs := audit_thread(tid, e, planned):
            problems[tid] = probs
    prev_form = None  # the drawn form of the preceding atom; a section head resets it
    shipped = {a["stem"]: a for _, _, a in walk(parsed, scope) if a is not None}
    owed = connectives_owed(parsed, scope)
    by_id = {s["id"]: s for s in parsed}

    def seat(slot_id: str, side: str) -> None:
        """Fixed seats: `head` follows the slot's divider, `tail` closes the slot."""
        for row in owed.get(slot_id, {}).get(side, []):
            slide, probs = connective(row, by_id[slot_id], entries, shipped)
            if slide["kind"] == "todo":
                missing.append(row["id"])
            if probs:
                problems[row["id"]] = probs
            slides.append(slide)

    rungs = rung_keys(parsed)

    def stamp(slot_id: str) -> None:
        """Slot-keyed: every slide not yet stamped belongs to the slot just walked."""
        for s in slides:
            if "rung" not in s:
                s.update(rungs[slot_id])

    last_slot = None
    for slot, sec, atom in walk(parsed, scope):
        if atom is None and sec is None:
            if last_slot:
                seat(last_slot, "tail")
                stamp(last_slot)
            last_slot = slot["id"]
        if atom is None:
            container = sec or slot
            atoms = (
                container["atoms"]
                if sec
                else slot["atoms"] + [a for x in slot["sections"] for a in x["atoms"]]
            )
            # the slot key lets ratio_lines put a reserve divider outside the population
            slides.append({**head(container, atoms), "slot": slot["id"]})
            if sec is None:
                seat(slot["id"], "head")
            prev_form = None
            continue

        fm, stem = atom["frontmatter"], atom["stem"]
        common = {
            "stem": stem,
            "slot": slot["id"],
            "section": sec["id"] if sec else None,
            "level": fm["level"],
            "title": fm["title"],
            "evidence": atom["evidence"],
            "evidence_render": "markdown",
            "notes": list(fm.get("notes") or []),
            "reveals": reveals.get(stem, 1),
        }
        au = entries.get(stem)
        if au is None or au["kind"] != "atom":
            missing.append(stem)
            slides.append({**common, "kind": "todo"})
            prev_form = None  # a todo slide sits between, so nothing repeats across it
            continue
        e = {
            **common,
            "kind": "atom",
            "body": au["body"],
            "visual": {k: v for k, v in au["visual"].items() if k != "shows"},
        }
        # Number provenance, on-slide: a store-mapped entry carries the
        # store's file name, read off CHART_ATOMS, and render.py draws it as the one footer
        # line `source: <store>`; the receipt records the footer and reconcile reds its
        # absence. Prose-numbered slides carry no key and draw nothing.
        if store := store_for(stem):
            e["source"] = store
        # Authoring cost, on-slide: an atom carrying a `session_cost` key gets the
        # context column its referenced `context[]` row resolves to, stamped as the text the
        # renderer draws -- so the figures are the store's at every build and the receipt's
        # stamped-vs-drawn reconcile has one string to compare. A keyless atom draws no column;
        # this is independent of `source`, which only chart atoms carry.
        if ctx := session_ctx_for(fm, stem):
            e["session_ctx"] = ctx
        probs = audit({**e, "visual": au["visual"]}, shipped)
        # pass 2's optional handoff: rendered in the notes only, under the bridge licence
        if hand := au.get("handoff"):
            e["notes"] = [*e["notes"], hand]
            e["handoff"] = True
            probs += _licence("handoff", [hand])
        if probs:
            problems[stem] = probs
        # The audit checks the WORDS; `route()` checks that a drawer can consume them and
        # that no FORBID row voids it. A void walks to another form (the trail records each
        # hop) and only when no row fits does the entry become a HOLE, not a failure: the
        # words were audited, the description stands, only the drawing is owed. It is
        # counted and refused alongside the unauthored atoms so the shortfall is never silent.
        form = au["visual"]["form"]
        drawn, trail = route(
            form,
            au["visual"].get("params") or {},
            {
                "prev_form": prev_form,
                "atom_text": atom_text(atom),
                "topology": au.get("topology"),
            },
        )
        if trail:
            e["routed"] = trail
        if au.get("topology") is None:
            e["topology_unchecked"] = True
        if drawn is None:
            holes.append((stem, f"form {form!r}: {' | '.join(trail)}"))
            e["kind"] = "hole"
            e["hole_lines"] = [f"form not drawn yet: {form}", f"{stem} — {trail[-1]}"]
        else:
            e["visual"]["form"] = drawn
        prev_form = drawn
        if talk := talk_track(e):
            problems.setdefault(stem, []).extend(talk)
        if e["kind"] == "atom" and e["reveals"] > 1:
            slides.extend(build_reveals(e, tapes[stem]))
        elif e["kind"] == "atom":
            slides.extend(split_body(e, cap))
        else:
            slides.append(e)
        table.append((fm["title"], e["visual"]["form"], au["visual"].get("shows", "")))
    if last_slot:
        seat(last_slot, "tail")
        stamp(last_slot)

    if full:
        opening, closing = pages(parsed, holes)
        total = {"rung_total": rungs[parsed[0]["id"]]["rung_total"]}
        opening = [{**s, "rung": 0, **total} for s in opening]
        closing = [{**s, **total, "rung": total["rung_total"]} for s in closing]
        slides = opening + slides + closing
    # the pages, dividers and todo slides are built here, not authored, so audit() and
    # talk_track() never saw them: the delivery refusal sweeps every slide that is not an
    # audited atom entry -- default-copy leaks AND machine-shaped note lines (the per-atom
    # talk_track call covers the atom and hole slides; this sweep covers the rest, so
    # every slide kind passes exactly one machine-note check)
    # a TOC row's title reaches the page through the bundle, which read deck.json
    deck_src = norm(
        " ".join(
            [
                *texts_in(json.loads(DECK.read_text())),
                *(str(c["title"]) for s in parsed for c in [s, *s["sections"]]),
            ]
        )
    )
    for s in slides:
        if s["kind"] not in KINDS:  # an unregistered kind is a problem, never a skip
            problems.setdefault(s["kind"], []).append(
                f"unregistered kind {s['kind']!r}: no row in kinds.KINDS"
            )
            continue
        if s["kind"] in KIND_POLICY and s["kind"] not in ("atom", *ANCHORS):
            if probs := audit(s, shipped, deck_src):
                problems.setdefault(s["kind"], []).extend(probs)
        if s["kind"] in ("divider", "todo"):  # a page's leaks are its policy's, above
            face = {
                k: v for k, v in s.items() if k != "kind"
            }  # "todo" is a kind, not copy
            for phrase, t in leaks(strings_in(face)):
                problems.setdefault(s["kind"], []).append(f"{LEAK} '{phrase}' in: {t}")
        if s["kind"] in ("divider", "todo", *PAGES):
            for prob in machine_notes(s, machine_note()):
                problems.setdefault(s["kind"], []).append(prob)
    # the composed stamp, per slide: the ratio's raw material, no audit input
    atom_texts = [atom_text(a) for a in shipped.values()]
    for s in slides:
        s["composed"] = is_composed(s, atom_texts)
    spec = {
        "theme": "light · red=defect · green=gate · slate=neutral",
        "tier": tier,
        "slides": slides,
    }
    return spec, table, problems, missing, holes


def same_form_runs(slides: list) -> list[tuple[int, str, int]]:
    """(first slide 1-based, form, length) for each run of 2+ adjacent drawn slides sharing a form."""
    runs, prev = [], None
    for i, s in enumerate(slides, 1):
        form = s["visual"]["form"] if s["kind"] == "atom" else None
        if form and form == prev:
            runs[-1][2] += 1
        elif form:
            runs.append([i, form, 1])
        prev = form
    return [(i, f, n) for i, f, n in runs if n > 1]


def slot_atoms(slot: dict) -> list:
    """Every atom under a slot -- its sectionless atoms and each section's -- in one flat list."""
    return slot["atoms"] + [a for sec in slot["sections"] for a in sec["atoms"]]


def beat_line(counts: Counter, keys: tuple) -> str:
    """One ` key n · key n ` line over a FIXED key order, so a zero prints rather than vanishing.
    A slot whose atoms carry no key at all (a non-pair slot has no beat) draws the em dash."""
    if sum(counts.values()) == 0:
        return "—"
    return " · ".join(f"{k} {counts.get(k, 0)}" for k in keys)


def rank_report(parsed: list, scope: set[str]) -> None:
    """Per-slot beat and cut-rank counts, plus a deck total. The stage RANKS, it does not mine:
    a slot below the overshoot target is a report line, never a gate or a non-zero exit."""
    lead = lambda lbl: f"{lbl} {'.' * (14 - len(lbl))}"  # noqa: E731 (one-line leader)
    beat_total, cut_total, n_total = Counter(), Counter(), 0
    beat_order = tuple(content_root.policy("BEATS"))
    for slot in parsed:
        if slot["id"] not in scope:
            continue
        atoms = slot_atoms(slot)
        beats = Counter(
            a["frontmatter"].get("beat") for a in atoms if a["frontmatter"].get("beat")
        )
        cuts = Counter(
            a["frontmatter"].get("cut") for a in atoms if a["frontmatter"].get("cut")
        )
        beat_total += beats
        cut_total += cuts
        n_total += len(atoms)
        print(f"  {slot['id']:<10} beat  {beat_line(beats, beat_order)}")
        print(f"  {'':<10} cut   {beat_line(cuts, CUT_RANKS)}  ({len(atoms)} atom(s))")
    print(f"{lead('beats')} {beat_line(beat_total, beat_order)}")
    print(f"{lead('cut ranks')} {beat_line(cut_total, CUT_RANKS)}  ({n_total} atom(s))")


def report(
    spec: dict,
    missing: list,
    problems: dict,
    parsed: list,
    scope: set[str],
    holes: list,
) -> None:
    """The ledger. Coverage is a number this repo computes, never a claim made in a chat."""
    slides = spec["slides"]
    dividers = sum(1 for s in slides if s["kind"] == "divider")
    n_pages = sum(1 for s in slides if s["kind"] in PAGES)
    # a todo slide IS a planned slide (render.py draws it, counted as a hole); the leak
    # sweep in build() excludes it from the audited-atom set, the manifest must not
    atoms = [s for s in slides if s["kind"] not in ("divider", *PAGES)]
    planned = n_pages + dividers + sum(s["reveals"] for s in atoms)
    # an authored tape is already expanded into build slides (reveals 1 each): count its
    # reveals 2..n as the extras, not as atoms
    held = sum(s["reveals"] - 1 for s in atoms)
    extra = held + sum(1 for s in atoms if s.get("reveal", 1) > 1)
    n_atoms = len({s["stem"] for s in atoms})
    n_conn = sum(1 for s in atoms if s["stem"].startswith(("bridge--", "callback--")))
    splits = (
        planned - n_pages - dividers - n_atoms - extra
    )  # over-cap continuation slides

    blank = {d["id"]: d.get("blank") for d in json.loads(DECK.read_text())["slots"]}
    print(f"scope ......... {','.join(sorted(scope))}")
    for slot in parsed:
        if slot["id"] not in scope:
            continue
        # build slides and over-cap splits share one stem: count atoms, not slides
        mine = list({s["stem"]: s for s in atoms if s["slot"] == slot["id"]}.values())
        gaps = [s["stem"] for s in mine if s["kind"] == "todo"]
        mine_holes = [s["stem"] for s in mine if s["kind"] == "hole"]
        done = len(mine) - len(gaps)
        flags = [] if not gaps else [f"MISSING {len(gaps)}"]
        if mine_holes:
            flags.append(f"UNDRAWN {len(mine_holes)}")
        if not mine:
            flags.append(
                f"blank: {blank[slot['id']]}" if blank.get(slot["id"]) else "EMPTY"
            )
        flag = ", ".join(flags) or "ok"
        print(f"  {slot['id']:<10} {done}/{len(mine)} atoms authored   {flag}")
        for g in gaps:
            print(f"      - {g}")
        for h in mine_holes:
            why = next(w for stem, w in holes if stem == h)
            print(f"      ~ {h}  ({why})")
    for page, why in holes:
        if page in PAGES:
            print(f"  {page:<10} OWED  {why}")
    print(
        f"planned slides  {planned}  (pages {n_pages}, dividers {dividers}, atoms {n_atoms - n_conn}, connective {n_conn}, tape reveals +{extra}, splits +{splits})"
    )
    print(
        f"spec entries .. {len(slides)}  (+{held} reveal slides held in unauthored tape atoms)"
    )
    runs = same_form_runs(slides)
    print(f"variety ....... {len(runs)} same-form run(s)")
    routed = {s["stem"]: s["routed"] for s in atoms if s.get("routed")}
    print(f"rerouted ...... {len(routed)} entr(y/ies) left their authored form")
    for stem, trail in routed.items():
        print(f"      {stem}  {' | '.join(trail)}")
    # an entry with no declared topology is not refused, only named: silence is a gap
    unchecked = sorted({s["stem"] for s in atoms if s.get("topology_unchecked")})
    print(f"topology ...... {len(unchecked)} unchecked entr(y/ies) (no 'topology' key)")
    for stem in unchecked:
        print(f"      {stem}")
    rank_report(parsed, scope)
    # pass 2's handoff coverage (spec §Rulings): a WARN count, never a gate
    no_hand = {
        s["stem"]
        for s in atoms
        if s.get("slot") != RESERVE_SLOT
        and not s["stem"].startswith(("bridge--", "callback--"))
        and not s.get("handoff")
    }
    if no_hand:
        print(f"WARN handoff: {len(no_hand)} non-reserve atom(s) hand nothing on")
    for line in ratio_lines(slides) + bridge_lines(slides, parsed):
        print(line)
    for i, form, n in runs:
        print(f"      spec entries {i}-{i + n - 1}  {form} x{n}")
    leaked = [
        (stem, p) for stem, ps in problems.items() for p in ps if p.startswith(LEAK)
    ]
    for stem, ps in problems.items():
        for p in ps:
            print("LEAK" if p.startswith(LEAK) else "AUDIT", stem, "::", p)
    if problems:
        print(f"audit problems  {sum(map(len, problems.values()))}")
    if leaked:
        print(
            f"default copy .. {len(leaked)} leak(s) -- template or scaffold text on a slide"
        )


def main(argv: list[str], tapes: dict | None = None) -> int:
    partial = "--partial" in argv
    tier = next(
        (a.split("=", 1)[1] for a in argv if a.startswith("--tier=")),
        THEME["default_tier"]["tier"],
    )
    if tier not in THEME["tiers"]:
        raise SystemExit(
            f"unknown tier {tier!r}; theme.json has {sorted(THEME['tiers'])}"
        )
    argv = [a for a in argv if a != "--partial" and not a.startswith("--tier=")]
    parsed = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    asked = argv[2] if len(argv) > 2 else "all"
    scope = {s["id"] for s in parsed} if asked == "all" else set(asked.split(","))
    unknown = scope - {s["id"] for s in parsed}
    if unknown:
        raise SystemExit(f"unknown slot(s): {','.join(sorted(unknown))}")

    deck_set = load_set()
    bad = set_refusals(deck_set, parsed) if deck_set is not None else []
    if bad:
        raise SystemExit("\n".join(bad))
    parsed = apply_set(parsed, deck_set)
    cut = set(deck_set["cut"]) if deck_set else set()
    spec, _, problems, missing, holes = build(
        parsed, scope, tier, full=asked == "all", cut=cut, tapes=tapes
    )
    Path(argv[1]).write_text(
        json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    report(spec, missing, problems, parsed, scope, holes)
    below = ratio_below(spec["slides"])

    if problems:
        leaked = [
            f"{stem}: {p[len(LEAK) + 1 :]}"
            for stem, ps in problems.items()
            for p in ps
            if p.startswith(LEAK)
        ]
        if leaked:
            print(
                f"\nrefusing: {len(leaked)} default-copy leak(s) -- {'; '.join(leaked)}"
            )
        return 1
    if below:
        gate = content_root.policy("RATIO_TARGET")
        print(f"\nrefusing: composed ratio is below the {gate}% gate")
        return 1
    if (missing or holes) and not partial:
        parts = []
        if missing:
            parts.append(f"{len(missing)} atom(s) in scope have no visual entry")
        if holes:
            parts.append(
                f"{len(holes)} undrawn or owed entr(y/ies) "
                f"({'; '.join(w for _, w in holes)})"
            )
        print(
            f"\nrefusing: {'; '.join(parts)}. "
            f"Author them, add the drawer, or pass --partial to build the deck with "
            f"todo slides in their place."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
