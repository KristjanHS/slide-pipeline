#!/usr/bin/env python3
"""Drop non-valuable text from the context half of `deck2.md`, each drop reasoned.

`apply` runs over `pack2.render`'s lines and their `section_ids` spans, inside a section only:
it never drops a heading, never empties a section and never touches a kind outside
`TRIM_KINDS`. The rules run first, then the tracked `trim.json` manifest, whose anchors must
occur exactly once, start and end on a line or sentence edge and touch no heading or fence
line. `report` is the `trim` record `deck2.context.json` carries. Stdlib only.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deck"))
import content_root  # noqa: E402  (sibling directory, not installed)

MANIFEST = content_root.ROOT / "content/deck/trim.json"
MANIFEST_KEYS = {"section", "anchor", "reason"}
TRIM_KINDS = (
    "context:thesis",
    "context:storyline",
    "context:ladder",
    "topic",
    "sidecar",
    "chapter",
)
# closed: a drop names exactly one of these
REASONS = {
    "meta": "how the page was assembled, named, grouped or sourced — never what happened",
    "dupe": "a paragraph verbatim-equal to one earlier in the context half (the later copy goes)",
    "restates": "the same section's heading or another of its lines said again in other words",
    "aside": "a tangent that bears on no claim the section makes",
}
SOURCES = ("rule", "manifest")
# sentence openers that say how a page was named, grouped or sourced; the sentence goes whole
META_OPENERS = (
    "Named from the source corpus's own filename prefix",
    "A run of source threads on `[^`]+`, named after their own filename prefix",
    "The corpus stopping rule was relaxed for this arc",
    "Sub-agents existed in only one of the tools this corpus covers, (?:and this thread|so the cell)",
    "The sidecars? (?:below )?(?:describes|walks)",
    "The atoms? (?:below )?(?:is|are) mined",
)
# an opener's spaces match any whitespace run: the md hard-wraps mid-sentence
META_RE = re.compile("|".join(o.replace(" ", r"\s+") for o in META_OPENERS))
END = r"[.!?][)\"'”’*_]*"  # a sentence's last mark, closing marks included
SENTENCE_RE = re.compile(END + r"\s+(?=[^a-z\s])")
DUPE_MIN_CHARS = 60  # a squashed paragraph shorter than this is never a dupe
NOT_PROSE = ("#", "|", ">", "- ", "* ", "```")
NOT_PROSE_RE = re.compile("\n(?=" + "|".join(map(re.escape, NOT_PROSE)) + ")")
AFTER_END_RE = re.compile(END + r"\s+\Z")
ENDS_RE = re.compile(END + r"\Z")


class TrimError(ValueError):
    """A `trim.json` the build refuses; the message is printed after `error: `."""


def kind(sid: str) -> str | None:
    """The `TRIM_KINDS` entry a section id belongs to, or None (atoms, brief, …)."""
    if sid in TRIM_KINDS:
        return sid
    prefix = sid.partition(":")[0]
    return prefix if prefix in TRIM_KINDS else None


def span_bytes(lines: list[str], spans: list[dict]) -> dict[str, int]:
    """UTF-8 bytes per `TRIM_KINDS` entry, heading and newline included, 0 for an absent kind."""
    out: dict[str, int] = {k: 0 for k in TRIM_KINDS}
    for s in spans:
        if k := kind(s["id"]):
            lo, hi = s["lines"]
            out[k] += sum(len(line.encode()) + 1 for line in lines[lo - 1 : hi])
    return out


def paragraphs(body: list[str]) -> list[tuple[int, int]]:
    """[start, end) runs of non-blank body lines; headings and fenced blocks separate them."""
    out, start, fenced = [], None, False
    for i, line in enumerate(body + [""]):
        fence = line.startswith("```")
        stop = fenced or fence or not line.strip() or line.startswith("#")
        if stop and start is not None:
            out.append((start, i))
            start = None
        elif not stop and start is None:
            start = i
        fenced ^= fence
    return out


def strip_meta(text: str) -> tuple[str, list[int]]:
    """`text` with every `META_RE`-opened sentence cut to the next sentence start or the newline
    before a `NOT_PROSE` line, which stays; no blank line is left. Returns the bytes of each cut."""
    ends = {m.end() for m in SENTENCE_RE.finditer(text)}
    ends |= {m.start() for m in NOT_PROSE_RE.finditer(text)}
    starts = [0, *sorted(ends - {0, len(text)}), len(text)]
    keep, cuts = [], []
    for a, b in zip(starts, starts[1:]):
        if META_RE.match(text, a):
            cuts.append(len(text[a:b].encode()))
        else:
            keep.append(text[a:b])
    return re.sub(r"\n\s*\n", "\n", "".join(keep)).strip("\n"), cuts


def trim_section(
    sid: str, body: list[str], seen: set[str]
) -> tuple[list[str], list[dict]]:
    """One section's body under the `meta` then `dupe` rules; `seen` carries every squashed
    paragraph earlier in the context half. A drop that would empty the section is skipped."""
    paras = paragraphs(body)
    in_para = {i for a, b in paras for i in range(a, b)}
    alive = len(paras) + any(
        x.strip() and not x.startswith("#")
        for i, x in enumerate(body)
        if i not in in_para
    )
    new: dict[int, list[str]] = {}
    drops: list[dict] = []

    def drop(reason: str, n: int) -> None:
        drops.append({"id": sid, "reason": reason, "source": "rule", "bytes": n})

    for a, b in paras:
        text = "\n".join(body[a:b])
        out, cuts = text, []
        if not body[a].startswith(NOT_PROSE):
            out, cuts = strip_meta(text)
        squashed = " ".join(out.split())
        gone = not squashed or (len(squashed) >= DUPE_MIN_CHARS and squashed in seen)
        if gone and alive == 1:
            continue  # never empty a section
        for n in cuts:
            drop("meta", n)
        if gone:
            alive -= 1
            if squashed:
                drop("dupe", len(out.encode()) + 1)
            new[a] = []
        else:
            seen.add(squashed)
            if cuts:
                new[a] = [x.rstrip() for x in out.rstrip().split("\n")]
    rebuilt: list[str] = []
    ends = dict(paras)
    i = 0
    while i < len(body):
        if i not in new:
            rebuilt.append(body[i])
            i += 1
            continue
        rebuilt += new[i]
        emptied, i = not new[i], ends[i]
        if emptied and i < len(body) and not body[i].strip():
            i += 1  # an emptied paragraph takes its trailing blank line
    return rebuilt, drops


def load_manifest(path: Path | None = None) -> list[dict]:
    """The `trim.json` drops (default `MANIFEST`), [] when absent; refuses an unknown key, a reason
    outside `REASONS`, a non-context section, a duplicate `(section, anchor)`, unsorted drops."""
    path = MANIFEST if path is None else path
    if not path.is_file():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    if set(doc) != {"version", "drops"} or doc["version"] != 1:
        raise TrimError(f"trim.json: want keys version 1 and drops, got {sorted(doc)}")
    drops = doc["drops"]
    for d in drops:
        if set(d) != MANIFEST_KEYS:
            raise TrimError(
                f"trim.json: entry keys {sorted(d)}, want {sorted(MANIFEST_KEYS)}"
            )
        if d["reason"] not in REASONS:
            raise TrimError(
                f"trim.json: reason {d['reason']!r} not in {sorted(REASONS)}"
            )
        if not kind(d["section"]):
            raise TrimError(f"trim.json: {d['section']} is not a context section")
    keys = [(d["section"], d["anchor"]) for d in drops]
    if len(set(keys)) != len(keys):
        raise TrimError("trim.json: duplicate (section, anchor)")
    if keys != sorted(keys):
        raise TrimError("trim.json: drops not sorted by (section, anchor)")
    return drops


def cut(sid: str, body: list[str], anchor: str) -> list[str]:
    """`body` less the one `anchor` (whole lines with a seam blank, a sentence with its trailing
    spaces); refuses a stale, ambiguous, off-edge, heading/fence-touching or emptying one."""
    text = "\n".join(body)
    shown = anchor[:60].replace("\n", "⏎")
    n = text.count(anchor)
    if n != 1:
        why = "stale" if n == 0 else "ambiguous"
        raise TrimError(f'trim.json: {why} anchor in {sid}: "{shown}"')
    a = text.index(anchor)
    b = a + len(anchor)
    fenced, walled = False, []
    for line in body:
        fence = line.startswith("```")
        walled.append(fenced or fence or line.startswith("#"))
        fenced ^= fence
    if any(walled[text.count("\n", 0, a) : text.count("\n", 0, b) + 1]):
        raise TrimError(
            f'trim.json: anchor touches a heading or fence in {sid}: "{shown}"'
        )
    line_a = a == 0 or text[a - 1] == "\n"
    line_b = b == len(text) or text[b] == "\n"
    starts = line_a or AFTER_END_RE.search(text, 0, a)
    ends = line_b or (ENDS_RE.search(anchor) and text[b].isspace())
    if not (starts and ends):
        raise TrimError(
            f'trim.json: anchor off a line or sentence edge in {sid}: "{shown}"'
        )
    if line_a and line_b:
        i, j = text.count("\n", 0, a), text.count("\n", 0, b) + 1
        out = body[:i] + body[j:]
        if i < len(out) and not out[i].strip() and (i == 0 or not out[i - 1].strip()):
            del out[i]
    else:
        head, tail = text[:a], text[b:].lstrip(" ")
        if not tail or tail.startswith("\n"):
            head = head.rstrip(" ")
        out = (head + tail).split("\n")
    if not any(x.strip() and not x.startswith("#") for x in out):
        raise TrimError(f'trim.json: anchor empties its section in {sid}: "{shown}"')
    return out


def apply(
    lines: list[str], spans: list[dict], manifest: Sequence[dict] = ()
) -> tuple[list[str], list[dict]]:
    """(trimmed lines, drops) — each drop `{id, reason, source, bytes}`; the rules, then the
    `manifest` entries, run over `TRIM_KINDS` spans in md order, headings and every other line
    kept verbatim. A manifest section absent from `spans` is skipped."""
    out: list[str] = []
    drops: list[dict] = []
    seen: set[str] = set()
    cursor = 0
    for s in spans:
        lo, hi = s["lines"]
        if not kind(s["id"]):
            continue
        body, d = trim_section(s["id"], lines[lo:hi], seen)
        for m in (m for m in manifest if m["section"] == s["id"]):
            body = cut(s["id"], body, m["anchor"])
            n = len(m["anchor"].encode())
            d.append(
                {"id": s["id"], "reason": m["reason"], "source": "manifest", "bytes": n}
            )
        out += lines[cursor:lo] + body
        drops += d
        cursor = hi
    return out + lines[cursor:], drops


def report(
    before: tuple[list[str], list[dict]],
    after: tuple[list[str], list[dict]],
    drops: list[dict],
) -> dict:
    """The `trim` record: `{bytes: {kind: [before, after]}, drops}` from two (lines, spans)."""
    b, a = span_bytes(*before), span_bytes(*after)
    return {"bytes": {k: [b[k], a[k]] for k in TRIM_KINDS}, "drops": drops}


def summary(trim: dict) -> list[str]:
    """One `trim {kind}: {before} → {after} B · {n} drops (…)` line per kind."""
    out = []
    for k, (b, a) in trim["bytes"].items():
        mine = [d for d in trim["drops"] if kind(d["id"]) == k]
        per = {r: sum(d["reason"] == r for d in mine) for r in REASONS}
        why = " ".join(f"{r} {n}" for r, n in per.items() if n)
        out.append(
            f"trim {k}: {b} → {a} B · {len(mine)} drops" + (f" ({why})" if why else "")
        )
    return out
