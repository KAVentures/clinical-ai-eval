"""Exact offline CLI/engine parity for protected reference-error research.

Shared frozen synthetic frame, draw, evaluator rosters and reviewer
records. No actual patients, clinical qualification or external tools.
"""
import copy
import json
import os
import random

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_audit_cli as audit_cli
from caeval import oversight_advanced_cli as advanced_cli
from caeval import oversight_evaluator_cli as evaluator_cli
from caeval import oversight_paired_cli as paired_cli
from caeval import oversight_evaluator_qualification as qualification
from caeval import oversight_paired_evaluator as paired
from caeval import oversight_reference_sensitivity as reference
from tests_unit.test_issue160_reference_error_enumeration import (
    cap_scenario, digest, freeze_frame, labels_for, review_rows, selection,
)
from tests_unit.test_issue160_paired_joint_cell_enumeration import ENDPOINTS, screening


def options(name, path, value):
    return ("--" + name, path, "--" + name + "-sha256", value["sha256"])


def replace(args, name, value):
    args = list(args)
    args[args.index("--" + name) + 1] = value
    return tuple(args)


class Custody:
    def __init__(self, path, capsys):
        self.path, self.capsys, self.counter = path, capsys, 0

    def fresh(self, name):
        self.counter += 1
        return self.path / ("%03d-%s.json" % (self.counter, name))

    def input(self, value, name="input"):
        path = self.fresh(name)
        audit_cli._write(path, value)
        return path

    def invoke(self, module, command, *args, output=None, expected=0):
        before = None
        if output is not None:
            before = output.read_bytes() if output.exists() else None
            args += ("--output", output)
        status = module.main([command, *map(str, args)])
        captured = self.capsys.readouterr()
        assert status == expected, (command, captured.err)
        if expected:
            assert captured.out == "" and captured.err.strip()
            if output is not None:
                if before is None:
                    assert not output.exists()
                else:
                    assert output.read_bytes() == before
            return
        assert not captured.err
        if output is None:
            assert captured.out.strip() == "verified"
            return
        assert output.is_file() and not output.is_symlink()
        if os.name == "posix":
            assert not output.stat().st_mode & 0o077
        result = json.loads(output.read_text(encoding="ascii"))
        assert captured.out.strip() == result["sha256"]
        audit._open(result, result["schema"], result["sha256"])
        return result

    def exact(self, module, command, result, *args):
        path = self.fresh(command)
        assert self.invoke(module, command, *args, output=path) == result
        return path

    def refuse(self, module, command, *args, verify=False):
        self.invoke(module, command, *args, expected=2,
                    output=None if verify else self.fresh("refused"))


def exercise(c, mode="all-pairs", label_mode="mixed", census=False):
    sizes = (5, 4)
    plan, draw = freeze_frame("cli-" + mode + "-" + label_mode, sizes,
                              sizes if census else (3, 2), alpha=500, ceiling=2500)
    rng = random.Random(160190)
    labels = labels_for(draw, rng, label_mode)
    reviews = review_rows(plan, draw, labels)
    left, right = screening(plan, rng, mode)
    p, q = plan["sha256"], draw["sha256"]
    pa = options("plan", c.input(plan, "plan"), plan)
    da = pa + options("draw", c.input(draw, "draw"), draw)
    common = da + ("--reviews", c.input(reviews, "reviews"))
    reordered = c.input(list(reversed(reviews)), "reordered-reviews")

    def verify(module, command, args, result, path):
        c.invoke(module, command, *replace(args, "reviews", reordered),
                 *options("report", path, result))

    probability, discovery = selection(draw)
    missing = sum(labels[u] == "indeterminate" for u in probability)
    base = audit.analyze(plan, p, draw, q, reviews)
    base_path = c.exact(audit_cli, "analyze", base, *common)
    verify(audit_cli, "verify", common, base, base_path)
    assert base["payload"]["audit"]["unknown"] == missing
    assert base["payload"]["discovery"]["events"] == sum(labels[u] == "event" for u in discovery)
    assert base["payload"]["decision_grade"] is False
    singles = {}
    predictions, paths = {}, {}
    for name, choices in (("baseline", left), ("candidate", right)):
        rows = [{"unit_id": u["unit_id"], "source_sha256": u["source_sha256"],
                 "screening_output": choices[u["unit_id"]]} for u in plan["payload"]["frame"]]
        rows.reverse()
        evaluator = digest("cli-evaluator-" + name)
        prediction = qualification.freeze_predictions(plan, p, evaluator, rows)
        path = c.exact(evaluator_cli, "freeze-predictions", prediction, *pa,
                       "--evaluator-sha256", evaluator, "--rows", c.input(rows))
        predictions[name], paths[name] = prediction, path
        args = common + options("predictions", path, prediction)
        report = qualification.analyze(plan, p, draw, q, prediction, prediction["sha256"], reviews)
        output = c.exact(evaluator_cli, "measure-evaluator", report, *args)
        verify(evaluator_cli, "verify-evaluator", args, report, output)
        assert report["payload"]["eligible_units"] == len(plan["payload"]["frame"])
        assert report["payload"]["probability_unknown_reference"] == missing
        assert report["payload"]["evaluator_sha256"] == evaluator
        assert report["payload"]["clinically_qualified"] is False
        assert report["payload"]["deployment_authorized"] is False
        singles[name] = (args, report, output)
    pred_args = tuple(a for name in ("baseline", "candidate")
                      for a in options(name, paths[name], predictions[name]))
    pred_values = tuple(a for name in ("baseline", "candidate")
                        for a in (predictions[name], predictions[name]["sha256"]))
    settings = {"comparison_id": "cli-paired",
                "margin_basis_points": dict(zip(ENDPOINTS, (0, 1000, 500)))}
    locked = paired.freeze(plan, p, *pred_values, settings)
    locked_path = c.exact(paired_cli, "freeze", locked, *pa, *pred_args,
                          "--settings", c.input(settings))
    pair_args = common + pred_args + options("comparison", locked_path, locked)
    result = paired.analyze(plan, p, draw, q, *pred_values, locked, locked["sha256"], reviews)
    result_path = c.exact(paired_cli, "analyze", result, *pair_args)
    verify(paired_cli, "verify", pair_args, result, result_path)
    assert result["payload"]["unknown_probability_references"] == missing
    assert result["payload"]["eligible_units"] == len(plan["payload"]["frame"])
    assert result["payload"]["clinical_validation"] is False
    assert result["payload"]["automatic_preference_or_deployment_decision"] is False
    for _, single, _ in singles.values():
        assert result["payload"]["review_records_sha256"] == single["payload"]["review_records_sha256"]
    scenarios = [cap_scenario("one-error", draw, [(1, 0), (0, 1)]),
                 cap_scenario("zero-error", draw, [(0, 0), (0, 0)]),
                 cap_scenario("both-errors", draw, [(1, 1), (1, 1)])]
    protocol = reference.freeze(plan, p, scenarios)
    protocol_path = c.exact(advanced_cli, "freeze-reference", protocol, *pa,
                            "--spec", c.input(scenarios))
    reference_args = common + options("protocol", protocol_path, protocol)
    sensitivity = reference.analyze(plan, p, draw, q, protocol, protocol["sha256"], reviews)
    sensitivity_path = c.exact(advanced_cli, "analyze-reference", sensitivity, *reference_args)
    verify(advanced_cli, "verify-reference", reference_args, sensitivity, sensitivity_path)
    tipping = reference.tipping_points(plan, p, draw, q, reviews)
    c.exact(advanced_cli, "reference-tipping", tipping, *replace(common, "reviews", reordered))
    assert sensitivity["payload"]["review_records_sha256"] == result["payload"]["review_records_sha256"]
    assert sensitivity["payload"]["decision_grade"] is False
    assert sensitivity["payload"]["reference_error_rates_estimated"] is False
    assert sensitivity["payload"]["unconditional_reference_accuracy_claim"] is False
    return {
        "plan": plan, "draw": draw, "reviews": reviews, "left": left,
        "plan_args": pa, "pred_args": pred_args, "predictions": predictions, "paths": paths,
        "cases": [
            (audit_cli, "analyze", "verify", common, base, base_path, "decision_grade"),
            (evaluator_cli, "measure-evaluator", "verify-evaluator", *singles["baseline"], "clinically_qualified"),
            (paired_cli, "analyze", "verify", pair_args, result, result_path,
             "automatic_preference_or_deployment_decision"),
            (advanced_cli, "analyze-reference", "verify-reference", reference_args,
             sensitivity, sensitivity_path, "unconditional_reference_accuracy_claim"),
        ],
    }


@pytest.mark.parametrize("mode,label_mode,census", [
    ("all-pairs", "mixed", True), ("all-pairs", "unknown", False),
    ("equal", "zero", False), ("opposite", "all", True),
    ("one-abstains", "discovery", False), ("all-abstain", "resolved", True),
])
def test_exact_offline_cli_and_engine_parity(tmp_path, capsys, mode, label_mode, census):
    exercise(Custody(tmp_path, capsys), mode, label_mode, census)


def test_wrong_pins_and_resealed_false_authority_rejected_by_all_verifiers(tmp_path, capsys):
    c = Custody(tmp_path, capsys)
    observed = exercise(c)
    cases = observed["cases"]
    for i, (module, _, verify, args, report, path, flag) in enumerate(cases):
        for option in ("plan-sha256", "draw-sha256"):
            c.refuse(module, verify, *replace(args, option, digest("wrong-" + option)),
                     *options("report", path, report), verify=True)
        c.refuse(module, verify, *args, "--report", path,
                 "--report-sha256", digest("wrong-report"), verify=True)
        payload = copy.deepcopy(report["payload"])
        payload[flag] = True
        forged = audit._seal(report["schema"], payload)
        forged_path = c.input(forged, "resealed")
        c.refuse(module, verify, *args, *options("report", forged_path, forged), verify=True)
        c.refuse(module, verify, *args, *options("report", forged_path, report), verify=True)
        foreign = cases[(i + 1) % len(cases)]
        c.refuse(module, verify, *args, *options("report", foreign[5], foreign[4]), verify=True)
        c.invoke(module, verify, *args, *options("report", path, report))


def test_foreign_draw_wrong_review_and_pair_direction_refused_without_output(tmp_path, capsys):
    c = Custody(tmp_path, capsys)
    observed = exercise(c, "opposite")
    _, foreign = freeze_frame("foreign-clinical-scope", (5, 4), (3, 2))
    draw_path = c.input(foreign, "foreign-draw")
    reviews = observed["reviews"]
    for module, analyze, _, args, *_ in observed["cases"]:
        wrong = replace(replace(args, "draw", draw_path), "draw-sha256", foreign["sha256"])
        c.refuse(module, analyze, *wrong)
        if reviews:
            for field, value in (("draw_sha256", foreign["sha256"]),
                                 ("source_sha256", digest("foreign-source")),
                                 ("reviewer_id", "unassigned-reviewer")):
                changed = copy.deepcopy(reviews)
                changed[0][field] = value
                c.refuse(module, analyze, *replace(args, "reviews", c.input(changed)))
            c.refuse(module, analyze, *replace(args, "reviews", c.input(reviews + reviews[:1])))
    args = observed["cases"][2][3]
    for name, other in (("baseline", "candidate"), ("candidate", "baseline")):
        args = replace(args, name, observed["paths"][other])
        args = replace(args, name + "-sha256", observed["predictions"][other]["sha256"])
    c.refuse(paired_cli, "analyze", *args)


def test_freeze_requires_complete_roster_and_exact_margin_keys(tmp_path, capsys):
    c = Custody(tmp_path, capsys)
    observed = exercise(c, "all-pairs", "zero")
    plan = observed["plan"]
    rows = [{"unit_id": u["unit_id"], "source_sha256": u["source_sha256"],
             "screening_output": observed["left"][u["unit_id"]]} for u in plan["payload"]["frame"]]
    for malformed in (rows[:-1], rows + rows[:1],
                      [dict(rows[0], screening_output="unknown"), *rows[1:]],
                      [dict(rows[0], source_sha256=digest("wrong-source")), *rows[1:]]):
        c.refuse(evaluator_cli, "freeze-predictions", *observed["plan_args"],
                 "--evaluator-sha256", digest("new-evaluator"), "--rows", c.input(malformed))
    for margins in ({"missed_event": 0}, dict.fromkeys(ENDPOINTS, True),
                    dict.fromkeys(ENDPOINTS, -1), dict.fromkeys(ENDPOINTS, 10001),
                    dict(dict.fromkeys(ENDPOINTS, 0), extra=0)):
        c.refuse(paired_cli, "freeze", *observed["plan_args"], *observed["pred_args"],
                 "--settings", c.input({"comparison_id": "invalid-margin", "margin_basis_points": margins}))
    args = replace(observed["pred_args"], "candidate", observed["paths"]["baseline"])
    args = replace(args, "candidate-sha256", observed["predictions"]["baseline"]["sha256"])
    c.refuse(paired_cli, "freeze", *observed["plan_args"], *args,
             "--settings", c.input({"comparison_id": "same-version",
                                     "margin_basis_points": dict.fromkeys(ENDPOINTS, 0)}))


def test_file_boundary_rejects_bad_json_and_never_overwrites_evidence(tmp_path, capsys, monkeypatch):
    c = Custody(tmp_path, capsys)
    observed = exercise(c, "equal", "zero")
    for raw in (b'{"duplicate":1,"duplicate":2}', b'{"value":NaN}', b'[1,', b'\xff', b'[]'):
        path = c.fresh("invalid-json")
        path.write_bytes(raw)
        for module, analyze, _, args, *_ in observed["cases"]:
            c.refuse(module, analyze, *replace(args, "plan", path))
    for module, analyze, _, args, _, original, _ in observed["cases"]:
        c.invoke(module, analyze, *args, output=original, expected=2)
    if os.name == "posix" and hasattr(os, "O_NOFOLLOW"):
        case = observed["cases"][2]
        target = case[5]
        link = c.fresh("linked")
        link.symlink_to(target)
        c.refuse(paired_cli, "analyze", *replace(case[3], "plan", link))
        original = target.read_bytes()
        c.invoke(paired_cli, "analyze", *case[3], output=link, expected=2)
        assert target.read_bytes() == original and link.is_symlink()
    oversized = c.fresh("oversized")
    limit = max(p.stat().st_size for p in tmp_path.iterdir() if p.is_file()) + 1
    oversized.write_bytes(b" " * (limit + 1))
    monkeypatch.setattr(audit_cli, "MAX_BYTES", limit)
    c.refuse(advanced_cli, "analyze-reference",
             *replace(observed["cases"][3][3], "reviews", oversized))
