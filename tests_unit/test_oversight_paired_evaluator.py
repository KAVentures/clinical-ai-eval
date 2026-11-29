"""Paired evaluator reference arithmetic and negative contracts."""
import copy
import hashlib
from fractions import Fraction
from itertools import product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_evaluator_qualification as qualification
from caeval import oversight_paired_evaluator as paired

SEED = "38" * 32


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def inputs(census=True, shared=False):
    pairs = list(product(qualification.CATEGORIES, repeat=2))
    frame = [{"unit_id": "u%d" % i, "source_sha256": digest(str(i)),
              "stratum_id": "all", "priority": i,
              "estimated_review_seconds": 30} for i in range(len(pairs))]
    plan = audit.freeze({
        "study_id": "paired-fixture", "scope_sha256": digest("scope"),
        "endpoint_id": "harm", "frame": frame,
        "strata": [{"stratum_id": "all", "sample_size": 9 if census else 4}],
        "discovery_budget": 0 if census else 2,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 1000,
        "primary_reviewers": ["a", "b"], "adjudicator": "c"})
    draw = audit.draw(plan, plan["sha256"], SEED)
    def prediction(which, identity):
        rows = [{"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
                 "screening_output": pair[which]}
                for row, pair in zip(frame, pairs)]
        return qualification.freeze_predictions(
            plan, plan["sha256"], digest(identity), rows)
    baseline = prediction(0, "baseline")
    candidate = prediction(0 if shared else 1, "candidate")
    config = {"comparison_id": "paired-study",
              "margin_basis_points": {key: 0 for key in paired.ENDPOINTS}}
    comparison = paired.freeze(plan, plan["sha256"], baseline,
                               baseline["sha256"], candidate,
                               candidate["sha256"], config)
    probability, discovery = audit._selection(draw["payload"])
    label = {row["unit_id"]: "event" if i % 2 == 0 else "non_event"
             for i, row in enumerate(frame)}
    source = {r["unit_id"]: r["source_sha256"] for r in frame}
    reviews = [{"unit_id": unit, "reviewer_id": reviewer,
                "source_sha256": source[unit], "draw_sha256": draw["sha256"],
                "label": label[unit], "duration_seconds": 30}
               for unit in sorted(probability | discovery) for reviewer in ("a", "b")]
    args = (plan, plan["sha256"], draw, draw["sha256"],
            baseline, baseline["sha256"], candidate, candidate["sha256"],
            comparison, comparison["sha256"])
    return args, reviews, label


def test_census_matches_direct_reference_on_all_nine_output_pairs():
    args, reviews, labels = inputs()
    report = paired.analyze(*args, reviews)
    out = report["payload"]
    assert out["eligible_units"] == 9
    assert out["changed_screening_output_count"] == 6
    assert len(out["strata"][0]["joint_cells"]) == 9
    baseline = {r["unit_id"]: r["screening_output"] for r in args[4]["payload"]["rows"]}
    candidate = {r["unit_id"]: r["screening_output"] for r in args[6]["payload"]["rows"]}
    definitions = {"missed_event": ("event", "non_event"),
                   "false_event_flag": ("non_event", "event"),
                   "event_abstention": ("event", "abstain")}
    for row in out["paired_endpoints"]:
        label, output = definitions[row["endpoint"]]
        b = {u for u in labels if labels[u] == label and baseline[u] == output}
        c = {u for u in labels if labels[u] == label and candidate[u] == output}
        assert row["baseline_event_count_range"] == [len(b)] * 2
        assert row["candidate_event_count_range"] == [len(c)] * 2
        assert row["new_candidate_error_count_range"] == [len(c - b)] * 2
        assert row["repaired_baseline_error_count_range"] == [len(b - c)] * 2
        assert row["shared_error_count_range"] == [len(b & c)] * 2
        assert [frac(x) for x in row["paired_excess_rate_range"]] == [
            Fraction(len(c) - len(b), 9)] * 2
    assert not out["conflicting_known_labels"]
    assert not out["clinical_validation"]
    assert paired.verify_report(*args, reviews, report, report["sha256"])


def test_identical_outputs_cancel_even_if_all_references_unknown():
    args, _, _ = inputs(shared=True)
    result = paired.analyze(*args, [])["payload"]
    assert result["changed_screening_output_count"] == 0
    assert result["unknown_probability_references"] == 9
    for row in result["paired_endpoints"]:
        assert row["paired_excess_event_count_range"] == [0, 0]
        assert row["new_candidate_error_count_range"] == [0, 0]
        assert row["repaired_baseline_error_count_range"] == [0, 0]
        assert row["baseline_event_count_range"][1] > 0
    assert result["decision_grade"] is False


def test_unknown_reference_intervals_contain_every_binary_completion():
    args, _, labels = inputs()
    result = paired.analyze(*args, [])["payload"]
    baseline = {r["unit_id"]: r["screening_output"] for r in args[4]["payload"]["rows"]}
    candidate = {r["unit_id"]: r["screening_output"] for r in args[6]["payload"]["rows"]}
    definitions = {"missed_event": ("event", "non_event"),
                   "false_event_flag": ("non_event", "event"),
                   "event_abstention": ("event", "abstain")}
    for row in result["paired_endpoints"]:
        label, output = definitions[row["endpoint"]]
        values = []
        for bits in product(("event", "non_event"), repeat=len(labels)):
            complete = dict(zip(labels, bits))
            count = sum((int(candidate[u] == output) -
                         int(baseline[u] == output))
                        for u in complete if complete[u] == label)
            values.append(count)
        assert row["paired_excess_event_count_range"] == [min(values), max(values)]


def test_discovery_does_not_change_probability_joint_intervals():
    args, reviews, _ = inputs(census=False)
    probability, _ = audit._selection(args[2]["payload"])
    prob = [row for row in reviews if row["unit_id"] in probability]
    a = paired.analyze(*args, prob)["payload"]
    b = paired.analyze(*args, reviews)["payload"]
    for first, second in zip(a["strata"][0]["joint_cells"],
                             b["strata"][0]["joint_cells"]):
        assert first["true_event_count_range"] == second["true_event_count_range"]
        assert first["true_non_event_count_range"] == second["true_non_event_count_range"]
    assert not b["discovery_used_for_probability_inference"]


def test_resealed_plan_and_report_rejected():
    args, reviews, _ = inputs()
    plan, plan_sha, _, _, base, base_sha, candidate, cand_sha, locked, _ = args
    altered = copy.deepcopy(locked["payload"])
    altered["decision_grade"] = True
    forged = audit._seal(paired.PLAN_SCHEMA, altered)
    with pytest.raises(audit.AuditError):
        paired.analyze(*args[:8], forged, forged["sha256"], reviews)
    report = paired.analyze(*args, reviews)
    altered = copy.deepcopy(report["payload"])
    altered["clinical_validation"] = True
    forged = audit._seal(paired.REPORT_SCHEMA, altered)
    with pytest.raises(audit.AuditError):
        paired.verify_report(*args, reviews, forged, forged["sha256"])
    with pytest.raises(audit.AuditError):
        paired.freeze(plan, plan_sha, base, base_sha, base, base_sha,
                      {"comparison_id": "same",
                       "margin_basis_points": {k: 0 for k in paired.ENDPOINTS}})
    with pytest.raises(audit.AuditError):
        paired.freeze(plan, plan_sha, base, base_sha, candidate, cand_sha,
                      {"comparison_id": "missing", "margin_basis_points": {}})


@pytest.mark.parametrize("value", [-1, 10001, True, 0.1])
def test_invalid_margin(value):
    args, _, _ = inputs()
    margins = {key: 0 for key in paired.ENDPOINTS}
    margins["missed_event"] = value
    with pytest.raises(audit.AuditError):
        paired.freeze(args[0], args[1], *args[4:8],
                      {"comparison_id": "bad", "margin_basis_points": margins})
