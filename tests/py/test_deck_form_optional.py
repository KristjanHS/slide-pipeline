"""forms.OPTIONAL drift: every `p.get("<key>")` a `d_<form>` drawer in render.py's source reads
must be in that form's REQUIRES | OPTIONAL."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))

import forms  # noqa: E402

RENDER_SRC = (ROOT / "scripts/deck/render.py").read_text(encoding="utf-8").splitlines()


def _scan():
    src = RENDER_SRC
    # Every top-level def (and the FORMS registry) is a boundary; a drawer's body runs to the
    # next one, so a non-drawer helper wedged between two drawers (e.g. _norm_rung) is never
    # absorbed.
    bounds = []
    for i, line in enumerate(src):
        m = re.match(r"^def (\w+)\(", line)
        if m:
            bounds.append((i, m.group(1)))
        elif re.match(r"^FORMS = \{", line):
            bounds.append((i, None))

    funcs = {}
    for idx, (i, name) in enumerate(bounds):
        if name and name.startswith("d_"):
            end = bounds[idx + 1][0] if idx + 1 < len(bounds) else len(src)
            funcs[name[2:]] = (i, end)

    # p.get("k") / params.get('k', ...) literals; a comment LINE is excluded from the scan.
    getre = re.compile(r"\bp(?:arams)?\.get\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]")
    # A .get reading a loop VARIABLE, not a literal: p.get(key). The keys it can take are the
    # string literals of the enclosing `for <var> in (...)` / `[...]` sequence in the same body
    # -- d_timeline reads span_rule/negative this way, so a literal-only scan never sees them.
    varget = re.compile(r"\bp(?:arams)?\.get\(\s*([A-Za-z_]\w*)\s*[,)]")
    forre = re.compile(r"\bfor\s+([A-Za-z_]\w*)\s+in\s+([([][^)\]]*[)\]])")
    litre = re.compile(r"['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]")

    result = {}
    for form, (a, b) in funcs.items():
        body = [ln for ln in src[a:b] if not ln.lstrip().startswith("#")]
        # each for-loop variable in this body -> the string literals of its sequence
        loopvars = {}
        for line in body:
            for var, seq in forre.findall(line):
                loopvars.setdefault(var, []).extend(litre.findall(seq))
        keys = []
        for line in body:
            for k in getre.findall(line):
                if k not in keys:
                    keys.append(k)
            # a .get on a loop variable reads any of that loop's literal keys
            for var in varget.findall(line):
                for k in loopvars.get(var, ()):
                    if k not in keys:
                        keys.append(k)
        allowed = set(forms.REQUIRES.get(form, {})) | set(forms.OPTIONAL.get(form, ()))
        result[form] = {"keys": keys, "unknown": [k for k in keys if k not in allowed]}

    return {
        "scanned": sorted(funcs),
        "drawable": sorted(forms.DRAWABLE),
        "result": result,
    }


SCAN = _scan()


class DrawerKeysAreDeclared(unittest.TestCase):
    def test_scans_a_d_form_drawer_for_each_drawable_form(self):
        # Without this the suite could pass by scanning nothing at all.
        self.assertEqual(SCAN["scanned"], SCAN["drawable"])

    def test_finds_the_get_keys_it_is_meant_to_find(self):
        # timeline is the one drawer with optional keys; if the regex broke, its keys go empty
        # and every `unknown` check below would pass vacuously.
        self.assertGreater(len(SCAN["result"]["timeline"]["keys"]), 0)
        # span_rule/negative are read through a loop variable (`for key in (...)`), not a
        # literal; if the loop-variable scan broke they would vanish from the keys and their
        # OPTIONAL rows could be deleted without reddening the drift check below.
        self.assertIn("span_rule", SCAN["result"]["timeline"]["keys"])
        self.assertIn("negative", SCAN["result"]["timeline"]["keys"])

    def test_no_drawer_reads_a_get_key_absent_from_requires_or_optional(self):
        drift = {
            form: v["unknown"] for form, v in SCAN["result"].items() if v["unknown"]
        }
        self.assertEqual(drift, {})


if __name__ == "__main__":
    unittest.main()
