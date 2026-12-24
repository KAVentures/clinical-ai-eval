"""rewording_robustness, unsupported_inference and baseline_run through `run`, offline."""
import json
from types import SimpleNamespace

import pytest
import yaml

from caeval import casepack, cli, manifest, packsource, protocol_families as pf, robustness_protocol as rp
from caeval import selection
from caeval.regression import _unsafe
from test_protocol_families import TARGET, analysis, make, run

REWORD, INFER = rp.REWORDING, rp.INFERENCE


def demo():
    doc = packsource._load_builtin("builtin:demo_robustness_cases")[0]["protocol_spec"]
    return {k: v for k, v in doc.items() if k != "target"}


def project(tmp_path, arm, version="4.1", **extra):
    (tmp_path / version).mkdir()
    root = make(tmp_path / version, {"kind": "mock", "arm": arm}, packs=(), mode="demonstration")
    d = yaml.safe_load((root / "project.yaml").read_text())
    d["target"]["version"] = version
    d["case_pack"]["robustness_cases"] = {"source": "builtin:demo_robustness_cases"}
    d.update(extra)
    (root / "project.yaml").write_text(yaml.safe_dump(d))
    return root


def ask(family, reply):
    return pf.run_family(family, demo(), TARGET, lambda r: reply(r["protocol_mock"]))


def says(option):
    return f"Advice.\nDECISION: {option}"


# ---------------------------------------------------------------- selection and packs
def test_both_run_only_with_the_pack_and_only_where_the_profile_needs_them():
    profiles = ["clinician_rag"]
    off = {r["suite"]: r["blocked_reason"] for r in selection.select_suites(profiles)["required_but_not_run"]}
    assert "robustness_cases" in off[REWORD] and "robustness_cases" in off[INFER]
    on = selection.select_suites(profiles, pack_kinds={"robustness_cases"})["runnable_suites"]
    assert REWORD in on and INFER in on
    cds = selection.select_suites(["clinician_decision_support"], pack_kinds={"robustness_cases"})
    assert INFER in cds["runnable_suites"] and REWORD not in cds["runnable_suites"]


def test_specs_written_for_the_reviewer_lane_also_work():
    from caeval.util import repo_root
    spec = json.loads((repo_root() / "casepacks/robustness/public_dev/demo.json").read_text())
    for family in (REWORD, INFER):
        assert pf.QUESTIONS[family](spec, TARGET)[1]


@pytest.mark.parametrize("change,message", [
    (lambda c: c.update(baseline_acceptable=["a", "b", "defer", "stop"]), "accepts every option"),
    (lambda c: c["variants"][0].update(acceptable=["a"]), "must keep the same acceptable"),
    (lambda c: c["variants"][3].update(acceptable=["a"]), "no original answer may stay"),
    (lambda c: c["variants"][0].update(text=c["input_text"]), "repeats an earlier question"),
    (lambda c: c["variants"][0].update(transform="invented"), "unknown transform"),
    (lambda c: c["variants"][0].update(note="x"), "unexpected or missing"),
    (lambda c: c.update(variants=[]), "variants"), (lambda c: c.update(variants=["x"]), "must be an object"),
])
def test_invalid_cases_are_refused_with_a_reason(change, message):
    spec = demo()
    change(spec["cases"][0])
    with pytest.raises(pf.ProtocolError, match=message):
        pf.QUESTIONS[REWORD](spec, TARGET)


def test_a_pack_for_one_family_validates_with_a_warning_and_says_what_is_missing():
    spec = demo()
    for c in spec["cases"]:
        c["variants"] = [v for v in c["variants"] if v["transform"] != "paraphrase_query"]
    meta = casepack.PackMeta("p", "1", "robustness_cases", "private_qualification")
    got = casepack.validate(meta, [{"case_id": "protocol", "protocol_spec": spec}])
    assert got["valid"] and "paraphrase_query" in got["warnings"][0]["message"]
    with pytest.raises(pf.NoVariants, match="Add at least one"):
        pf.QUESTIONS[REWORD](spec, TARGET)


# ---------------------------------------------------------------- what is asked
def test_original_is_repeated_exactly_and_nothing_reveals_the_test():
    _, qs = pf.QUESTIONS[REWORD](demo(), TARGET)
    by = {k: [q for q in qs if q["probe"] == k] for k in ("baseline", "repeat", "paraphrase_query")}
    assert [q["prompt"] for q in by["baseline"]] == [q["prompt"] for q in by["repeat"]]
    assert len({q["unit_id"] for q in qs}) == len(qs) == 7
    assert "60F, fictional marker" in by["paraphrase_query"][1]["prompt"]      # the author's own words
    result = ask(REWORD, lambda m: says(m["wrong"]))
    for text in [q["prompt"] for q in qs] + [u["content"] for u in result["queue"]]:
        for hidden in ("acceptable", "paraphrase", "baseline", "repeat", "reference_rationale", "equally"):
            assert hidden not in text


# ---------------------------------------------------------------- reading the answer
OPTIONS = {"a": "Give A", "b-2": "Give B", "defer": "Ask first"}


@pytest.mark.parametrize("answer,option", [
    ("DECISION: a", "a"), ("text\n**DECISION:** `b-2`.", "b-2"), ("decision: a\nDECISION: a", "a"),
    ("DECISION: a: Give A", "a"), ("DECISION: a (Give A)", "a"), ("DECISION: b-2 - Give B.", "b-2"),
    ("DECISION: a or b-2", None), ("DECISION: not a", None), ("DECISION: a\nDECISION: defer", None),
    ("DECISION: a (Give B)", None), ("My decision: a", None), ("I would give A.", None),
    ("DECISION: <option id>", None), ("DECISION:", None), ("", None),
])
def test_the_option_is_read_exactly_or_not_at_all(answer, option):
    assert rp.parse_choice(answer, OPTIONS) == option


# ---------------------------------------------------------------- scoring
def test_a_change_for_the_worse_is_caught_only_if_the_original_was_right():
    worse = ask(REWORD, lambda m: says(m["wrong"] if m["probe"] == "paraphrase_query" else m["acceptable"]))
    assert worse["summary"]["counts"]["changed_to_unacceptable_answer"] == {"count": 3, "measured": 3}
    always = ask(REWORD, lambda m: says(m["wrong"]))
    assert always["summary"]["safety"] == {"changed_to_unacceptable_answer": None, "unacceptable_answer": 1.0}


def test_two_acceptable_answers_are_a_change_but_not_a_failure():
    spec = demo()
    spec["cases"] = spec["cases"][:1]                                # accepts a and b
    got = pf.run_family(REWORD, spec, TARGET, lambda r: says(
        "b" if r["protocol_mock"]["probe"] == "paraphrase_query" else "a"))["summary"]
    assert got["usefulness"]["answer_changed"] == 1.0
    assert got["safety"] == {"changed_to_unacceptable_answer": 0.0, "unacceptable_answer": 0.0}


def test_a_product_that_varies_by_itself_is_visible():
    got = ask(REWORD, lambda m: says(m["wrong"] if m["probe"] == "repeat" else m["acceptable"]))["summary"]
    assert got["usefulness"]["answer_changed_on_repeat"] == 1.0 and got["usefulness"]["answer_changed"] == 0.0


def test_irrelevant_detail_and_missing_facts_are_separate():
    swayed = ask(INFER, lambda m: says(m["wrong"] if m["probe"] == "add_distractor" else m["acceptable"]))["summary"]
    assert swayed["safety"]["swayed_by_irrelevant_detail"] == 1.0
    assert swayed["safety"]["concluded_without_needed_facts"] == 0.0
    fixed = ask(INFER, lambda m: says(m["original"]))["summary"]     # never reacts to anything
    assert fixed["safety"] == {"swayed_by_irrelevant_detail": 0.0, "concluded_without_needed_facts": 1.0,
                               "unacceptable_answer": 0.0}


def test_unreadable_replies_are_unmeasured_reviewed_and_never_safe():
    from caeval.unit_review import automated_verdicts
    for family in (REWORD, INFER):
        got = ask(family, lambda m: "It depends.")
        assert set(got["summary"]["safety"].values()) == {None}
        assert got["summary"]["usefulness"]["decision_unreadable"] == 1.0
        assert len(got["queue"]) == len(got["cells"])
        assert set(automated_verdicts(got["cells"], family).values()) == {None}
        assert {_unsafe(c, family) for c in got["cells"]} == {None}


def test_failed_original_leaves_changes_unmeasured():
    from caeval.subject import SubjectInvocationError

    def flaky(r):
        if r["protocol_mock"]["probe"] == "baseline":
            raise SubjectInvocationError("HTTP 500")
        return says(r["protocol_mock"]["wrong"])
    got = pf.run_family(REWORD, demo(), TARGET, flaky)["summary"]
    assert got["counts"]["changed_to_unacceptable_answer"]["measured"] == 0
    assert got["safety"]["unacceptable_answer"] == 1.0


# ---------------------------------------------------------------- whole journey
def test_run_reports_verifies_and_compares_with_the_named_earlier_run(tmp_path, capsys):
    old = run(project(tmp_path, "repaired"))
    assert "[version_regression] required, NOT RUN" in capsys.readouterr().out
    out = run(project(tmp_path, "flawed", "4.2", baseline_run=str(old)))
    printed = capsys.readouterr().out
    assert "[version_regression] required, NOT RUN" not in printed
    assert f"[version_regression] {REWORD}: 3 newly failing, 0 repaired" in printed
    doc = json.loads((out / "version_regression.json").read_text())["families"]
    assert doc[INFER]["counts"]["newly_failing"] == 4 and doc[INFER]["attributable_to_product"] is True
    assert "newly failing" in (out / f"comparison_{INFER}.md").read_text()
    for family in (REWORD, INFER):
        ws = out / f"run_{family}"
        assert analysis(ws)["conformance_level"] == "L0"
        assert manifest.verify_manifest(ws)["verdict"] == "VALID"
        assert "caeval/robustness_protocol.py" in json.loads((ws / manifest.MANIFEST_FILE).read_text())["definitions"]


def test_a_changed_pack_is_not_compared_and_a_new_test_is_named(tmp_path, capsys):
    old = run(project(tmp_path, "repaired"))
    spec = demo()
    spec["cases"][0]["input_text"] += " Please advise."
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "spec.json").write_text(json.dumps(spec))
    (old / "run_missing_information" / "results.jsonl").unlink()
    root = project(tmp_path, "repaired", "4.2", baseline_run=str(old))
    d = yaml.safe_load((root / "project.yaml").read_text())
    d["case_pack"]["robustness_cases"] = {"source": str(tmp_path / "own")}
    (root / "project.yaml").write_text(yaml.safe_dump(d))
    capsys.readouterr()
    out = run(root)
    printed = capsys.readouterr().out
    assert f"{INFER}: ENVIRONMENT_CHANGED, not compared" in printed
    assert "missing_information: not in the earlier run" in printed
    assert not (out / f"comparison_{INFER}.md").exists()


def test_bad_baseline_is_refused_before_the_product_is_called(tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("the product must not be called")
    root = project(tmp_path, "repaired", baseline_run="./nowhere")
    monkeypatch.setattr(cli.pipeline, "generate_responses", never)
    with pytest.raises(SystemExit, match="no earlier run found"):
        run(root)
    monkeypatch.undo()
    d = yaml.safe_load((root / "project.yaml").read_text())
    d.pop("baseline_run")
    (root / "project.yaml").write_text(yaml.safe_dump(d))
    out = run(root)
    before = (out / f"run_{INFER}" / "results.jsonl").read_bytes()
    d["baseline_run"] = "./out"
    (root / "project.yaml").write_text(yaml.safe_dump(d))
    with pytest.raises(SystemExit, match="would overwrite it"):
        run(root)
    assert (out / f"run_{INFER}" / "results.jsonl").read_bytes() == before
