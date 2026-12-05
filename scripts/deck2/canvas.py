"""The v2 `canvas` form's grammar: a free layout of nodes on a 4x3 grid joined by edges.

Lives OUTSIDE scripts/deck/forms.py (DRAWABLE/WHEN/REQUIRES/OPTIONAL/TOPOLOGY) so the old
path's routing table, form-params block and `--smoke` sweep never see it; render.py
dispatches `visual.form == "canvas"` here before its FORMS table. Stdlib only.
"""

from __future__ import annotations

COLS, ROWS = 4, 3
NODES_MAX = 12
NODE_KINDS = ("box", "ghost", "verdict")


def params_problems(params) -> list[str]:
    """Every rule the canvas grammar refuses, one line each; [] means drawable."""
    out: list[str] = []
    nodes = params.get("nodes") if isinstance(params, dict) else None
    edges = params.get("edges", []) if isinstance(params, dict) else []
    if not isinstance(nodes, list) or not nodes:
        return ["canvas has no nodes"]
    if len(nodes) > NODES_MAX:
        out.append(f"canvas has {len(nodes)} nodes, cap {NODES_MAX}")
    seen: set[str] = set()
    cells: dict[tuple, str] = {}
    for i, n in enumerate(nodes):
        nid = n.get("id")
        tag = f"node {nid!r}" if nid else f"node #{i}"
        if not nid:
            out.append(f"{tag}: empty id")
        elif nid in seen:
            out.append(f"{tag}: duplicate id")
        seen.add(nid)
        if not str(n.get("label", "")).strip():
            out.append(f"{tag}: empty label")
        col, row = n.get("col"), n.get("row")
        if not isinstance(col, int) or not 0 <= col < COLS:
            out.append(f"{tag}: col {col!r} outside 0-{COLS - 1}")
        if not isinstance(row, int) or not 0 <= row < ROWS:
            out.append(f"{tag}: row {row!r} outside 0-{ROWS - 1}")
        if (col, row) in cells:
            out.append(f"{tag}: same cell ({col}, {row}) as node {cells[col, row]!r}")
        cells.setdefault((col, row), nid or f"#{i}")
        kind = n.get("kind", "box")
        if kind not in NODE_KINDS:
            out.append(f"{tag}: unknown kind {kind!r} (one of {', '.join(NODE_KINDS)})")
    for i, e in enumerate(edges or []):
        for end in ("from", "to"):
            ref = e.get(end)
            if ref not in seen:
                out.append(f"edge #{i}: {end} {ref!r} names no node")
        if e.get("from") is not None and e.get("from") == e.get("to"):
            out.append(f"edge #{i}: from and to are both {e['from']!r} (self-edge)")
    return out
