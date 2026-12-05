"""The narrative brief's refusals, `diff` and `latest`.

A brief (`content/deck/narrative/brief-vN.json`) is the interview's output — the
brief schema plus the ruled fold (`audience.resistance`,
`audience_outcome`, `core_message`, per key line `audience_move`, `answers_log[].assumed`).
`problems()` is the refusal list; key lines carry no minutes: the user selects what fits the
time. Evidence, `failure_ref` and
`counter_evidence` cite hint-index ids. Stdlib only.

    narrative.py validate <brief> [--index content/deck/narrative/index.json]
    narrative.py diff <brief-vN.json> <brief-vM.json> [--outline content/deck/outline.json]
    narrative.py latest [dir]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import refs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deck"))
import content_root  # noqa: E402  (sibling directory, not installed)

NARRATIVE_DIR = content_root.ROOT / "content/deck/narrative"
OUTLINE_JSON = (
    content_root.ROOT / "content/deck/outline.json"
)  # own copy: outline imports narrative
INDEX_JSON = refs.INDEX_JSON
PRE_INDEX = "pre-index brief — frozen legacy, cite index ids"

BIG_IDEA_MAX = 15
MESSAGE_MIN_WORDS = 6
KEY_LINES = (3, 5)
HEATH_KEYS = ("simple", "unexpected", "concrete", "credible", "emotional", "story")

# the brief schema + the ruled fold; `parent` is required but may be null
TOP_KEYS = (
    "version",
    "created",
    "parent",
    "answers_log",
    "audience",
    "audience_outcome",
    "style",
    "enduring_understandings",
    "big_idea",
    "core_message",
    "scqa",
    "spine",
    "key_lines",
    "sparkline",
    "counter_evidence",
    "interactions",
    "ending",
    "call_to_action",
    "excluded",
    "success_checklist",
)
AUDIENCE_KEYS = ("who", "now", "after", "resistance")
SCQA_KEYS = ("situation", "complication", "question", "answer")
SPINE_KEYS = (
    "once",
    "every_day",
    "until_one_day",
    "because",
    "finally",
    "ever_since",
    "moral",
)
KEY_LINE_KEYS = ("message", "evidence", "failure_ref", "audience_move")
ANSWER_KEYS = ("q", "chosen", "assumed")
SPEAKER_KEYS = ("role", "field", "why_back", "stake", "why_here")
SPEAKER_CITED = ("why_back", "stake", "why_here")  # each {text, evidence[] (index ids)}
SPEAKER_SINCE = 3  # `speaker` required from this brief version up
STYLES = ("explanation", "narration", "persuasion", "revelation")
BRIEF_RE = re.compile(r"^brief-v(\d+)\.json$")
PARENT_RE = re.compile(r"^v(\d+)$")


def _words(text) -> int:
    return len(str(text).split()) if isinstance(text, str) else 0


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parent_number(parent) -> int | None:
    """`parent` as an int (`1`) or `vN` (`"v1"`) → N; anything else → None."""
    if _int(parent):
        return parent
    m = PARENT_RE.match(parent) if isinstance(parent, str) else None
    return int(m.group(1)) if m else None


def is_pre_index(brief: dict) -> bool:
    """True when any key line's evidence holds a dict — the card form `brief-v1` froze."""
    lines = brief.get("key_lines")
    return isinstance(lines, list) and any(
        isinstance(ev, dict)
        for line in lines
        if isinstance(line, dict) and isinstance(line.get("evidence"), list)
        for ev in line["evidence"]
    )


def _citer(index: list, **resolve_kw):
    """`cite(at, rid)` → the problem with one cited index id, or None; each ref resolves once."""
    rows = {r.get("id"): r for r in index if isinstance(r, dict)}
    memo: dict[str, str | None] = {}

    def cite(at: str, rid) -> str | None:
        if not isinstance(rid, str):
            return f"{at}: {rid!r} not an index id"
        if rid not in rows:
            return f"{at}: {rid!r} not in index"
        if rid not in memo:
            memo[rid] = refs.resolve(str(rows[rid].get("ref")), **resolve_kw)
        return None if memo[rid] is None else f"{at}: {rid} → {memo[rid]}"

    return cite


def problems(
    brief: dict, index: list, brief_dir: Path = NARRATIVE_DIR, **resolve_kw
) -> list[str]:
    """Refusals, one line each; a cited id must name an index row whose ref resolves
    (`resolve_kw` passes through to `refs.resolve`)."""
    out: list[str] = []
    if not isinstance(brief, dict):
        return ["brief: not an object"]
    missing = [k for k in TOP_KEYS if k not in brief]
    if missing:
        out.append(f"missing required key: {', '.join(missing)}")

    audience = brief.get("audience")
    if isinstance(audience, dict):
        for k in AUDIENCE_KEYS:
            if not audience.get(k):
                out.append(f"audience.{k}: missing or empty")
    elif "audience" in brief:
        out.append("audience: not an object")
    if "audience_outcome" in brief and not brief.get("audience_outcome"):
        out.append("audience_outcome: empty")
    if "style" in brief and brief["style"] not in STYLES:
        out.append(f"style: {brief['style']!r} not one of {', '.join(STYLES)}")
    if "version" in brief and not _int(brief["version"]):
        out.append(f"version: {brief['version']!r} not an int")

    for name, keys in (("scqa", SCQA_KEYS), ("spine", SPINE_KEYS)):
        block = brief.get(name)
        if isinstance(block, dict):
            gone = [k for k in keys if k not in block]
            if gone:
                out.append(f"{name}: missing {', '.join(gone)}")
            if name == "scqa":
                for k in keys:
                    if k in block and not _text(block[k]):
                        out.append(f"scqa.{k}: empty or not a string")
        elif name in brief:
            out.append(f"{name}: not an object")

    big_idea = brief.get("big_idea", "")
    if "big_idea" in brief and not _text(big_idea):
        out.append("big_idea: empty or not a string")
    if _words(big_idea) > BIG_IDEA_MAX:
        out.append(f"big_idea: {_words(big_idea)} words, over {BIG_IDEA_MAX}")
    core = brief.get("core_message")
    if "core_message" in brief:
        if not isinstance(core, str) or not core.strip():
            out.append("core_message: empty")
        elif core.strip() == str(big_idea).strip():
            out.append("core_message: equals big_idea")

    lines = brief.get("key_lines")
    legacy = is_pre_index(brief)
    if legacy:
        out.append(PRE_INDEX)
    cite = _citer(index, **resolve_kw)

    def cited(at: str, rid) -> None:
        if not legacy and (p := cite(at, rid)) is not None:
            out.append(p)

    if isinstance(lines, list):
        if not KEY_LINES[0] <= len(lines) <= KEY_LINES[1]:
            out.append(f"key_lines: {len(lines)} outside {KEY_LINES[0]}-{KEY_LINES[1]}")
        for i, line in enumerate(lines):
            if not isinstance(line, dict):
                out.append(f"key_line[{i}]: not an object")
                continue
            gone = [k for k in KEY_LINE_KEYS if k not in line]
            if gone:
                out.append(f"key_line[{i}]: missing {', '.join(gone)}")
            if _words(line.get("message")) < MESSAGE_MIN_WORDS:
                out.append(f"key_line[{i}]: message under {MESSAGE_MIN_WORDS} words")
            if not line.get("audience_move"):
                out.append(f"key_line[{i}]: no audience_move")
            evidence = line.get("evidence")
            if "evidence" in line and not isinstance(evidence, list):
                out.append(f"key_line[{i}]: evidence not a list")
            elif not evidence:
                out.append(f"key_line[{i}]: no evidence")
            else:
                for j, ev in enumerate(evidence):
                    cited(f"key_line[{i}].evidence[{j}]", ev)
            if line.get("failure_ref") is not None:
                cited(f"key_line[{i}].failure_ref", line["failure_ref"])
    elif "key_lines" in brief:
        out.append("key_lines: not a list")

    counter = brief.get("counter_evidence")
    if isinstance(counter, list):
        for i, cid in enumerate(counter):
            cited(f"counter_evidence[{i}]", cid)
    elif "counter_evidence" in brief:
        out.append("counter_evidence: not a list")

    speaker = brief.get("speaker")
    ver = brief.get("version")
    if speaker is None and isinstance(ver, int) and ver >= SPEAKER_SINCE:
        out.append(f"missing required key: speaker (version >= {SPEAKER_SINCE})")
    elif isinstance(speaker, dict):
        gone = [k for k in SPEAKER_KEYS if k not in speaker]
        if gone:
            out.append(f"speaker: missing {', '.join(gone)}")
        if "role" in speaker and not _text(speaker["role"]):
            out.append("speaker.role: empty or not a string")
        if speaker.get("field") is not None and not isinstance(speaker["field"], str):
            out.append("speaker.field: not a string or null")
        for k in SPEAKER_CITED:
            part = speaker.get(k)
            if k not in speaker:
                continue
            if not isinstance(part, dict) or not _text(part.get("text")):
                out.append(f"speaker.{k}: no text")
                continue
            ev = part.get("evidence")
            if not isinstance(ev, list) or not ev:
                out.append(f"speaker.{k}: no evidence")
                continue
            for j, rid in enumerate(ev):
                cited(f"speaker.{k}.evidence[{j}]", rid)
    elif speaker is not None:
        out.append("speaker: not an object")

    log = brief.get("answers_log")
    if isinstance(log, list):
        if not log:
            out.append("answers_log: empty")
        for i, row in enumerate(log):
            if not isinstance(row, dict):
                out.append(f"answers_log[{i}]: not an object")
                continue
            gone = [k for k in ANSWER_KEYS if k not in row]
            if gone:
                out.append(f"answers_log[{i}]: missing {', '.join(gone)}")
            if "assumed" in row and not isinstance(row["assumed"], bool):
                out.append(f"answers_log[{i}]: assumed not a bool")
    elif "answers_log" in brief:
        out.append("answers_log: not a list")

    checklist = brief.get("success_checklist")
    if isinstance(checklist, dict):
        gone = [k for k in HEATH_KEYS if k not in checklist]
        if gone:
            out.append(f"success_checklist: missing {', '.join(gone)}")
        for k in HEATH_KEYS:
            if k in checklist and not _text(checklist[k]):
                out.append(f"success_checklist.{k}: empty or not a string")
    elif "success_checklist" in brief:
        out.append("success_checklist: not an object")

    parent = brief.get("parent")
    if parent is not None:
        n, version = _parent_number(parent), brief.get("version")
        if n is None:
            out.append(f"parent: {parent!r} neither null, an int nor vN")
        else:
            if _int(version) and n >= version:
                out.append(f"parent: {parent!r} not below version {version}")
            path = Path(brief_dir) / f"brief-v{n}.json"
            if not path.is_file():
                out.append(f"parent: {parent!r} names no brief file ({path.name})")
    return out


def diff(old: dict, new: dict, outline: dict | None = None) -> list[str]:
    """Changed top-level fields (`field: <name>`) and key-line indices
    (`key_line[i]: <sub-fields>` / `added` / `removed`). Given an outline, a changed/removed
    key line names its slides; a `note:` leads, changed or not, when its brief_version ≠ old's."""
    out: list[str] = []
    if outline is not None and outline.get("brief_version") != old.get("version"):
        out.append(
            f"note: outline keyed to brief_version {outline.get('brief_version')},"
            f" not v{old.get('version')}"
        )

    def slides(i: int) -> str:
        if outline is None:
            return ""
        ids = [s["id"] for s in outline.get("slides") or [] if s.get("key_line") == i]
        return f" · slides {' '.join(ids) or 'none'}"

    for key in sorted(set(old) | set(new)):
        if key == "key_lines":
            continue
        if old.get(key) != new.get(key):
            out.append(f"field: {key}")
    a = old.get("key_lines") or []
    b = new.get("key_lines") or []
    for i in range(max(len(a), len(b))):
        if i >= len(a):
            out.append(f"key_line[{i}]: added")
        elif i >= len(b):
            out.append(f"key_line[{i}]: removed{slides(i)}")
        elif a[i] != b[i]:
            changed = sorted(
                k for k in set(a[i]) | set(b[i]) if a[i].get(k) != b[i].get(k)
            )
            out.append(f"key_line[{i}]: {', '.join(changed)}{slides(i)}")
    return out


def latest(directory: Path = NARRATIVE_DIR) -> str:
    """Highest brief-vN.json by numeric N (v10 beats v3), or `none`."""
    found = []
    for p in Path(directory).glob("brief-v*.json"):
        m = BRIEF_RE.match(p.name)
        if m:
            found.append((int(m.group(1)), p.name))
    return max(found)[1] if found else "none"


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    usage = (
        "usage: narrative.py validate <brief> [--index index.json]"
        " | diff <vN.json> <vM.json> [--outline <path>] | latest [dir]"
    )
    if len(argv) < 2:
        print(usage, file=sys.stderr)
        return 2
    cmd, args = argv[1], argv[2:]
    if cmd == "validate" and args:
        index_path = INDEX_JSON
        if "--index" in args:
            i = args.index("--index")
            index_path = Path(args[i + 1])
            args = args[:i] + args[i + 2 :]
        if len(args) != 1:
            print(usage, file=sys.stderr)
            return 2
        if not index_path.is_file():
            print(f"index absent ({index_path})")
            return 1
        brief_path = Path(args[0])
        bad = problems(
            _load(brief_path), _load(index_path), brief_path.resolve().parent
        )
        if bad:
            print("\n".join(bad))
            return 1
        print(f"ok {brief_path}")
        return 0
    outline_path = OUTLINE_JSON
    if cmd == "diff" and "--outline" in args[:-1]:
        i = args.index("--outline")
        outline_path = Path(args[i + 1])
        args = args[:i] + args[i + 2 :]
    if cmd == "diff" and len(args) == 2:
        if not outline_path.is_file():
            print(f"error: no outline at {outline_path}", file=sys.stderr)
            return 1
        lines = diff(_load(args[0]), _load(args[1]), _load(outline_path))
        if lines:
            print("\n".join(lines))
        return 0
    if cmd == "latest" and len(args) <= 1:
        print(latest(Path(args[0]) if args else NARRATIVE_DIR))
        return 0
    print(usage, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
