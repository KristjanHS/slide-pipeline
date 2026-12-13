"""The drawable form vocabulary, as data.

`render.py` owns the drawing functions but needs `python-pptx`, which lives in `.venv`;
a spec builder may run on the system interpreter and must still know which forms have a
drawer. So the NAMES live here, importable by both, and `render.py` asserts its registry
matches this tuple at import time.

A pack may author an entry whose form is NOT in this tuple. That is deliberate: the
description is the durable artifact and the drawing function is the replaceable part, so
an undrawable form is a HOLE the build names and counts -- never a paraphrase of the atom
into a shape that happens to be implemented, and never a crash.
"""

from __future__ import annotations

import re

DRAWABLE: tuple[str, ...] = (
    "big_stat",
    "callout",
    "ranked_bars",
    "steps_rail",
    "fan",
    "loop_split",
    "two_paths",
    "flow_verdict",
    "state_rows",
    "reframe_map",
    "comparison_matrix",
    "venn",
    "hierarchical_layers",
    "self_locate_ladder",
    "tree_branching",
    "looks_like_is",
    "timeline",
    "budget_gauge",
    "session_lines",
)

# What each form is FOR, matched against the atom rather than guessed at. An authoring turn
# reads this table top-down and takes the first row whose phrase is true of the atom in hand;
# the priority is what makes "first" mean something when two rows both fit. The four rows
# above 50 follow common slide-design guidance: pick the layout from the content's shape,
# never leave that choice unstated.
#
# A form nobody can match is not a licence to paraphrase the atom into one that fits. It is a
# request to write a new drawer: the description is the durable artifact (see the module
# docstring), so an unmatched atom becomes a counted hole and its description stands.
WHEN: dict[str, tuple[str, int]] = {
    "big_stat": ("one number IS the point", 90),
    "callout": ("one line the room must remember", 80),
    "ranked_bars": ("three or more labelled quantities", 70),
    "steps_rail": ("an ordered procedure, three to six steps", 60),
    "fan": ("one question, many answers", 50),
    "loop_split": ("a loop beside the single outcome that breaks it", 50),
    "two_paths": ("one source, two fates", 50),
    "flow_verdict": ("left to right, ending in a verdict", 50),
    "state_rows": ("rows of states, one of them lit", 50),
    "reframe_map": ("before/after pairs, one vocabulary onto another", 50),
    "comparison_matrix": ("two or more options judged on the same factors", 50),
    "venn": ("two sets, and what belongs to both", 50),
    "hierarchical_layers": ("a ranked stack, each layer governing the one below", 50),
    "self_locate_ladder": ("a rung ladder, where the room bunches, one circled", 50),
    "tree_branching": ("a parent, its children, and their children", 50),
    "looks_like_is": ("what a thing looks like, set against what it actually is", 50),
    "timeline": ("dated points or era spans read left to right on one date axis", 50),
    "budget_gauge": ("a bar filling toward a limit, a point on it flagged", 50),
    "session_lines": ("several series climbing stepwise toward a shared ceiling", 50),
}
assert set(WHEN) == set(DRAWABLE), "WHEN and DRAWABLE disagree"


def catalog() -> list[tuple[str, str, int]]:
    """The routing table in reading order: highest priority first, ties in DRAWABLE order."""
    order = {name: i for i, name in enumerate(DRAWABLE)}
    return sorted(
        ((f, w, prio) for f, (w, prio) in WHEN.items()),
        key=lambda r: (-r[2], order[r[0]]),
    )


# What each drawer actually consumes. `render.py` reads these keys positionally out of
# `visual.params`, so a missing key or a list too short is an IndexError/KeyError at render
# time -- a crash, which is the one thing the build must never hand a reader. Declaring the
# shape here (data, no pptx) lets a spec builder refuse it as a counted hole instead.
#
# value: None = a scalar key that must be present and non-empty
#        int  = a list key that must carry at least that many items
#
# A `None` key reaches `box()`, which takes either a string or a list of lines, so both
# are legal there; only empty is not.
REQUIRES: dict[str, dict[str, int | None]] = {
    "big_stat": {"value": None, "caption": None, "context": 1, "source": None},
    "callout": {"line": None, "tag": None, "supports": 1},
    "ranked_bars": {"header": None, "rows": 3, "note": None},
    "steps_rail": {
        "header": None,
        "steps": 3,
        "outcome": None,
        "outcome_label": None,
    },
    "fan": {"question": None, "container": None, "items": 1, "ghost": None},
    "loop_split": {
        "left_header": None,
        "loop": 2,
        "loop_label": None,
        "right_header": None,
        "right_box": None,
        "right_label": None,
    },
    "two_paths": {
        "source": None,
        "top_header": None,
        "top_chain": 2,
        "top_tag": None,
        "bottom_header": None,
        "bottom_box": None,
        "bottom_tag": None,
    },
    "flow_verdict": {
        "left": 1,
        "right": 1,
        "arrow_label": None,
        "verdict": None,
        "ghost": None,
    },
    "state_rows": {
        "header": None,
        "states": 1,
        "highlight": None,
        "highlight_note": None,
        "footer": None,
    },
    "reframe_map": {
        "before": None,
        "after": None,
        "left_header": None,
        "right_header": None,
        "pairs": 1,
    },
    "comparison_matrix": {
        "header": None,
        "options": 2,
        "rows": 1,
    },
    "venn": {
        "header": None,
        "left": None,
        "right": None,
        "overlap": None,
    },
    "hierarchical_layers": {
        "header": None,
        "layers": 1,
        "direction": None,
    },
    "self_locate_ladder": {
        "question": None,
        "rungs": 4,
        "expected": None,
        "circled": None,
        "moved": None,
        "climb": None,
    },
    "tree_branching": {
        "root": None,
        "branches": 1,
    },
    "looks_like_is": {
        "subject": None,
        "looks_like": None,
        "is": None,
        "set_by": None,
        "scope": None,
    },
    # One drawer serves two disjoint shapes (two dated markers, or a stack of era bars in
    # lanes with one drawn lighter). The date axis is the only key both carry, so it is all
    # that is required; the drawer reads every other key with `.get`, drawing only what a
    # given atom supplies.
    "timeline": {"axis": None},
    "budget_gauge": {"bar": None, "limit": None, "trigger": None, "reads": 1},
    # A schematic line chart: the atom names a count of series ("three sessions"), a shape
    # rule (a staircase, never a taper) and a y-axis read as a share of each series' own
    # peak -- never a coordinate. All five keys carry the atom's own words and are printed,
    # so all five are required; the drawer synthesises only the illustrative step levels,
    # which assert an ordering (non-decreasing, peaking last), not a measured number.
    "session_lines": {
        "header": None,
        "lines": None,
        "shape": None,
        "axis": None,
        "negative": None,
    },
}
assert set(REQUIRES) == set(DRAWABLE), "REQUIRES and DRAWABLE disagree"

# The most items each list key draws readable; a key absent here has no cap.
MAX_ITEMS: dict[str, dict[str, int]] = {
    "big_stat": {"context": 3},
    "callout": {"supports": 2},
    "ranked_bars": {"rows": 5},
    "steps_rail": {"steps": 6},
    "hierarchical_layers": {"layers": 8},
    "self_locate_ladder": {"rungs": 6},
    "tree_branching": {"branches": 6},
    "budget_gauge": {"reads": 3},
}
BRANCH_CHILDREN_MAX = 8  # per tree_branching branch


# What each drawer ALSO reads, with `.get`, and draws only when the atom supplies it. REQUIRES
# is what a drawer indexes positionally (a crash if absent); these keys never crash if missing,
# so REQUIRES stays silent on them -- but an author who never sees them writes
# `timeline: {axis}` alone and drops the whole era shape. List these after the required keys
# so the author sees the full vocabulary; a test pins every key a drawer reads through `.get` -- a string
# literal, or a loop variable resolved to its `for ... in (...)` keys -- to REQUIRES | OPTIONAL.
# Only `timeline`'s one drawer serves two shapes and so reads keys beyond its single requirement;
# every other drawer indexes exactly its REQUIRES keys, so its OPTIONAL is empty.
OPTIONAL: dict[str, tuple[str, ...]] = {
    "big_stat": (),
    "callout": (),
    "ranked_bars": (),
    "steps_rail": (),
    "fan": (),
    "loop_split": (),
    "two_paths": (),
    "flow_verdict": (),
    "state_rows": ("notes",),  # one in-row note per state, the lit row's included
    "reframe_map": (),
    "comparison_matrix": (),
    "venn": (),
    "hierarchical_layers": (),
    "self_locate_ladder": (),
    "tree_branching": (),
    "looks_like_is": (),
    # the marker shape (early/later/before) and the era shape (the rest); axis is the one
    # required key both carry, so every other key d_timeline reads is optional and drawn only
    # when present. span_rule/negative are read through a loop variable, the rest as literals.
    "timeline": (
        "early",
        "later",
        "before",
        "spans",
        "lanes",
        "estimated",
        "estimated_note",
        "span_rule",
        "negative",
    ),
    "budget_gauge": (),
    "session_lines": (),
}
assert set(OPTIONAL) == set(DRAWABLE), "OPTIONAL and DRAWABLE disagree"
for _f, _opt in OPTIONAL.items():
    assert not (set(_opt) & set(REQUIRES[_f])), (
        f"OPTIONAL[{_f!r}] overlaps its REQUIRES keys"
    )


NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def magnitude(value: str) -> float | None:
    """The first number in a bar's value string, or None if it has none.

    `ranked_bars` draws each bar from its own printed figure, so the figure IS the length.
    A value with no number would draw a bar of nothing next to a label -- a picture asserting
    a quantity the slide never states -- so it is refused here rather than drawn.
    """
    if not isinstance(value, str):
        return None
    m = NUMBER.search(value)
    return float(m.group(0).replace(",", ".")) if m else None


def params_problems(form: str, params: dict, check_unread: bool = True) -> list[str]:
    """Why this form's drawer could not consume these params. Empty list = it can.
    `check_unread` also refuses a key no drawer reads; route() clears it (reroute reuses params).
    """
    out = []
    if check_unread:
        # a key no drawer reads is a generator invention the manifest refuses, never renders
        allowed = set(REQUIRES.get(form, {})) | set(OPTIONAL.get(form, ()))
        out += [
            f"param {k!r} is read by no {form} drawer"
            for k in params
            if k not in allowed
        ]
    for key, need in REQUIRES.get(form, {}).items():
        if key not in params:
            out.append(f"missing param {key!r}")
        elif need is None:
            v = params[key]
            ok = (
                (v.strip() if isinstance(v, str) else v)
                if isinstance(v, (str, list))
                else None
            )
            if not ok:
                out.append(f"param {key!r} must be a non-empty string or list of lines")
        elif not isinstance(params[key], list) or len(params[key]) < need:
            got = len(params[key]) if isinstance(params[key], list) else "not a list"
            out.append(f"param {key!r} needs >= {need} item(s), got {got}")
    if form == "reframe_map" and isinstance(params.get("pairs"), list):
        bad = [i for i, x in enumerate(params["pairs"]) if len(x) != 2]
        if bad:
            out.append(f"param 'pairs' rows {bad} are not 2-item [before, after]")
    # Upper bounds, where the fixed drawing band can no longer hold the count: rows stack
    # into the evidence rule at the foot, or a per-item box shrinks to zero/negative width
    # or height and vanishes (hierarchical_layers past 30 layers, tree_branching past 11
    # branches). No text-fit check catches either; the caps are the largest count each
    # drawer still renders readable, verified by rendering. The fix is to split the atom,
    # never to shrink the type: the back row of the room is the constraint.
    for key, cap in MAX_ITEMS.get(form, {}).items():
        if isinstance(params.get(key), list) and len(params[key]) > cap:
            out.append(
                f"param {key!r} has {len(params[key])}; {form} draws at most {cap}"
            )
    # tree_branching also stacks each branch's grandchildren down a column; past 8 the
    # column runs off the slide bottom (a per-branch bound the flat count above cannot see).
    if form == "tree_branching" and isinstance(params.get("branches"), list):
        deep = [
            i
            for i, br in enumerate(params["branches"])
            if isinstance(br, list) and len(br) - 1 > BRANCH_CHILDREN_MAX
        ]
        if deep:
            out.append(
                f"param 'branches' branches {deep} carry >{BRANCH_CHILDREN_MAX} grandchildren; "
                f"tree_branching draws at most {BRANCH_CHILDREN_MAX} per branch"
            )
    if form == "ranked_bars" and isinstance(params.get("rows"), list):
        bad = [i for i, x in enumerate(params["rows"]) if len(x) != 2]
        if bad:
            out.append(f"param 'rows' rows {bad} are not 2-item [label, value]")
        else:
            flat = [i for i, x in enumerate(params["rows"]) if magnitude(x[1]) is None]
            if flat:
                out.append(
                    f"param 'rows' rows {flat} carry no number to draw a bar from"
                )
    if form == "state_rows" and isinstance(params.get("states"), list):
        if params.get("highlight") not in params["states"]:
            out.append(
                "param 'highlight' is not one of 'states' -- no row would be lit"
            )
        notes = params.get("notes")
        if notes is not None and (
            not isinstance(notes, list)
            or len(notes) != len(params["states"])
            or not all(isinstance(n, str) and n.strip() for n in notes)
        ):
            out.append("param 'notes' must be one non-empty string per state")
    # timeline's one drawer serves two disjoint shapes, and `axis` (all REQUIRES asks) is
    # common to both -- so an atom with only `axis` picks neither branch and `d_timeline`
    # draws empty era bars. Refuse it here: it must carry either the marker shape (the keys
    # the `early`/`later` branch indexes) or the era shape (the keys the else-branch indexes).
    if form == "timeline":
        marker = any(params.get(k) for k in ("early", "later", "before"))
        era = any(
            params.get(k)
            for k in (
                "spans",
                "lanes",
                "estimated",
                "estimated_note",
                "span_rule",
                "negative",
            )
        )
        if not marker and not era:
            out.append(
                "timeline carries neither a marker shape (early/later/before) nor an "
                "era shape (spans/lanes/estimated/estimated_note/span_rule/negative)"
            )
    # `spans` rows are what the measured lanes index; a short row would draw a bar off a
    # missing date rather than refuse.
    if form == "timeline" and isinstance(params.get("spans"), list):
        bad = [
            i
            for i, x in enumerate(params["spans"])
            if not (isinstance(x, list) and len(x) == 4)
        ]
        if bad:
            out.append(
                f"param 'spans' rows {bad} are not 4-item"
                " [tool, first date, last date, estimated]"
            )
    return out


# ---- the reroute layer: a void is a trigger, not a terminal ----
#
# `params_problems` says a drawer cannot consume an entry; `FORBID` says a drawer that CAN
# still must not, for a reason stated per row. Either voids the authored form, and `route()`
# then walks: the row's named reroute first, then the next admissible `WHEN` row whose
# `params_problems` is empty for these params, and only when no row fits the counted hole.
# Negative routing per content type and `avoid_for` per form both collapse to these rows,
# because a free-text "avoid for X" gates nothing until X is a predicate.
#
# A predicate takes (form, params, ctx) and returns True when the row FIRES. `ctx` is what
# the build knows and the entry does not: `prev_form`, the drawn form of the preceding
# atom in the deck (None at a section head), and `atom_text`, the atom's own words.

# A standalone figure the slide states: not a digit glued into a word (Model3), a
# path (.cache2) or a date part (2025-07-31). The bar drawer's `magnitude` is looser on
# purpose -- there the value field IS the number; here a sentence is being classified.
QUANTITY = re.compile(r"(?<![\w.,/-])-?\d+(?:[.,]\d+)?(?![\w.,/-])")


def quantities(params: dict) -> list[str]:
    """Every standalone number token in the params' strings, depth-first."""
    out: list[str] = []
    stack = [params]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            out.extend(QUANTITY.findall(v))
        elif isinstance(v, dict):
            stack.extend(reversed(list(v.values())))
        elif isinstance(v, list):
            stack.extend(reversed(v))
    return out


# Forms allowed to carry a quantity without being rerouted to bars. Everything else that
# states a figure is an OVERRIDE case: the room cannot rank a number
# drawn as prose, so it goes to `ranked_bars` -- and if the bar drawer cannot consume the
# params, it walks on to another quantity form that can, else becomes a counted hole naming
# the reroute; never a quiet return to the prose.
QUANTITY_KEEP: tuple[str, ...] = (
    "big_stat",
    "ranked_bars",
    "steps_rail",
    "session_lines",
    "timeline",
    "budget_gauge",
)
assert set(QUANTITY_KEEP) <= set(DRAWABLE), "QUANTITY_KEEP names a form with no drawer"


def same_form_as_prev(form: str, params: dict, ctx: dict) -> bool:
    return ctx.get("prev_form") == form


def quantity_bearing(form: str, params: dict, ctx: dict) -> bool:
    return form not in QUANTITY_KEEP and bool(quantities(params))


# ---- content-integrity rows: a picture must not assert a figure the atom never states ----
#
# Forms whose drawing IS a magnitude: a hero figure, bar lengths, a gauge fill. Authored onto
# an atom that states no figure at all, they force the authoring turn to invent one -- so the
# row below refuses them per ATOM (`magnitude()` already refuses per bar row). The atom's
# figures are counted in words as well as digits, because hero values are often written
# as phrases ("around sixty lines", "about a fifth"); "one" is left out of the words -- it is
# a determiner in nearly every atom and would make the guard unable to fire.
QUANTIFIED: tuple[str, ...] = ("big_stat", "ranked_bars", "budget_gauge")
assert set(QUANTIFIED) <= set(QUANTITY_KEEP), (
    "a QUANTIFIED form must be allowed a figure"
)

NUMBER_WORDS = re.compile(
    r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|"
    r"dozen|half|third(?!-party)|quarter|fifth|tenth)s?\b",
    re.IGNORECASE,
)

# The digit each cardinal number word stands for; fractions (half, third, ...) have no digit form
# and are matched on the word alone. A source check may accept the word OR its digit.
WORD_DIGIT: dict[str, str] = {
    "zero": "0",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "twenty": "20",
    "thirty": "30",
    "forty": "40",
    "fifty": "50",
    "sixty": "60",
    "seventy": "70",
    "eighty": "80",
    "ninety": "90",
    "hundred": "100",
    "thousand": "1000",
    "dozen": "12",
}


def states_figure(text: str) -> bool:
    """True when the text carries a quantity, as a digit token or a number word."""
    return bool(QUANTITY.search(text)) or bool(NUMBER_WORDS.search(text))


# The unknown mark. A value the atom marks as never measured is authored as this one-character
# token -- in ANY value field of a visuals entry -- and drawn as such: render.py routes it
# through the `ghost` (dashed) primitive, never a guessed figure. A content check should
# admit it in any field, and refuse any other value in a
# FIGURE_FIELD where the atom says "not measured"; `params_problems` accepts it as a non-empty
# scalar. Not `null` (that is params_problems' absent) and no separate unknown list. Which
# param carries the figure, for the stand-in refusal:
UNKNOWN = "?"
FIGURE_FIELD: dict[str, str] = {"big_stat": "value", "budget_gauge": "limit"}
assert set(FIGURE_FIELD) <= set(QUANTIFIED), "FIGURE_FIELD names a non-quantified form"
UNKNOWN_MARK = re.compile(
    r"\b(?:not measured|unmeasured|never (?:counted|measured)|not counted|uncounted|"
    r"no figure|remains unknown|unknown (?:count|figure|number|size|total))\b",
    re.IGNORECASE,
)


# ---- delivery refusal: template and internal text never ships ----
# Default copy a scaffold leaves behind, and a preview that is not the real thing: one list
# serves both. This is the NAMED, positive refusal: the ledger says which phrase
# leaked, so the fix is obvious. Matched case-folded on word boundaries -- `todos` and
# `placeholders` are prose, `TODO` and `placeholder` are scaffold.
DEFAULT_COPY: tuple[str, ...] = (
    "lorem ipsum",
    "click to add title",
    "click to add text",
    "click to edit",
    "your text here",
    "title goes here",
    "text goes here",
    "sample text",
    "placeholder",
    "coming soon",
    "tbd",
    "todo",
    "fixme",
    "xxx",
)


def leaks(texts) -> list[tuple[str, str]]:
    """(phrase, text) for every DEFAULT_COPY phrase found in any of the texts, in order."""
    found = []
    for t in texts:
        if not isinstance(t, str):
            continue
        for phrase in DEFAULT_COPY:
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", t, re.IGNORECASE):
                found.append((phrase, t))
    return found


def machine_notes(slide: dict, pattern: re.Pattern) -> list[str]:
    """One problem line per note on this slide that `pattern` matches, named by stem or kind."""
    who = slide.get("stem") or slide["kind"]
    return [
        f"machine line in notes: {who}: {n.strip()}"
        for n in slide.get("notes") or []
        if pattern.match(n.strip())
    ]


def qualitative_atom(form: str, params: dict, ctx: dict) -> bool:
    """Fires when a quantified form sits on an atom whose text states no figure at all.

    Only when the build supplied the atom text (`ctx["atom_text"]`): a route call without it
    (unit tests, sample decks) cannot judge the atom and must not fire on its absence.
    """
    text = ctx.get("atom_text")
    if form not in QUANTIFIED or text is None or states_figure(text):
        return False
    # An atom that says the figure was never measured states no figure either -- but its
    # honest quantified drawing is the unknown mark; walking it
    # off the form here would make the dash unreachable.
    return not UNKNOWN_MARK.search(text)


# The relationship each form's GEOMETRY asserts, whatever its labels say: a rail or an axis
# reads as a sequence, a fan or a stack as a parent governing children, a matrix or a pair
# of boxes as members with no order among them. An atom whose entry declares its own
# relation (`"topology"` on the visuals entry -- authored per entry, never inferred from
# prose, never in atom frontmatter) is refused a form that contradicts it: an ordered atom
# drawn unordered asserts less than the atom states, a flat one drawn as a rail invents a
# sequence.
TOPOLOGIES: tuple[str, ...] = ("ordered", "parent-child", "flat")
TOPOLOGY: dict[str, str] = {
    "big_stat": "flat",
    "callout": "flat",
    "ranked_bars": "ordered",
    "steps_rail": "ordered",
    "fan": "parent-child",
    "loop_split": "ordered",
    "two_paths": "parent-child",
    "flow_verdict": "ordered",
    "state_rows": "flat",
    # before -> after: the ghost "before" column precedes the solid "after"
    "reframe_map": "ordered",
    "comparison_matrix": "flat",
    "venn": "flat",
    "hierarchical_layers": "parent-child",
    "self_locate_ladder": "ordered",
    "tree_branching": "parent-child",
    "looks_like_is": "flat",
    "timeline": "ordered",
    "budget_gauge": "flat",
    "session_lines": "ordered",
}
assert set(TOPOLOGY) == set(DRAWABLE), (
    f"TOPOLOGY and DRAWABLE disagree: {set(TOPOLOGY) ^ set(DRAWABLE)}"
)
assert set(TOPOLOGY.values()) <= set(TOPOLOGIES), "TOPOLOGY names an unknown relation"


def topology_mismatch(form: str, params: dict, ctx: dict) -> bool:
    """Fires when the entry declares a relation the form's geometry contradicts.

    Only on a declared topology (`ctx["topology"]`, the entry's own key): an undeclared
    entry is unchecked and reported as such by the ledger, never refused on its silence.
    """
    declared = ctx.get("topology")
    return declared is not None and declared != TOPOLOGY[form]


PREDICATES = {
    "same_form_as_prev": same_form_as_prev,
    "quantity_bearing": quantity_bearing,
    "qualitative_atom": qualitative_atom,
    "topology_mismatch": topology_mismatch,
}

# The reroute named by a row when the next admissible WHEN row should decide instead.
NEXT_ROW = "-"

# form -> ((predicate, reroute), ...). The "*" key holds the deck-level rows every form
# carries; a form's own rows are evaluated first.
FORBID: dict[str, tuple[tuple[str, str], ...]] = {
    "*": (
        ("same_form_as_prev", "-"),
        ("quantity_bearing", "ranked_bars"),
        ("topology_mismatch", "-"),
    ),
    "big_stat": (("qualitative_atom", "-"),),
    "ranked_bars": (("qualitative_atom", "-"),),
    "budget_gauge": (("qualitative_atom", "-"),),
}
assert set(FORBID) <= set(DRAWABLE) | {"*"}, "FORBID names a form with no drawer"
for _rows in FORBID.values():
    for _pred, _to in _rows:
        assert _pred in PREDICATES, f"FORBID predicate {_pred!r} is not implemented"
        assert _to == NEXT_ROW or _to in DRAWABLE, (
            f"FORBID reroutes to undrawable {_to!r}"
        )


# Fixed-cell geometry: a drawer that lays a list into cells at hard positions, so a count off
# by one is neither refused (REQUIRES holds the minimum, the caps hold the maximum) nor
# drawn -- the extra item is silently dropped, the picture asserting a shorter chain than the
# atom states. Each row names the exact count AND the form the entry goes to instead, so a
# mismatch reroutes by name rather than degrading in silence. Evaluated inside `route()`,
# after `params_problems` and before FORBID; the measured bounds stay spec A's.
# form -> (param_key, exact_n, reroute_form)
CARDINALITY_EXACT: dict[str, tuple[str, int, str]] = {
    # two link cells wedged between the source and the tag (render.py d_two_paths reads
    # top_chain[0] and [1] only); a longer chain is an ordered procedure, the rail's shape
    "two_paths": ("top_chain", 2, "steps_rail"),
}
assert set(CARDINALITY_EXACT) <= set(DRAWABLE), (
    "CARDINALITY_EXACT names a form with no drawer"
)
for _f, (_key, _n, _to) in CARDINALITY_EXACT.items():
    assert _key in REQUIRES[_f], (
        f"CARDINALITY_EXACT {_f}.{_key} is not a required param"
    )
    assert _to in DRAWABLE and _to != _f, f"CARDINALITY_EXACT reroutes {_f} to {_to!r}"
    assert (REQUIRES[_f][_key] or 0) <= _n, (
        f"CARDINALITY_EXACT {_f}.{_key} below its minimum"
    )


def off_count(form: str, params: dict) -> tuple[str, str] | None:
    """(why, reroute) when a fixed-cell form's list is not exactly its cell count, else None."""
    row = CARDINALITY_EXACT.get(form)
    if row is None:
        return None
    key, n, to = row
    got = params.get(key)
    if not isinstance(got, list) or len(got) == n:
        return None  # a non-list is params_problems' refusal, not a count
    return f"param {key!r} has {len(got)}; {form} draws exactly {n}", to


def forbids(form: str) -> tuple[tuple[str, str], ...]:
    """The FORBID rows live for a form: its own first, then the deck-level ones."""
    return FORBID.get(form, ()) + FORBID.get("*", ())


def route(
    form: str, params: dict, ctx: dict | None = None
) -> tuple[str | None, list[str]]:
    """Walk the authored form to the form that will be drawn, or to None (a hole).

    The trail names every hop and, on a hole, why the last one was refused, so the ledger
    can count reroutes and a reader can see the path. Bounded: no form is visited twice.
    """
    ctx = ctx or {}
    trail: list[str] = []
    tried: set[str] = set()
    cur: str | None = form
    while cur is not None:
        tried.add(cur)
        shape = (
            params_problems(cur, params, check_unread=False)
            if cur in DRAWABLE
            else [f"form {cur!r} has no drawer"]
        )
        exact = None if shape else off_count(cur, params)
        live = (
            []
            if shape or exact
            else [(p, to) for p, to in forbids(cur) if PREDICATES[p](cur, params, ctx)]
        )
        if not shape and not exact and not live:
            return cur, trail
        if shape:
            why, named = "; ".join(shape), []
        elif exact:
            why, named = exact[0], [exact[1]]
        else:
            why = "forbid " + ", ".join(p for p, _ in live)
            named = [to for _, to in live if to != NEXT_ROW]
        nxt = next(
            (
                f
                for f in named + [f for f, _, _ in catalog()]
                if f not in tried and not params_problems(f, params, check_unread=False)
            ),
            None,
        )
        trail.append(f"{cur} ({why}) -> {nxt or 'hole'}")
        cur = nxt
    return None, trail
