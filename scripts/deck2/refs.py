#!/usr/bin/env python3
"""The one ref grammar `narrative`, `pack2` and `outline` import, the hint index's
schema, and `resolve` — a ref points at a chapter section, a source passage or a commit.

    refs.py check [index.json]   # schema + resolution over every row; exit 1, one line each
"""

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "deck"))
import content_root  # noqa: E402  (sibling directory, not installed)

ROOT = content_root.ROOT
INDEX_JSON = ROOT / "content/deck/narrative/index.json"
SRC_MAP = ROOT / "sources/deck-upload/src-map.json"

SECTION_RE = re.compile(
    r"^(atom:[a-z0-9-]+|chapter:\d\d-[a-z0-9-]+|context:(thesis|ladder|storyline|lessons)"
    r"|topic:[a-z0-9-]+|sidecar:[a-z0-9-]+)$"
)
assert SECTION_RE.pattern.endswith(")$"), SECTION_RE.pattern
REF_RE = re.compile(
    SECTION_RE.pattern[:-2]
    + r"|chapter:\d\d-[a-z0-9-]+#.+|src:[a-z0-9-]+|commit:[a-z0-9_.-]+@[0-9a-f]{7,40})$"
)
TRACKED_KINDS = (
    "atom",
    "chapter",
    "context",
    "topic",
    "sidecar",
)  # resolvable from HEAD alone
ID_RE = re.compile(r"^[a-z0-9-]+$")
ROW_KEYS = ("id", "label", "kind", "ref")
KINDS = ("topic", "claim", "question", "answer")
LABEL_MAX_WORDS = 20
# a label is own words: never a path, a file name, a SHA or a pasted commit subject
LABEL_LEAK_RE = re.compile(
    r"/|\.(docx|md|json|txt)\b|\b[0-9a-f]{7,}\b|^\w+(\([^)]*\))?!?: "
)


def is_tracked(ref: str) -> bool:
    return ref.partition(":")[0] in TRACKED_KINDS


def load_index(path: Path = INDEX_JSON) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def problems(rows) -> list[str]:
    """Schema refusals over the index rows; `[]` means every row is well-formed."""
    if not isinstance(rows, list):
        return ["index: not a list of rows"]
    out, seen = [], set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            out.append(f"row {i}: not an object")
            continue
        rid = row.get("id")
        at = f"row {i} ({rid})"
        if sorted(row) != sorted(ROW_KEYS):
            out.append(f"{at}: keys {sorted(row)} != {sorted(ROW_KEYS)}")
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            out.append(f"{at}: id not [a-z0-9-]+")
        elif rid in seen:
            out.append(f"{at}: duplicate id")
        seen.add(rid)
        if row.get("kind") not in KINDS:
            out.append(f"{at}: kind {row.get('kind')!r} not in {KINDS}")
        label = row.get("label")
        if not isinstance(label, str) or not label.strip():
            out.append(f"{at}: empty label")
        elif len(label.split()) > LABEL_MAX_WORDS:
            out.append(f"{at}: label over {LABEL_MAX_WORDS} words")
        elif LABEL_LEAK_RE.search(label):
            out.append(f"{at}: label carries a path, file, SHA or commit subject")
        ref = row.get("ref")
        if not isinstance(ref, str) or not REF_RE.fullmatch(ref):
            out.append(f"{at}: ref {ref!r} off the grammar")
    return out


def _map_path(entry) -> str | None:
    return (
        entry.get("path")
        if isinstance(entry, dict)
        else entry
        if isinstance(entry, str)
        else None
    )


def clones_dir() -> Path:
    """Where a `commit:<repo>@<sha>` cite looks for `<repo>`: policy `CLONES_DIR`, `~` expanded."""
    return Path(content_root.policy("CLONES_DIR")).expanduser()


def resolve(
    ref: str, *, src_map=SRC_MAP, projects: Path | None = None, root: Path = ROOT
) -> str | None:
    """None when `ref` points at something that exists, else the problem. `src_map` is the map's
    path or an already-merged dict (map ∪ a return's `src_map`)."""
    if not REF_RE.fullmatch(ref):
        return f"{ref}: off the grammar"
    kind, _, rest = ref.partition(":")
    content = root / "content"
    if kind == "context":
        return None
    if kind in ("atom", "topic"):
        path = content / ("atoms" if kind == "atom" else "topics") / f"{rest}.md"
        return None if path.is_file() else f"{ref}: no {path.relative_to(root)}"
    if kind == "sidecar":
        found = any((content / "sidecars").glob(f"*/{rest}.md"))
        return None if found else f"{ref}: no content/sidecars/*/{rest}.md"
    if kind == "chapter":
        stem, _, heading = rest.partition("#")
        path = content / "journey" / f"{stem}.md"
        if not path.is_file():
            return f"{ref}: no content/journey/{stem}.md"
        if (
            heading
            and f"## {heading}" not in path.read_text(encoding="utf-8").splitlines()
        ):
            return f"{ref}: no ## heading {heading!r} in {stem}.md"
        return None
    if kind == "src":
        if not isinstance(src_map, dict):
            if not Path(src_map).is_file():
                return f"{ref}: map absent ({src_map})"
            src_map = json.loads(Path(src_map).read_text(encoding="utf-8"))
        rel = _map_path(src_map.get(rest))
        if rel is None:
            return f"{ref}: slug not in the map"
        path = (root / rel).resolve()
        src_roots = tuple(content_root.policy("SRC_ROOTS"))
        if not any(path.is_relative_to((root / r).resolve()) for r in src_roots):
            return f"{ref}: {rel} outside the source roots {src_roots}"
        return None if path.is_file() else f"{ref}: {rel} missing"
    repo, _, sha = rest.partition("@")
    clone = Path(projects or clones_dir()) / repo
    if not (clone / ".git").exists():
        return f"{ref}: clone absent ({clone})"
    probe = subprocess.run(
        ["git", "-C", str(clone), "cat-file", "-e", f"{sha}^{{commit}}"],
        capture_output=True,
    )
    return None if probe.returncode == 0 else f"{ref}: commit {sha} not in {repo}"


def read(
    ref: str, *, src_map=SRC_MAP, projects: Path | None = None, root: Path = ROOT
) -> str | None:
    """The text a resolving `ref` points at (a `#heading` cite: that `##` section only, a commit:
    its message); None for a miss, a `context:` id (the pack holds those) or non-text."""
    if resolve(ref, src_map=src_map, projects=projects, root=root) is not None:
        return None
    kind, _, rest = ref.partition(":")
    content = root / "content"
    if kind in ("atom", "topic"):
        dirname = "atoms" if kind == "atom" else "topics"
        return (content / dirname / f"{rest}.md").read_text(encoding="utf-8")
    if kind == "sidecar":
        path = next((content / "sidecars").glob(f"*/{rest}.md"))
        return path.read_text(encoding="utf-8")
    if kind == "chapter":
        stem, _, heading = rest.partition("#")
        lines = (content / "journey" / f"{stem}.md").read_text(encoding="utf-8")
        if not heading:
            return lines
        lines = lines.splitlines()
        start = lines.index(f"## {heading}")
        end = next(
            (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
            len(lines),
        )
        return "\n".join(lines[start:end])
    if kind == "src":
        if not isinstance(src_map, dict):
            src_map = json.loads(Path(src_map).read_text(encoding="utf-8"))
        rel = _map_path(src_map.get(rest))
        try:
            return (root / rel).read_text(encoding="utf-8") if rel else None
        except UnicodeDecodeError:
            return None
    if kind == "commit":
        repo, _, sha = rest.partition("@")
        out = subprocess.run(
            [
                "git",
                "-C",
                str(Path(projects or clones_dir()) / repo),
                "log",
                "-1",
                "--format=%B",
                sha,
            ],
            capture_output=True,
            text=True,
        )
        return out.stdout if out.returncode == 0 else None
    return None


def check(index: Path = INDEX_JSON, **kw) -> list[str]:
    """`problems` then `resolve` over every row whose ref is a string."""
    if not Path(index).is_file():
        return [f"index absent ({index})"]
    rows = load_index(index)
    out = problems(rows)
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and isinstance(row.get("ref"), str):
            if (p := resolve(row["ref"], **kw)) is not None:
                out.append(f"{row.get('id')}: {p}")
    return out


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "check" or len(argv) > 2:
        print((__doc__ or "").strip(), file=sys.stderr)
        return 2
    index = Path(argv[1]) if len(argv) == 2 else INDEX_JSON
    out = check(index)
    for line in out:
        print(line, file=sys.stderr)
    if not out:
        print(f"ok: {len(load_index(index))} rows resolve")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
