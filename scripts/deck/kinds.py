"""The one slide-kind registry: every kind the pipeline emits, and what each kind owes.
A spec builder may derive its policy tables from it; `render.py` resolves each `drawer` at import."""

import datetime
import re
from typing import NamedTuple

# Caps on a v2 composed slide's lists; drawers refuse over the cap; split before they see it.
BODY_MAX = 4  # text_visual.body lines
ROWS_MAX = 5  # compare rows per column
# A statement: a topic `label` in the title slot, then `text` as one or two paragraphs (a blank
# line between) -- the lead -- then optional `bullets[]`, an optional `closing` line and, under
# the closing, an optional `closing_note` (small grey; a PLAIN LINE's short original). The
# length cap binds each paragraph, each bullet, the closing and the note; render-fit still
# binds the face.
LABEL_WORDS = (2, 5)
STATEMENT_PARAS = 2
STATEMENT_PARA_MAX = 200  # chars; a paragraph over 200 becomes bullets


# An optional `refrain` on any composed slide: one line in render.refrain_band at T_BODY, unshrunk.
REFRAIN_MAX = 80  # chars


def refrain_problems(f: dict) -> list[str]:
    """When present, `refrain` is a non-empty string of at most REFRAIN_MAX chars."""
    if "refrain" not in f:
        return []
    r = f["refrain"]
    if not isinstance(r, str) or not r.strip():
        return ["refrain must be a non-empty string"]
    if len(r) > REFRAIN_MAX:
        return [f"refrain is {len(r)} chars, cap {REFRAIN_MAX}"]
    return []


# An optional `subtitle` under a titled composed slide's title (render._v2_title): one small grey
# line, unshrunk -- a PLAIN LINE's short original under the plain title.
SUBTITLE_KINDS = frozenset({"text_visual", "compare", "visual", "media"})
SUBTITLE_MAX = 80  # chars


def subtitle_problems(f: dict) -> list[str]:
    """When present, `subtitle` sits on a SUBTITLE_KINDS slide (the kinds _v2_title draws it on)
    and is a non-empty string of at most SUBTITLE_MAX chars."""
    if "subtitle" not in f:
        return []
    if f.get("kind") not in SUBTITLE_KINDS:
        return [
            f"subtitle on a {f.get('kind')!r} slide: only {', '.join(sorted(SUBTITLE_KINDS))} draw one"
        ]
    t = f["subtitle"]
    if not isinstance(t, str) or not t.strip():
        return ["subtitle must be a non-empty string"]
    if len(t) > SUBTITLE_MAX:
        return [f"subtitle is {len(t)} chars, cap {SUBTITLE_MAX}"]
    return []


# An optional `date` on any composed slide: ISO, drawn written out by render.date_chip.
DATE_RE = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")


def _real_date(d) -> bool:
    if not isinstance(d, str) or not (m := DATE_RE.fullmatch(d)):
        return False
    y, mo, day = (int(g or 1) for g in m.groups())
    try:
        datetime.date(y, mo, day)
    except ValueError:
        return False
    return True


def date_values(v) -> list[str]:
    """The date strings a `date` field carries: [v] for a string, its strings for a list."""
    if isinstance(v, str):
        return [v]
    return [d for d in v if isinstance(d, str)] if isinstance(v, list) else []


def date_problems(f: dict, span_ok) -> list[str]:
    """When present, `date` is `YYYY-MM-DD` / `YYYY-MM`, or -- on an id in `span_ok` -- a [first, last] span of two, first <= last."""
    if "date" not in f:
        return []
    v = f["date"]
    if _real_date(v):
        return []
    if isinstance(v, list) and len(v) == 2 and all(map(_real_date, v)):
        if v[0] > v[1]:
            return [f"date span {v!r} runs backwards"]
        if f.get("id") not in span_ok:
            return [
                f"date span {v!r} on {f.get('id')!r}: one date per chip outside the span allow-list"
            ]
        return []
    return [f"date must be YYYY-MM-DD, YYYY-MM or a two-item span of them: {v!r}"]


def paragraphs(text: str) -> list[str]:
    """A statement `text` split on blank lines; inner whitespace kept."""
    return [p.strip() for p in text.split("\n\n")]


def statement_problems(f: dict) -> list[str]:
    """What a filed statement owes: a `label` of LABEL_WORDS words, `text` within the caps, and,
    when present, `bullets` a non-empty list and `closing` a string, each within the char cap,
    and `closing_note` a string within the cap, only under a `closing`."""
    bad = []
    label, text = f.get("label"), f.get("text")
    lo, hi = LABEL_WORDS
    if not isinstance(label, str) or not lo <= len(label.split()) <= hi:
        bad.append(f"statement label must be {lo}-{hi} words: {label!r}")
    if not isinstance(text, str) or not text.strip():
        return bad + ["statement text must be a non-empty string"]
    paras = paragraphs(text)
    if len(paras) > STATEMENT_PARAS or not all(paras):
        bad.append(
            f"statement text has {len(paras)} paragraphs, cap {STATEMENT_PARAS}, none empty"
        )
    bad += [
        f"statement paragraph {i} is {len(p)} chars, cap {STATEMENT_PARA_MAX}"
        for i, p in enumerate(paras, 1)
        if len(p) > STATEMENT_PARA_MAX
    ]
    if "bullets" in f:
        bullets = f["bullets"]
        if not isinstance(bullets, list) or not bullets:
            bad.append("statement bullets must be a non-empty list of strings")
        else:
            for i, b in enumerate(bullets, 1):
                if not isinstance(b, str) or not b.strip():
                    bad.append(f"statement bullet {i} must be a non-empty string")
                elif len(b) > STATEMENT_PARA_MAX:
                    bad.append(
                        f"statement bullet {i} is {len(b)} chars, cap {STATEMENT_PARA_MAX}"
                    )
    if "closing" in f:
        c = f["closing"]
        if not isinstance(c, str) or not c.strip():
            bad.append("statement closing must be a non-empty string")
        elif len(c) > STATEMENT_PARA_MAX:
            bad.append(f"statement closing is {len(c)} chars, cap {STATEMENT_PARA_MAX}")
    if "closing_note" in f:
        n = f["closing_note"]
        if "closing" not in f:
            bad.append("statement closing_note needs a closing to sit under")
        if not isinstance(n, str) or not n.strip():
            bad.append("statement closing_note must be a non-empty string")
        elif len(n) > STATEMENT_PARA_MAX:
            bad.append(
                f"statement closing_note is {len(n)} chars, cap {STATEMENT_PARA_MAX}"
            )
    return bad


class Kind(NamedTuple):
    drawer: str  # a render.py function name, resolved there at import; a miss reds
    policy: tuple  # audit policies a spec builder dispatches on; () = never audited
    anchors: int  # atom stems an interpretive slide must name; 0 = none
    evidence: bool  # the slide carries the atom's quoted evidence line
    composed: bool  # the slide carries the turn's own composed sentences
    page: bool  # a full-deck page
    page_reads_atoms: bool  # a page whose numbers may also come from a shipped atom


KINDS = {
    "atom": Kind("atom_slide", ("quote", "composed"), 0, True, True, False, False),
    "build": Kind("build_slide", (), 0, True, True, False, False),
    "todo": Kind("todo_slide", (), 0, False, False, False, False),
    "hole": Kind("todo_slide", (), 0, True, True, False, False),
    "divider": Kind("divider", (), 0, False, False, False, False),
    "cover": Kind("cover", ("page",), 0, False, False, True, False),
    "intro": Kind("intro", ("page",), 0, False, False, True, False),
    "toc": Kind("toc", ("page",), 0, False, False, True, False),
    "summary": Kind("summary", ("page",), 0, False, False, True, True),
    "bridge": Kind("bridge_slide", ("interpretive",), 2, False, True, False, False),
    "callback": Kind("bridge_slide", ("interpretive",), 1, False, True, False, False),
    # deck v2 composed kinds: policy=() keeps the atom audit off them.
    "statement": Kind("statement_slide", (), 0, False, True, False, False),
    "text_visual": Kind("text_visual_slide", (), 0, False, True, False, False),
    "quote": Kind("quote_slide", (), 0, False, True, False, False),
    "visual": Kind("visual_slide", (), 0, False, True, False, False),
    "compare": Kind("compare_slide", (), 0, False, True, False, False),
    # a pinned picture slide: never composed.
    "media": Kind("media_slide", (), 0, False, False, False, False),
}
