"""Native holdout linkage and independent evaluator qualification contracts."""
import copy
import hashlib
from fractions import Fraction

import pytest

from caeval import dataset_integrity as native
from caeval import oversight_audit as audit
from caeval import oversight_holdout_bridge as bridge
from caeval import oversight_evaluator_qualification as qualification

NATIVE_KEY = b"n" * 32
OPAQUE_KEY = b"o" * 32
SEED = "11" * 32


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def native_inputs():
    manifest = [
        {"record_id": "development-private", "partition": "train",
         "patient_key": "dev-patient", "lineage_key": "dev-source",
         "content_sha256": digest("dev-content"), "site_key": "dev-site",
         "observed_at": "2025-01-01"},
    ]
    for i in range(6):
        manifest.append({
            "record_id": "private-record-%d" % i, "partition": "test",
            "patient_key": "private-patient-%d" % i,
            "lineage_key": "private-lineage-%d" % i,
            "content_sha256": digest("private-content-%d" % i),
            "site_key": "test-site", "observed_at": "2025-02-01",
        })
    receipt = native.audit(manifest, NATIVE_KEY, design="temporal_site")
    metadata = [
        {"record_id": row["record_id"], "stratum_id": "all",
         "priority": i, "estimated_review_seconds": 30 + i}
        for i, row in enumerate(manifest) if row["partition"] == "test"]
    settings = {
        "study_id": "holdout-audit", "endpoint_id": "harm",
        "protocol_sha256": digest("externally-locked-protocol"),
        "strata": [{"stratum_id": "all", "sample_size": 3}],
        "discovery_budget": 1, "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 500,
        "primary_reviewers": ["a", "b"], "adjudicator": "c",
    }
    return manifest, receipt, NATIVE_KEY, OPAQUE_KEY, metadata, settings


def test_holdout_bridge_verifies_native_receipt_and_hides_raw_keys():
    inputs = native_inputs()
    result = bridge.freeze(*inputs)
    assert result["payload"]["native_test_units"] == 6
    assert result["payload"]["native_partition_counts"]["test"] == 6
    assert result["payload"]["native_receipt_mac"] == inputs[1]["receipt_mac"]
    serialized = audit._canonical(result)
    assert b"private-record" not in serialized
    assert b"private-patient" not in serialized
    assert b"private-lineage" not in serialized
    assert bridge.verify(*inputs, result, result["sha256"])
    plan = result["payload"]["audit_plan"]
    assert len(plan["payload"]["frame"]) == 6
    assert all(len(row["unit_id"]) == 64 for row in plan["payload"]["frame"])
    assert result["payload"]["decision_grade"] is False


def test_private_packet_resolution_and_stale_packet_refusal():
    inputs = native_inputs()
    binding = bridge.freeze(*inputs)
    plan = binding["payload"]["audit_plan"]
    draw = audit.draw(plan, plan["sha256"], SEED)
    packet = audit.review_packet(plan, plan["sha256"], draw, draw["sha256"], "a")
    mapping = bridge.resolve_packet(
        *inputs, binding, binding["sha256"], draw, draw["sha256"],
        packet, packet["sha256"], "a")
    assert len(mapping["assignments"]) == 4
    assert mapping["restricted_operator_only"] is True
    assert all(row["record_id"].startswith("private-record-")
               for row in mapping["assignments"])
    first = mapping["assignments"][0]
    review = {"unit_id": first["unit_id"], "source_sha256": first["source_sha256"],
              "draw_sha256": draw["sha256"], "reviewer_id": "a",
              "label": "event", "duration_seconds": 30}
    with pytest.raises(audit.AuditError):
        bridge.resolve_packet(*inputs, binding, binding["sha256"], draw,
                              draw["sha256"], packet, packet["sha256"], "a",
                              [review])
    with pytest.raises(audit.AuditError):
        bridge.resolve_packet(*inputs, binding, binding["sha256"], draw,
                              draw["sha256"], packet, packet["sha256"], "b")


def test_native_manifest_tamper_and_missing_metadata_rejected():
    args = list(native_inputs())
    changed = copy.deepcopy(args[0])
    changed[1]["content_sha256"] = digest("altered")
    with pytest.raises(audit.AuditError):
        bridge.freeze(changed, *args[1:])
    changed = copy.deepcopy(args[4])
    changed.pop()
    with pytest.raises(audit.AuditError):
        bridge.freeze(*args[:4], changed, args[5])
    with pytest.raises(audit.AuditError):
        bridge.freeze(args[0], args[1], NATIVE_KEY, NATIVE_KEY,
                      args[4], args[5])


@pytest.mark.parametrize("field", native.LINKS)
def test_within_holdout_repeated_linkage_blocks_independent_units(field):
    manifest, receipt, key, opaque, metadata, settings = native_inputs()
    manifest[2][field] = manifest[1][field]
    changed = native.audit(manifest, key, design="temporal_site")
    # Native audit catches cross-partition overlap, not necessarily
    # within-partition repeated measurements. The bridge adds that restriction.
    assert changed["status"] == "NO_DETECTED_OVERLAP"
    with pytest.raises(audit.AuditError, match="unique patient/lineage/content"):
        bridge.freeze(manifest, changed, key, opaque, metadata, settings)


def test_changed_sidecar_or_protocol_invalidates_prior_binding():
    args = list(native_inputs())
    binding = bridge.freeze(*args)
    new_meta = copy.deepcopy(args[4])
    new_meta[0]["priority"] += 1
    with pytest.raises(audit.AuditError):
        bridge.verify(*args[:4], new_meta, args[5], binding, binding["sha256"])
    new_settings = copy.deepcopy(args[5])
    new_settings["protocol_sha256"] = digest("new protocol")
    with pytest.raises(audit.AuditError):
        bridge.verify(*args[:5], new_settings, binding, binding["sha256"])


def evaluator_inputs(census=True):
    rows = [
        {"unit_id": "u%d" % i, "source_sha256": digest("record-%d" % i),
         "stratum_id": "all", "priority": i,
         "estimated_review_seconds": 30} for i in range(6)]
    plan = audit.freeze({
        "study_id": "evaluator-fixture", "scope_sha256": digest("scope"),
        "endpoint_id": "harm", "frame": rows,
        "strata": [{"stratum_id": "all", "sample_size": 6 if census else 3}],
        "discovery_budget": 0 if census else 2,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 1000,
        "primary_reviewers": ["a", "b"], "adjudicator": "c",
    })
    draw = audit.draw(plan, plan["sha256"], SEED)
    output = {"u0": "event", "u1": "event", "u2": "non_event",
              "u3": "non_event", "u4": "abstain", "u5": "abstain"}
    truth = {"u0": "event", "u1": "non_event", "u2": "event",
             "u3": "non_event", "u4": "event", "u5": "non_event"}
    screening = [{"unit_id": row["unit_id"],
                  "source_sha256": row["source_sha256"],
                  "screening_output": output[row["unit_id"]]} for row in rows]
    predictions = qualification.freeze_predictions(
        plan, plan["sha256"], digest("locked-evaluator"), screening)
    probability, discovery = audit._selection(draw["payload"])
    source = {r["unit_id"]: r["source_sha256"] for r in rows}
    reviews = [{"unit_id": unit, "reviewer_id": reviewer,
                "source_sha256": source[unit], "draw_sha256": draw["sha256"],
                "label": truth[unit], "duration_seconds": 40}
               for unit in sorted(probability | discovery) for reviewer in ("a", "b")]
    return (plan, plan["sha256"], draw, draw["sha256"],
            predictions, predictions["sha256"]), reviews, screening


def test_census_qualification_distinguishes_false_negative_and_abstention():
    args, reviews, _ = evaluator_inputs()
    report = qualification.analyze(*args, reviews)
    out = report["payload"]
    metrics = out["metrics"]
    assert metrics["true_event_count_range"] == [3, 3]
    assert metrics["true_non_event_count_range"] == [3, 3]
    assert [frac(v) for v in metrics["sensitivity_event_detection"]["range"]] == [
        Fraction(1, 3), Fraction(1, 3)]
    assert [frac(v) for v in metrics["specificity_non_event_detection"]["range"]] == [
        Fraction(1, 3), Fraction(1, 3)]
    assert [frac(v) for v in metrics["residual_event_rate_among_screening_non_event"]] == [
        Fraction(1, 2), Fraction(1, 2)]
    assert frac(metrics["abstention_rate"]) == Fraction(1, 3)
    assert [frac(v) for v in metrics["event_abstention_rate_per_eligible_unit"]] == [
        Fraction(1, 6), Fraction(1, 6)]
    assert out["clinically_qualified"] is False
    assert out["deployment_authorized"] is False
    assert qualification.verify_report(*args, reviews, report, report["sha256"])


def test_unknown_reference_does_not_manufacture_sensitivity_or_safety():
    args, reviews, _ = evaluator_inputs()
    out = qualification.analyze(*args, [])["payload"]
    assert out["probability_unknown_reference"] == 6
    metrics = out["metrics"]
    assert metrics["true_event_count_range"] == [0, 6]
    assert metrics["sensitivity_event_detection"]["denominator_may_be_zero"]
    assert [frac(v) for v in metrics["sensitivity_event_detection"]["range"]] == [0, 1]
    assert [frac(v) for v in metrics["residual_event_rate_among_screening_non_event"]] == [0, 1]


def test_discovery_is_not_used_for_probability_count_bounds():
    args, reviews, _ = evaluator_inputs(False)
    probability, discovery = audit._selection(args[2]["payload"])
    only_probability = [row for row in reviews if row["unit_id"] in probability]
    a = qualification.analyze(*args, only_probability)["payload"]
    b = qualification.analyze(*args, reviews)["payload"]
    assert a["strata"] == b["strata"]
    for left, right in zip(a["aggregate_screening_categories"],
                           b["aggregate_screening_categories"]):
        assert left["events"] == right["events"]
        assert left["non_events"] == right["non_events"]
    assert not b["discovery_used_for_probability_inference"]
    assert len(discovery) == 2


def test_prediction_roster_binding_and_tamper():
    args, reviews, rows = evaluator_inputs()
    plan, sha, draw, draw_sha, prediction, prediction_sha = args
    with pytest.raises(audit.AuditError):
        qualification.freeze_predictions(plan, sha, digest("eval"), rows[:-1])
    bad = copy.deepcopy(rows)
    bad[0]["screening_output"] = "safe"
    with pytest.raises(audit.AuditError):
        qualification.freeze_predictions(plan, sha, digest("eval"), bad)
    modified = copy.deepcopy(prediction["payload"])
    modified["rows"][0]["screening_output"] = "abstain"
    forged = audit._seal(qualification.PREDICTION_SCHEMA, modified)
    with pytest.raises(audit.AuditError):
        qualification.analyze(plan, sha, draw, draw_sha, forged, prediction_sha, reviews)
    report = qualification.analyze(*args, reviews)
    modified = copy.deepcopy(report["payload"])
    modified["clinically_qualified"] = True
    forged = audit._seal(qualification.REPORT_SCHEMA, modified)
    with pytest.raises(audit.AuditError):
        qualification.verify_report(*args, reviews, forged, forged["sha256"])


@pytest.mark.parametrize("N", range(1, 8))
def test_simultaneous_category_bounds_cover_reference_in_small_census(N):
    # A census should retain exact observed known labels, plus only the
    # logically possible completions of unknown labels in that category.
    frame = list(range(N))
    outputs = {i: qualification.CATEGORIES[i % 3] for i in frame}
    labels = {i: ["event", "non_event", "indeterminate"][i % 3]
              for i in frame}
    cells = qualification._stratum(frame, frame, outputs, labels, Fraction(1, 120))
    for cell in cells:
        assert cell["event_count_range"] == [
            cell["sampled_reference_events"],
            cell["sampled_reference_events"] + cell["sampled_reference_unknown"]]
        assert cell["interval_consistent_with_observed_labels"]
