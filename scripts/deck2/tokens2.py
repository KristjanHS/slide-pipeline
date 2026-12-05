#!/usr/bin/env python3
"""Ask Anthropic count_tokens for the exact token count of the
pass-1 pack and print the measured milli-B/token, the retune bound for
`MILLI_B_PER_TOK` in content/deck-policy.json. Network, opt-in, never part of `make test`. Stdlib only; the key comes
from the environment only.

    tokens2.py [sources/deck-upload/packs/deck2.md]
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "deck"))
sys.path.insert(0, str(HERE))

import content_root  # noqa: E402
import outline  # noqa: E402
import pack2  # noqa: E402
import packs  # noqa: E402

API_URL = "https://api.anthropic.com/v1/messages/count_tokens"
API_VERSION = "2023-06-01"
MODEL = "claude-opus-5-5"
PACK_MD = packs.OUT / f"{pack2.PACK_NAME}.md"


def request(md: str, key: str) -> urllib.request.Request:
    """The count_tokens POST for one user message holding the pack text."""
    body = {"model": MODEL, "messages": [{"role": "user", "content": md}]}
    return urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode(),
        headers={
            "x-api-key": key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        },
        method="POST",
    )


def main(argv: list[str]) -> int:
    path = Path(argv[0]) if argv else PACK_MD
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print(
            "error: ANTHROPIC_API_KEY not set (tokens2.py reads the key from the environment only)",
            file=sys.stderr,
        )
        return 1
    if not path.is_file():
        print(f"error: no pack at {path} — {outline.PACK2_HINT}", file=sys.stderr)
        return 1
    md = path.read_text(encoding="utf-8")
    try:
        # URL is the API_URL https literal, never user input
        with urllib.request.urlopen(request(md, key), timeout=60) as r:  # nosec B310 # nosemgrep
            n = json.loads(r.read())["input_tokens"]
    except urllib.error.HTTPError as e:
        body = " ".join(e.read().decode(errors="replace").split())[:200]
        print(f"error: count_tokens HTTP {e.code}: {body}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"error: count_tokens unreachable: {e}", file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError) as e:
        print(f"error: count_tokens unreadable reply: {e!r}", file=sys.stderr)
        return 1
    if not isinstance(n, int) or n <= 0:
        print(f"error: count_tokens returned input_tokens {n!r}", file=sys.stderr)
        return 1
    size = len(md.encode())
    measured = size * 1000 // n
    print(
        f"{n} tokens · {size} B · {measured} milli-B/token measured"
        f" · est {pack2.est_tokens(size)} at MILLI_B_PER_TOK {content_root.policy('MILLI_B_PER_TOK')}"
    )
    print(f"retune: MILLI_B_PER_TOK <= {measured}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
