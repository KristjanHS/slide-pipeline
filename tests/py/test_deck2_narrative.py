"""narrative.py's refusals over the sample-root brief against an inline index built from its own
cited ids, `diff` naming changed fields / key-line indices, and numeric `latest`. Stdlib only."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.append(str(ROOT / "scripts/deck2"))  # scripts/deck keeps precedence

import content_root  # noqa: E402
import narrative  # noqa: E402

FIXTURE = content_root.ROOT / "content/deck/narrative/brief-v1.json"
SCRIPT = ROOT / "scripts/deck2/narrative.py"
# hard-coded, never read from the module: dropping a key there must red a test here
TOP_KEYS = (
    "version", "created", "parent", "answers_log", "audience", "audience_outcome", "style",
    "enduring_understandings", "big_idea", "core_message", "scqa", "spine", "key_lines",
    "sparkline", "counter_evidence", "interactions", "ending", "call_to_action", "excluded",
    "success_checklist",
)  # fmt: skip
AUDIENCE_KEYS = ("who", "now", "after", "resistance")
KEY_LINE_KEYS = ("message", "evidence", "failure_ref", "audience_move")
HEATH_KEYS = ("simple", "unexpected", "concrete", "credible", "emotional", "story")


def valid() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def inline_index(brief: dict) -> list[dict]:
    """One row per id the fixture cites, each ref a `context:` id (resolves hermetically)."""
    ids = [e for k in brief["key_lines"] for e in k["evidence"]]
    ids += [k["failure_ref"] for k in brief["key_lines"] if k["failure_ref"]]
    ids += brief["counter_evidence"]
    return [
        {"id": i, "label": "inline row", "kind": "claim", "ref": "context:storyline"}
        for i in dict.fromkeys(ids)
    ]


INDEX = inline_index(valid())
SPEAKER_CITED = ("why_back", "stake", "why_here")


def speaker() -> dict:
    cited = {"text": "a line", "evidence": [INDEX[0]["id"]]}
    return {"role": "Team lead", "field": None} | {
        k: dict(cited) for k in SPEAKER_CITED
    }


def run(*args: str, cwd=ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=cwd
    )


class Constants(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(narrative.BIG_IDEA_MAX, 15)
        self.assertEqual(narrative.MESSAGE_MIN_WORDS, 6)
        self.assertEqual(narrative.KEY_LINES, (3, 5))
        self.assertEqual(narrative.HEATH_KEYS, HEATH_KEYS)


class Problems(unittest.TestCase):
    def test_fixture_valid_inline_index(self):
        self.assertEqual(narrative.problems(valid(), INDEX), [])

    def red(self, mutate, fragment, index=INDEX, **resolve_kw):
        b = copy.deepcopy(valid())
        mutate(b)
        problems = narrative.problems(b, index, **resolve_kw)
        self.assertTrue(any(fragment in x for x in problems), (fragment, problems))

    def test_missing_required_key(self):
        for key in TOP_KEYS:
            with self.subTest(key=key):
                self.red(lambda b, k=key: b.pop(k), f"missing required key: {key}")

    def test_missing_audience_key(self):
        for key in AUDIENCE_KEYS:
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["audience"].pop(k), f"audience.{key}: missing"
                )

    def test_missing_key_line_key(self):
        for key in KEY_LINE_KEYS:
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["key_lines"][0].pop(k),
                    f"key_line[0]: missing {key}",
                )

    def test_missing_fold_keys(self):
        self.red(lambda b: b["audience"].pop("resistance"), "audience.resistance")
        self.red(lambda b: b.update(audience_outcome=""), "audience_outcome: empty")
        self.red(lambda b: b["scqa"].pop("answer"), "scqa: missing answer")
        self.red(lambda b: b["spine"].pop("moral"), "spine: missing moral")

    def test_big_idea_over_15_words(self):
        self.red(
            lambda b: b.update(big_idea=" ".join(["word"] * 16)),
            "big_idea: 16 words, over 15",
        )

    def test_big_idea_not_a_nonempty_string(self):
        self.red(lambda b: b.update(big_idea=""), "big_idea: empty or not a string")
        self.red(
            lambda b: b.update(big_idea=["a list"]), "big_idea: empty or not a string"
        )

    def test_big_idea_15_words_passes(self):
        b = valid()
        b["big_idea"] = " ".join(["word"] * 15)
        self.assertFalse([p for p in narrative.problems(b, INDEX) if "big_idea" in p])

    def test_core_message_empty_or_equal(self):
        self.red(lambda b: b.update(core_message=""), "core_message: empty")
        self.red(
            lambda b: b.update(core_message=b["big_idea"]),
            "core_message: equals big_idea",
        )

    def test_key_lines_count(self):
        self.red(lambda b: b["key_lines"].pop(), "key_lines: 2 outside 3-5")
        self.red(
            lambda b: b["key_lines"].extend([b["key_lines"][0]] * 3),
            "key_lines: 6 outside 3-5",
        )

    def test_key_line_empty_evidence(self):
        self.red(
            lambda b: b["key_lines"][0].update(evidence=[]), "key_line[0]: no evidence"
        )

    def test_key_line_evidence_not_a_list(self):
        self.red(
            lambda b: b["key_lines"][0].update(
                evidence=b["key_lines"][0]["evidence"][0]
            ),
            "key_line[0]: evidence not a list",
        )
        self.red(
            lambda b: b["key_lines"][0].update(evidence=[5]),
            "key_line[0].evidence[0]: 5 not an index id",
        )

    def test_key_line_message_under_6_words(self):
        self.red(
            lambda b: b["key_lines"][1].update(message="five words is not enough"),
            "key_line[1]: message under 6 words",
        )

    def test_key_line_no_audience_move(self):
        self.red(
            lambda b: b["key_lines"][2].update(audience_move=""),
            "key_line[2]: no audience_move",
        )
        self.red(
            lambda b: b["key_lines"][2].pop("audience_move"), "key_line[2]: missing"
        )

    def test_evidence_id_not_in_index(self):
        self.red(
            lambda b: b["key_lines"][0]["evidence"].append("nope"),
            "key_line[0].evidence[1]: 'nope' not in index",
        )

    def test_cited_row_ref_unresolved(self):
        index = copy.deepcopy(INDEX)
        index[0]["ref"] = "chapter:01-first-season#Nope"
        self.red(lambda b: None, f"key_line[0].evidence[0]: {index[0]['id']} → ", index)
        self.red(lambda b: None, "no ## heading 'Nope'", index)

    def test_cited_src_row_map_absent(self):
        index = copy.deepcopy(INDEX)
        index[0]["ref"] = "src:some-page"
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp) / "src-map.json"
            self.red(lambda b: None, "map absent", index, src_map=absent)

    def test_card_entry_is_pre_index(self):
        def card(b):
            b["key_lines"][1]["evidence"] = [
                {"card": "x:y", "section_id": "context:thesis"}
            ]
            b["counter_evidence"].append("nope")

        b = copy.deepcopy(valid())
        card(b)
        self.assertEqual(narrative.problems(b, INDEX), [narrative.PRE_INDEX])

    def test_failure_ref_not_in_index(self):
        self.red(
            lambda b: b["key_lines"][0].update(failure_ref="zz"),
            "key_line[0].failure_ref: 'zz' not in index",
        )

    def test_counter_evidence_not_in_index(self):
        self.red(
            lambda b: b["counter_evidence"].append("zz"),
            "counter_evidence[2]: 'zz' not in index",
        )
        self.red(
            lambda b: b.update(counter_evidence="fail-01-first-season"),
            "counter_evidence: not a list",
        )

    def test_answers_log_empty(self):
        self.red(lambda b: b.update(answers_log=[]), "answers_log: empty")

    def test_scqa_value_empty(self):
        for key in ("situation", "complication", "question", "answer"):
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["scqa"].update({k: ""}),
                    f"scqa.{key}: empty or not a string",
                )

    def test_style_outside_the_four(self):
        self.red(lambda b: b.update(style="sermon"), "style: 'sermon' not one of")
        for ok in ("explanation", "narration", "persuasion", "revelation"):
            b = valid()
            b["style"] = ok
            self.assertEqual(narrative.problems(b, INDEX), [], ok)

    def test_version_not_an_int(self):
        self.red(lambda b: b.update(version="1"), "version: '1' not an int")

    def test_answers_log_row_missing(self):
        for key in ("q", "chosen", "assumed"):
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["answers_log"][0].pop(k),
                    f"answers_log[0]: missing {key}",
                )
        self.red(
            lambda b: b["answers_log"][1].update(assumed="yes"),
            "answers_log[1]: assumed not a bool",
        )

    def test_success_checklist_missing_heath_key(self):
        for key in HEATH_KEYS:
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["success_checklist"].pop(k),
                    f"success_checklist: missing {key}",
                )

    def test_success_checklist_value_empty(self):
        for key in HEATH_KEYS:
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["success_checklist"].update({k: " "}),
                    f"success_checklist.{key}: empty or not a string",
                )

    def test_parent_names_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = valid()
            b["version"], b["parent"] = 100, "v99"
            b["speaker"] = speaker()
            bad = narrative.problems(b, INDEX, Path(tmp))
            self.assertTrue(any("parent: 'v99' names no brief" in x for x in bad), bad)
            (Path(tmp) / "brief-v99.json").write_text("{}", encoding="utf-8")
            self.assertEqual(narrative.problems(b, INDEX, Path(tmp)), [])
            b["parent"] = 99
            self.assertEqual(narrative.problems(b, INDEX, Path(tmp)), [])

    def test_parent_not_below_version_or_off_form(self):
        self.red(lambda b: b.update(parent="v1"), "parent: 'v1' not below version 1")
        self.red(
            lambda b: b.update(version=2, parent=3), "parent: 3 not below version 2"
        )
        self.red(
            lambda b: b.update(parent="brief-v0.json"),
            "parent: 'brief-v0.json' neither null, an int nor vN",
        )


class Speaker(unittest.TestCase):
    def v3(self) -> dict:
        b = valid()
        b["version"], b["parent"] = 3, None
        b["speaker"] = speaker()
        return b

    def red(self, mutate, fragment):
        b = self.v3()
        mutate(b)
        problems = narrative.problems(b, INDEX)
        self.assertTrue(any(fragment in x for x in problems), (fragment, problems))

    def test_v3_with_speaker_valid(self):
        self.assertEqual(narrative.problems(self.v3(), INDEX), [])
        b = self.v3()
        b["speaker"]["field"] = "software"
        self.assertEqual(narrative.problems(b, INDEX), [])

    def test_speaker_required_from_v3_only(self):
        self.red(lambda b: b.pop("speaker"), "missing required key: speaker")
        b = self.v3()
        b.pop("speaker")
        b["version"] = 2
        self.assertEqual(narrative.problems(b, INDEX), [])

    def test_speaker_key_missing(self):
        for key in ("role", "field", "why_back", "stake", "why_here"):
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["speaker"].pop(k), f"speaker: missing {key}"
                )

    def test_speaker_role_and_field_shape(self):
        self.red(lambda b: b["speaker"].update(role=" "), "speaker.role: empty")
        self.red(lambda b: b["speaker"].update(field=3), "speaker.field: not a string")
        self.red(lambda b: b.update(speaker="me"), "speaker: not an object")

    def test_speaker_cited_parts(self):
        for key in ("why_back", "stake", "why_here"):
            with self.subTest(key=key):
                self.red(
                    lambda b, k=key: b["speaker"][k].update(text=""),
                    f"speaker.{key}: no text",
                )
                self.red(
                    lambda b, k=key: b["speaker"].update({k: "bare"}),
                    f"speaker.{key}: no text",
                )
                self.red(
                    lambda b, k=key: b["speaker"][k].update(evidence=[]),
                    f"speaker.{key}: no evidence",
                )
                self.red(
                    lambda b, k=key: b["speaker"][k]["evidence"].append("nope"),
                    f"speaker.{key}.evidence[1]: 'nope' not in index",
                )


class Diff(unittest.TestCase):
    def test_unchanged_is_empty(self):
        self.assertEqual(narrative.diff(valid(), valid()), [])

    def test_key_line_message_change_names_index(self):
        b = valid()
        b["key_lines"][1]["message"] = "A different message with six words here."
        self.assertEqual(narrative.diff(valid(), b), ["key_line[1]: message"])

    def test_top_level_and_added_removed(self):
        b = valid()
        b["big_idea"] = "Another idea."
        b["key_lines"].append(b["key_lines"][0])
        self.assertEqual(
            narrative.diff(valid(), b), ["field: big_idea", "key_line[3]: added"]
        )
        self.assertEqual(
            narrative.diff(b, valid()), ["field: big_idea", "key_line[3]: removed"]
        )

    OUTLINE = {
        "brief_version": 1,
        "slides": [
            {"id": "open-01", "key_line": 1},
            {"id": "plot-1-01", "key_line": 0},
            {"id": "plot-2-03", "key_line": 1},
        ],
    }

    def test_diff_names_outline_ids(self):
        b = valid()
        b["key_lines"][1]["message"] = "A different message with six words here."
        b["key_lines"][2]["message"] = "Another different message with six words."
        self.assertEqual(
            narrative.diff(valid(), b, self.OUTLINE),
            [
                "key_line[1]: message · slides open-01 plot-2-03",
                "key_line[2]: message · slides none",
            ],
        )

    def test_diff_removed_names_ids(self):
        b = valid()
        b["key_lines"].append(copy.deepcopy(b["key_lines"][0]))
        self.assertEqual(
            narrative.diff(
                b, valid(), {**self.OUTLINE, "slides": [{"id": "qa-01", "key_line": 3}]}
            ),
            ["key_line[3]: removed · slides qa-01"],
        )
        self.assertEqual(
            narrative.diff(valid(), b, self.OUTLINE), ["key_line[3]: added"]
        )

    def test_diff_notes_version_mismatch(self):
        got = narrative.diff(valid(), valid(), {**self.OUTLINE, "brief_version": 2})
        self.assertEqual(got, ["note: outline keyed to brief_version 2, not v1"])


class Latest(unittest.TestCase):
    def test_numeric_not_lexical(self):
        with tempfile.TemporaryDirectory() as tmp:
            for n in (1, 3, 10):
                (Path(tmp) / f"brief-v{n}.json").write_text("{}", encoding="utf-8")
            (Path(tmp) / "index.json").write_text("[]", encoding="utf-8")
            self.assertEqual(narrative.latest(Path(tmp)), "brief-v10.json")
            self.assertEqual(run("latest", tmp).stdout.strip(), "brief-v10.json")

    def test_empty_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(narrative.latest(Path(tmp)), "none")


class Cli(unittest.TestCase):
    def test_validate_ok_and_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = Path(tmp) / "index.json"
            index.write_text(json.dumps(INDEX), encoding="utf-8")
            ok = run("validate", str(FIXTURE), "--index", str(index))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            b = valid()
            b["key_lines"][0]["evidence"] = []
            b["big_idea"] = " ".join(["w"] * 16)
            bad = Path(tmp) / "brief-v1.json"
            bad.write_text(json.dumps(b), encoding="utf-8")
            res = run("validate", str(bad), "--index", str(index))
            self.assertEqual(res.returncode, 1)
            lines = res.stdout.strip().splitlines()
            self.assertEqual(len(lines), 2, lines)
            self.assertTrue(any("no evidence" in x for x in lines), lines)
            gone = run(
                "validate", str(FIXTURE), "--index", str(Path(tmp) / "absent.json")
            )
            self.assertEqual(gone.returncode, 1)
            self.assertIn("index absent", gone.stdout)

    def outline(self, tmp: str) -> str:
        p = Path(tmp) / "outline.json"
        slides = [{"id": "open-01", "key_line": 0}, {"id": "plot-1-02", "key_line": 1}]
        p.write_text(
            json.dumps({"brief_version": 1, "slides": slides}), encoding="utf-8"
        )
        return str(p)

    def test_diff_unchanged_prints_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = run(
                "diff", str(FIXTURE), str(FIXTURE), "--outline", self.outline(tmp)
            )
        self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_diff_outline_absent_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            gone = Path(tmp) / "absent.json"
            res = run("diff", str(FIXTURE), str(FIXTURE), "--outline", str(gone))
        self.assertEqual(res.returncode, 1)
        self.assertIn(f"error: no outline at {gone}", res.stderr)

    def test_diff_prints_changed_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = valid()
            b["key_lines"][1]["message"] = "A different message with six words here."
            p = Path(tmp) / "brief-v2.json"
            p.write_text(json.dumps(b), encoding="utf-8")
            res = run("diff", str(FIXTURE), str(p), "--outline", self.outline(tmp))
            self.assertEqual(
                res.stdout.strip(), "key_line[1]: message · slides plot-1-02"
            )


if __name__ == "__main__":
    unittest.main()
