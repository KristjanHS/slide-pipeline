"""The content root: the directory holding `content/`, `sources/` and `dist/`.

`SLIDE_CONTENT_ROOT` names it; unset, it is the current directory. Content paths in the deck
modules hang off `ROOT`, so the engine can live in a different checkout than the content.
"""

from __future__ import annotations

import functools
import json
import os
from pathlib import Path

ROOT = Path(os.environ.get("SLIDE_CONTENT_ROOT") or Path.cwd()).resolve()
POLICY = ROOT / "content" / "deck-policy.json"


@functools.cache
def policies() -> dict:
    """`POLICY` parsed on first call, never at import; tests patch this dict."""
    return json.loads(POLICY.read_text(encoding="utf-8"))


def policy(key: str):
    """One policy value; no default, a key missing from `POLICY` raises."""
    data = policies()
    if key not in data:
        raise KeyError(f"{key} missing from {POLICY}")
    return data[key]
