"""The prose audit both deck paths share: the banned vocabulary, the delivery-copy leak, and the
"every number and date must appear in the source" rule.

Moved out of `build_spec.py` with signatures intact; `build_spec.py` re-exports
every name here, so `import build_spec as b; b._unsourced(...)` still holds. The v2 path
(`scripts/deck2/spec2.py`) imports this module directly and passes the cited sections' text as
`src`, never the whole pack. `audit()` itself -- the per-kind policy dispatch over the old path's
atoms -- stays in `build_spec.py`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import content_root  # noqa: E402  (same directory, not installed)
from forms import NUMBER_WORDS, WORD_DIGIT, leaks  # noqa: E402  (same directory, not installed)


def banned() -> tuple[str, ...]:
    """`BANNED` from `content_root.POLICY`, read at call time."""
    return tuple(content_root.policy("BANNED"))


LEAK = "default copy"  # the problem prefix build_spec's report() and main() single out


ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
MONTH = re.compile(
    r"\b(?:jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|"
    r"june|july|august|september|october|november|december)\b",
    re.I,
)


def _words(texts: list[str]) -> list[str]:
    """The checks every policy shares: the banned vocabulary and the delivery refusal."""
    problems = [
        f"banned '{b}' in: {t}" for t in texts for b in banned() if b in t.lower()
    ]
    return problems + [f"{LEAK} '{phrase}' in: {t}" for phrase, t in leaks(texts)]


# "the second half", "the other third": a position in a text, not a figure; dropped before the word scan.
ORDINAL_PART = re.compile(
    r"\b(?:first|second|other|latter|former|back|front)\s+(?:half|third|quarter)s?\b",
    re.I,
)


def _unsourced(t: str, src: str, where: str) -> list[str]:
    """Numbers, ISO dates and month names in `t` that `src` does not carry."""
    problems = [
        f"date {d} not in {where}: {t}" for d in ISO_DATE.findall(t) if d not in src
    ] + [
        f"date {m} not in {where}: {t}"
        for m in MONTH.findall(t)
        if not re.search(rf"\b{m}\b", src, re.I)
    ]
    problems += [
        f"number {num} not in {where}: {t}"
        for num in re.findall(r"\d+(?:\.\d+)?", t)
        if not re.search(rf"(?<![\d.]){re.escape(num)}(?!\d|\.\d)", src)
    ]
    return problems + [
        f"number {w} not in {where}: {t}"
        for w in NUMBER_WORDS.findall(ORDINAL_PART.sub(" ", t))
        if not _word_in(w, src)
    ]


def _word_in(word: str, src: str) -> bool:
    """`src` carries the number word (any case, plural) or, for a cardinal, its digit form."""
    stem = word.lower().rstrip("s")
    if re.search(rf"\b{stem}s?\b", src, re.I):
        return True
    digit = WORD_DIGIT.get(stem)
    return bool(digit) and bool(re.search(rf"(?<![\d.]){digit}(?!\d|\.\d)", src))


def _licence(kind: str, texts: list[str]) -> list[str]:
    """The bridge licence's text half: the shared word checks, then no date, no number."""
    problems = _words(texts)
    for t in texts:
        if ISO_DATE.search(t) or MONTH.search(t):
            problems.append(f"date in {kind}: {t}")
        elif re.search(r"\d", t):
            problems.append(f"number in {kind}: {t}")
    return problems
