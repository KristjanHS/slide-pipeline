#!/usr/bin/env python3
"""Bundle the atoms of the policy file's `AUDIENCE` into ONE file for an external slide generator.

Output: `dist/deck-input.md` (build output, gitignored) or stdout with `--stdout`.
Shape: the one brief (`content/prompts/deck-visuals.md`, frontmatter dropped, its
`<!-- banned-vocabulary -->` placeholder filled from `BANNED` in `content/deck-policy.json`),
then every `content/deck.json` slot in running order, each holding its atoms verbatim
(frontmatter kept). Marker comments `<!-- slot: id -->` / `<!-- atom: id -->` delimit the parts.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent / "deck"))
import content_root  # noqa: E402  (scripts/deck, not installed)

ROOT = content_root.ROOT
ATOMS = ROOT / "content" / "atoms"
DECK = ROOT / "content" / "deck.json"
BRIEF = ROOT / "content" / "prompts" / "deck-visuals.md"
OUT = ROOT / "dist" / "deck-input.md"
PLACEHOLDER = "<!-- banned-vocabulary -->"

FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def split(text: str) -> tuple[dict, str]:
    m = FRONT.match(text)
    if not m:
        raise SystemExit("no frontmatter")
    return yaml.safe_load(m.group(1)) or {}, text[m.end() :]


def banned() -> list[str]:
    words = content_root.policy("BANNED")
    if not words:
        raise SystemExit(f"BANNED is empty in {content_root.POLICY}")
    return words


def bundle() -> str:
    _, brief = split(BRIEF.read_text())
    if PLACEHOLDER not in brief:
        raise SystemExit(f"{BRIEF} lacks {PLACEHOLDER}")
    brief = brief.replace(PLACEHOLDER, "\n".join(f"- `{w}`" for w in banned()))

    slots = json.loads(DECK.read_text())["slots"]
    audience = content_root.policy("AUDIENCE")
    atoms = []
    for path in sorted(ATOMS.glob("*.md")):
        text = path.read_text()
        data, _ = split(text)
        if audience in data.get("audience", []):
            atoms.append((path.stem, data, text))

    parts = [brief.rstrip(), ""]
    for n, slot in enumerate(slots, 1):
        mine = sorted(
            (a for a in atoms if a[1].get("slot") == slot["id"]),
            key=lambda a: (a[1].get("order", float("inf")), a[0]),
        )
        parts += [
            f"<!-- slot: {slot['id']} -->",
            f"# Section {n} — {slot['title']}",
            "",
        ]
        if not mine:
            parts += ["_No atoms in this section yet._", ""]

        # A slot may cut into named sections. Group by the atom's
        # `section` facet and walk `deck.json`'s section order; a slot with no
        # `sections` keeps the single-header behaviour (one unnamed group).
        sections = slot.get("sections") or []
        groups: list[tuple[dict | None, list]] = [
            (sec, [a for a in mine if a[1].get("section") == sec["id"]])
            for sec in sections
        ]
        placed = {a[0] for _, atoms_in in groups for a in atoms_in}
        # Anything the sections do not claim still bundles, headerless, rather
        # than disappearing: every atom appears exactly once.
        groups.append((None, [a for a in mine if a[0] not in placed]))

        for sec, atoms_in in groups:
            if sec and atoms_in:
                parts += [
                    f"<!-- section: {sec['id']} -->",
                    f"## {sec['title']}",
                    "",
                ]
            for stem, data, text in atoms_in:
                parts += [f"<!-- atom: {stem} -->", text.rstrip(), ""]
                notes = data.get("notes")
                if notes:
                    parts += (
                        ["## Notes (spoken)", ""]
                        + [f"- {line}" for line in notes]
                        + [""]
                    )
    return "\n".join(parts) + "\n"


def main(argv: list[str]) -> int:
    out = bundle()
    if "--stdout" in argv:
        sys.stdout.write(out)
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(out)
    print(f"wrote {OUT.relative_to(ROOT)} ({out.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
