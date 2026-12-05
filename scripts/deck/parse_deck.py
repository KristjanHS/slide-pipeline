"""Parse deck-input.md on its marker comments: <!-- slot: id -->, <!-- section: id -->, <!-- atom: stem -->.

Output: a list of slots; each slot has an optional list of named sections; atoms hang off the
innermost open container. Nothing is inferred beyond what the markers and headings say.
"""

import datetime
import json
import re
import sys
from pathlib import Path

import yaml

MARKER = re.compile(r"^<!-- (slot|section|atom): ([^ ]+) -->\s*$")
HEADING = re.compile(r"^(#{1,2}) (.+?)\s*$")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def _iso_dates(value):
    """Frontmatter, with every YAML date rendered back as the ISO string it was written as.

    `yaml.safe_load` promotes an unquoted `2026-09-12` to `datetime.date`, which `json.dumps`
    refuses -- so one dated key anywhere in an atom's frontmatter kills the whole spec pipeline.
    Every consumer downstream of here is JSON
    and compares dates as ISO strings, including the sessions store this key references, so the
    string form is the pipeline's only date type. Recursive: the key is a nested mapping.
    """
    if isinstance(value, dict):
        return {k: _iso_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_iso_dates(v) for v in value]
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value


def parse_atom(stem, lines):
    text = "\n".join(lines)
    m = re.match(r"\s*---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        raise ValueError(f"atom {stem}: no frontmatter")
    fm = _iso_dates(yaml.safe_load(m.group(1)))
    body = m.group(2)

    # body = "# Title" + prose, then "## Evidence", then "## Notes (spoken)"
    ev_split = re.split(r"^## Evidence\s*$", body, maxsplit=1, flags=re.M)
    prose_block = ev_split[0]
    rest = ev_split[1] if len(ev_split) > 1 else ""
    after_ev = re.split(r"^## Notes \(spoken\)\s*$", rest, maxsplit=1, flags=re.M)[0]

    prose_lines = [ln for ln in prose_block.splitlines() if not ln.startswith("# ")]
    prose = "\n".join(prose_lines).strip()

    ev_lines = [ln[2:] for ln in after_ev.splitlines() if ln.startswith("> ")]
    if not ev_lines or any(ln.strip() == ">" for ln in after_ev.splitlines()):
        raise ValueError(f"atom {stem}: evidence is not a single blockquote paragraph")
    wrapped = len(ev_lines) > 1
    # A hard-wrapped blockquote is one markdown paragraph: join with one space.
    ev_lines = [" ".join(ln.strip() for ln in ev_lines)]
    ev_commentary = "\n".join(
        ln for ln in after_ev.splitlines() if not ln.startswith(">")
    ).strip()

    images = [{"alt": a, "src": s} for a, s in IMAGE.findall(body)]

    return {
        "stem": stem,
        "frontmatter": fm,
        "prose": prose,
        "evidence": ev_lines[0],
        "evidence_was_wrapped": wrapped,
        "evidence_commentary": ev_commentary,
        "images": images,
    }


def parse(path):
    raw = Path(path).read_text(encoding="utf-8").splitlines()
    slots, cur_slot, cur_section, cur_atom, buf = [], None, None, None, []

    def flush_atom():
        nonlocal cur_atom, buf
        if cur_atom is not None:
            atom = parse_atom(cur_atom, buf)
            (cur_section or cur_slot)["atoms"].append(atom)
        cur_atom, buf = None, []

    pending = None  # container waiting for its heading
    for line in raw:
        mk = MARKER.match(line)
        if mk:
            kind, ident = mk.groups()
            flush_atom()
            if kind == "slot":
                cur_slot = {
                    "id": ident,
                    "title": None,
                    "sections": [],
                    "atoms": [],
                }
                slots.append(cur_slot)
                cur_section = None
                pending = cur_slot
            elif kind == "section":
                cur_section = {"id": ident, "title": None, "atoms": []}
                cur_slot["sections"].append(cur_section)
                pending = cur_section
            else:
                cur_atom = ident
            continue
        if cur_atom is not None:
            buf.append(line)
            continue
        if pending is not None:
            t = HEADING.match(line)
            if t:
                pending["title"] = t.group(2)
                pending = None
    flush_atom()
    return slots


def all_atoms(slots):
    for s in slots:
        yield from s["atoms"]
        for sec in s["sections"]:
            yield from sec["atoms"]


if __name__ == "__main__":
    slots = parse(sys.argv[1])
    atoms = list(all_atoms(slots))
    n_sections = sum(len(s["sections"]) for s in slots)
    n_img = sum(1 for a in atoms if a["images"])
    print(
        f"slots: {len(slots)}  named sections: {n_sections}  atoms: {len(atoms)}  atoms with a named image: {n_img}"
    )
    for s in slots:
        direct = len(s["atoms"])
        nested = sum(len(x["atoms"]) for x in s["sections"])
        print(f"  [{s['id']}] {s['title']} — atoms {direct + nested}")
        for x in s["sections"]:
            print(f"      ({x['id']}) {x['title']} — atoms {len(x['atoms'])}")
    Path(sys.argv[2]).write_text(
        json.dumps(slots, indent=1, ensure_ascii=False), encoding="utf-8"
    )
