"""Prospective shadow research: chronology, custody, missingness and replay."""
import copy
import hashlib
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from itertools import product
from math import comb

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_change_identity as identity
from caeval import oversight_shadow_protocol as protocol
from caeval import oversight_shadow_ledger as ledger
from caeval import oversight_shadow_report as report
from caeval import oversight_shadow_signal as signal
from caeval import oversight_shadow_store as store
from caeval import oversight_shadow_review as review
from caeval import oversight_shadow_performance as performance

START = "2026-01-02T00:00:00Z"
PREDICTED = "2026-01-02T00:00:10Z"
EVENT_AT = "2026-01-02T00:30:00Z"
SOURCE_AT = "2026-01-02T01:10:00Z"
REVIEW_AT = "2026-01-02T01:20:00Z"
FEED_AT = "2026-01-03T00:00:00Z"
CUTOFF = "2026-01-03T02:00:00Z"
LATE = "2026-01-03T03:00:00Z"
KEY = "98" * 32


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def interval(value):
    return tuple(frac(v) for v in value) if value is not None else None


def snapshot():
    return identity.freeze({
        "snapshot_id": "shadow-target",
        "scope_sha256": d("scope"),
        "observed_at": "2026-01-01T00:00:00Z",
        "observer_id": "observer",
        "components": [{"role": role, "state": "observed",
                        "content_sha256": d("component:" + role),
                        "source_sha256": d("source:" + role)}
                       for role in sorted(identity.ROLES)],
    })


def site(key="s1", quotas=(2,)):
    return {
        "site_id": key, "site_scope_sha256": d("scope:" + key),
        "population_sha256": d("population:" + key),
        "governance_sha256": d("governance:" + key),
        "roster_protocol_sha256": d("roster:" + key),
        "feed_protocol_sha256": d("feed:" + key),
        "actors": {role: key + "-" + role for role in protocol.SITE_ROLES},
        "window_expected_exposures": list(quotas),
    }


def spec():
    return {
        "study_id": "synthetic-shadow", "mode": "synthetic_rehearsal",
        "scope_sha256": d("scope"), "endpoint_id": "synthetic-event",
        "endpoint_definition_sha256": d("endpoint"),
        "reference_protocol_sha256": d("reference"),
        "governance_sha256": d("governance"),
        "noninterference_protocol_sha256": d("noninterference"),
        "linkage_protocol_sha256": d("linkage"),
        "independent_unit_protocol_sha256": d("unit"),
        "start_at": START, "window_days": 1, "windows": 1,
        "outcome_horizon_seconds": 3600, "outcome_grace_seconds": 3600,
        "prediction_deadline_seconds": 60, "feed_grace_seconds": 3600,
        "prediction_projection_mode": "binary_screen",
        "prediction_projection_protocol_sha256": d("projection"),
        "sites": [site()], "shadow_no_influence_attested": True,
    }


def context(transform=None):
    base = snapshot()
    raw = spec()
    if transform is not None:
        transform(raw)
    locked = protocol.freeze(base, base["sha256"], raw)
    return base, base["sha256"], locked, locked["sha256"]


def raw(kind, role, time, data, site_id="s1"):
    return {"kind": kind, "site_id": site_id, "actor_id": site_id + "-" + role,
            "recorded_at": time, "data": data}


def exposure(ctx, unit, *, group=None, site_id="s1", exposed_at=START, recorded_at=START):
    return raw("exposure", "exposure_custodian", recorded_at, {
        "episode_key": d("unit:" + unit),
        "patient_group_key": d("group:" + (group or unit)),
        "exposure_source_sha256": d("exposure:" + unit),
        "exposed_at": exposed_at, "eligibility_sha256": d("eligibility:" + unit),
        "observed_snapshot_sha256": ctx[1],
    }, site_id)


def prediction(ctx, unit, *, category="flag", score=8000, status="available",
               predicted_at=PREDICTED, recorded_at=PREDICTED, site_id="s1"):
    return raw("prediction", "prediction_custodian", recorded_at, {
        "episode_key": d("unit:" + unit), "status": status,
        "predicted_at": predicted_at,
        "output_sha256": d("prediction:" + unit) if status == "available" else None,
        "provenance_sha256": d("prediction-provenance:" + unit),
        "observed_snapshot_sha256": ctx[1],
        "screen_category": category, "risk_score_bp": score,
        "not_delivered_to_care_team_attested": True,
    }, site_id)


def outcome(unit, *, status="complete_horizon", linkage="verified_by_custodian",
            observed_through="2026-01-02T01:00:00Z", available=SOURCE_AT,
            recorded_at=SOURCE_AT, prior=None, site_id="s1"):
    return raw("outcome_source", "outcome_custodian", recorded_at, {
        "episode_key": d("unit:" + unit), "status": status, "linkage": linkage,
        "source_sha256": d("outcome:" + unit + ":" + status) if status != "unavailable" else None,
        "linkage_basis_sha256": d("linkage:" + unit),
        "observed_through": observed_through,
        "source_available_at": available,
        "prior_source_event_sha256": prior,
    }, site_id)


def reference(unit, source_sha, role, *, label="event", time=REVIEW_AT,
              blinded=True, event_at=None, site_id="s1"):
    return raw("adjudication" if role == "adjudicator" else "primary", role, time, {
        "episode_key": d("unit:" + unit),
        "outcome_source_event_sha256": source_sha, "label": label,
        "reference_basis_sha256": d("reference:" + unit + ":" + role),
        "endpoint_event_at": (event_at or EVENT_AT) if label == "event" else None,
        "blinded_attested": blinded,
    }, site_id)


def feed(ctx, units, *, count=None, roster=None, state="complete_attested",
         prior=None, time=FEED_AT, site_id="s1", window=0):
    return raw("feed_reconciliation", "feed_reconciler", time, {
        "window_index": window, "state": state,
        "source_expected_exposures": len(units) if count is None else count,
        "source_sha256": d("feed:" + site_id),
        "prior_reconciliation_sha256": prior,
        "roster_basis_sha256": roster or report.roster_commitment(
            ctx[3], site_id, window, [d("unit:" + unit) for unit in units]),
    }, site_id)


def head(events):
    return events[-1]["sha256"] if events else ledger.GENESIS


def append(ctx, events, event):
    new = ledger.append(*ctx, events, head(events), event)
    events.append(new)
    return new["sha256"]


def complete(ctx, *, second_review=True, repeated=False, categories=("flag", "clear"),
             scores=(8000, 1000), labels=("event", "non_event")):
    events = []
    for unit in ("a", "b"):
        append(ctx, events, exposure(ctx, unit, group="same" if repeated else None))
    for unit, category, score in zip(("a", "b"), categories, scores):
        append(ctx, events, prediction(ctx, unit, category=category, score=score))
    sources = {}
    for unit in ("a", "b"):
        sources[unit] = append(ctx, events, outcome(unit))
    for unit, label in zip(("a", "b"), labels):
        if unit == "b" and not second_review:
            continue
        for role in ("primary_a", "primary_b"):
            append(ctx, events, reference(unit, sources[unit], role, label=label))
    append(ctx, events, feed(ctx, ["a", "b"]))
    return events, sources


def projected(ctx, events, now=CUTOFF):
    return report.analyze(*ctx, events, head(events), now)


@pytest.mark.parametrize("mutate", [
    lambda s: s.update(shadow_no_influence_attested=False),
    lambda s: s.update(scope_sha256=d("different")),
    lambda s: s.update(prediction_deadline_seconds=3600),
    lambda s: s.update(start_at="9999-01-01T00:00:00Z"),
    lambda s: s.update(window_days=0),
    lambda s: s.update(windows=True),
    lambda s: s.update(prediction_projection_mode="unrecognized"),
    lambda s: s["sites"][0].update(window_expected_exposures=[]),
    lambda s: s["sites"][0].update(window_expected_exposures=[0]),
    lambda s: s["sites"][0]["actors"].update(primary_a="s1-primary_b"),
    lambda s: s["sites"].append(copy.deepcopy(s["sites"][0])),
])
def test_protocol_invalid_inputs(mutate):
    with pytest.raises(audit.AuditError):
        context(mutate)


def test_protocol_replay_and_window_boundaries():
    ctx = context()
    p = protocol.verify(*ctx)
    assert protocol.locate(p, START) == 0
    assert protocol.locate(p, "2026-01-02T23:59:59Z") == 0
    with pytest.raises(audit.AuditError):
        protocol.locate(p, FEED_AT)
    assert protocol.format_time(protocol.window_deadlines(p, 0)["all_outcomes_grace_end"]) == CUTOFF
    assert not p["external_governance_verified"]


def test_complete_reconciled_window_does_not_establish_clinical_outcomes_or_causality():
    ctx = context()
    events, _ = complete(ctx)
    result = projected(ctx, events)
    p = result["payload"]
    row = p["site_window_inventory"][0]
    assert row["complete_feed_attestation_matches_count_and_roster"]
    assert row["registered_frame"]["registered_episodes"] == 2
    assert interval(row["full_attested_frame_event_rate_range"]) == (Fraction(1, 2),) * 2
    assert row["prediction_integrity_gap_counts"] == {}
    assert row["reference_resolution_counts"] == {"primary_agreement": 2}
    assert row["administrative_gap_codes"] == []
    assert p["declared_patient_groups"] == 2
    assert p["all_study_windows_closed"]
    assert not p["causal_ai_effect_established"]
    assert not p["clinical_validation"]
    assert report.verify_report(*ctx, events, head(events), CUTOFF, result, result["sha256"])


def test_pending_and_overdue_outcomes_are_distinct():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    first = projected(ctx, events, "2026-01-02T00:00:30Z")["payload"]
    assert first["mature_registered_frame"]["registered_episodes"] == 0
    assert first["site_window_inventory"][0]["pending_horizon_episodes"] == 1
    assert first["site_window_inventory"][0]["overdue_unresolved_reference_episodes"] == 0
    assert first["restricted_episode_results"][0]["prediction_integrity_gaps"] == ["prediction_pending"]
    late = projected(ctx, events)["payload"]
    assert late["site_window_inventory"][0]["overdue_unresolved_reference_episodes"] == 1
    assert interval(late["mature_registered_frame"]["logical_event_rate_range"]) == (0, 1)
    assert late["site_window_inventory"][0]["full_attested_frame_event_rate_range"] is None


def test_complete_count_without_matching_roster_is_not_complete_feed():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, exposure(ctx, "b"))
    first = append(ctx, events, feed(ctx, ["a", "different"]))
    p = projected(ctx, events)["payload"]["site_window_inventory"][0]
    assert p["source_count_matches_registered"]
    assert not p["source_roster_matches_registered"]
    assert not p["complete_feed_attestation_matches_count_and_roster"]
    assert p["full_attested_frame_event_rate_range"] is None
    append(ctx, events, feed(ctx, ["a", "b"], prior=first, time=LATE))
    p = projected(ctx, events, LATE)["payload"]["site_window_inventory"][0]
    assert p["feed_reconciliation_count"] == 2
    assert p["complete_feed_attestation_matches_count_and_roster"]


def test_late_reference_not_available_in_earlier_as_of_report():
    ctx = context()
    events, sources = complete(ctx, second_review=False)
    before = projected(ctx, events)["payload"]
    assert interval(before["mature_registered_frame"]["logical_event_rate_range"]) == (
        Fraction(1, 2), Fraction(1))
    original = list(events)
    for role in ("primary_a", "primary_b"):
        append(ctx, events, reference("b", sources["b"], role, label="non_event", time=LATE))
    after = projected(ctx, events, LATE)["payload"]
    assert interval(after["mature_registered_frame"]["logical_event_rate_range"]) == (
        Fraction(1, 2), Fraction(1, 2))
    assert after["site_window_inventory"][0]["resolved_reference_labels_after_grace"] == 1
    assert projected(ctx, original)["payload"] == before
    with pytest.raises(audit.AuditError, match="as-of"):
        projected(ctx, events, CUTOFF)


def test_reference_disagreement_requires_third_reader_and_exact_source():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, prediction(ctx, "a"))
    source_sha = append(ctx, events, outcome("a"))
    append(ctx, events, reference("a", source_sha, "primary_a", label="event"))
    with pytest.raises(audit.AuditError):
        append(ctx, events, reference("a", source_sha, "adjudicator"))
    append(ctx, events, reference("a", source_sha, "primary_b", label="non_event"))
    p = projected(ctx, events)["payload"]["restricted_episode_results"][0]
    assert p["reference_resolution"] == "adjudication_pending"
    with pytest.raises(audit.AuditError):
        append(ctx, events, reference("a", d("wrong"), "adjudicator"))
    append(ctx, events, reference("a", source_sha, "adjudicator"))
    p = projected(ctx, events)["payload"]["restricted_episode_results"][0]
    assert p["reference_resolution"] == "third_review"
    assert p["reference_label"] == "event"


def test_delayed_source_acquisition_preserves_history_and_forbids_rewriting_reviewed_source():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, prediction(ctx, "a"))
    first = append(ctx, events, outcome("a", status="partial",
                                        observed_through="2026-01-02T00:30:00Z"))
    with pytest.raises(audit.AuditError):
        append(ctx, events, outcome("a"))
    second = append(ctx, events, outcome("a", prior=first, recorded_at=REVIEW_AT))
    append(ctx, events, reference("a", second, "primary_a", label="non_event"))
    with pytest.raises(audit.AuditError):
        append(ctx, events, outcome("a", prior=second, recorded_at=REVIEW_AT))
    p = projected(ctx, events)["payload"]["restricted_episode_results"][0]
    assert p["prior_outcome_acquisitions"] == 1
    assert p["reference_resolution"] == "missing_primary"


@pytest.mark.parametrize("status,linkage,observed", [
    ("complete_horizon", "verified_by_custodian", "2026-01-02T00:20:00Z"),
    ("partial", "verified_by_custodian", "2026-01-02T02:00:00Z"),
    ("unavailable", "verified_by_custodian", None),
])
def test_invalid_outcome_source_chronology_or_linkage(status, linkage, observed):
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    with pytest.raises(audit.AuditError):
        append(ctx, events, outcome("a", status=status, linkage=linkage,
                                     observed_through=observed))


def test_ambiguous_linkage_and_unblinded_review_do_not_resolve():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, exposure(ctx, "b"))
    append(ctx, events, prediction(ctx, "a"))
    append(ctx, events, prediction(ctx, "b"))
    sa = append(ctx, events, outcome("a", linkage="ambiguous"))
    sb = append(ctx, events, outcome("b"))
    with pytest.raises(audit.AuditError):
        append(ctx, events, reference("a", sa, "primary_a"))
    append(ctx, events, reference("b", sb, "primary_a", blinded=False))
    append(ctx, events, reference("b", sb, "primary_b"))
    result = projected(ctx, events)["payload"]
    rows = {r["episode_key"]: r for r in result["restricted_episode_results"]}
    assert rows[d("unit:a")]["reference_resolution"] == "outcome_linkage_unresolved"
    assert rows[d("unit:b")]["reference_resolution"] == "reference_blinding_not_attested"
    assert result["registered_frame"]["known_reference_events"] == 0


def test_early_event_and_late_recorded_prediction_are_not_prospectively_qualified():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, prediction(ctx, "a", recorded_at="2026-01-02T00:02:00Z"))
    sha = append(ctx, events, outcome("a"))
    for role in ("primary_a", "primary_b"):
        append(ctx, events, reference("a", sha, role, event_at="2026-01-02T00:01:00Z"))
    row = projected(ctx, events)["payload"]["restricted_episode_results"][0]
    assert "prediction_not_committed_by_deadline" in row["prediction_integrity_gaps"]
    assert "endpoint_event_before_or_at_prediction_commit" in row["prediction_integrity_gaps"]
    assert row["prediction_projection_status"] == "unknown"


def test_failed_prediction_is_not_a_clear_or_abstention():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, prediction(ctx, "a", category=None, score=None, status="failed"))
    row = projected(ctx, events)["payload"]["restricted_episode_results"][0]
    assert row["prediction_projection_status"] == "known_unavailable"
    assert row["reported_screen_category"] is None


@pytest.mark.parametrize("mutate", [
    lambda e: e.update(actor_id="s1-primary_a"),
    lambda e: e.update(site_id="s2"),
    lambda e: e["data"].update(episode_key="raw-patient-id"),
    lambda e: e["data"].update(exposed_at=FEED_AT),
    lambda e: e["data"].update(patient_group_key=None),
])
def test_exposure_custody_and_identifier_rejections(mutate):
    ctx = context()
    event = exposure(ctx, "a")
    mutate(event)
    with pytest.raises(audit.AuditError):
        ledger.append(*ctx, [], ledger.GENESIS, event)


def test_cross_site_repeat_retained_not_independent_patients():
    ctx = context(lambda s: s.update(sites=[site("s1"), site("s2")]))
    events = []
    append(ctx, events, exposure(ctx, "a", group="repeat"))
    append(ctx, events, exposure(ctx, "b", group="repeat", site_id="s2"))
    p = projected(ctx, events)["payload"]
    assert p["registered_frame"]["registered_episodes"] == 2
    assert p["declared_patient_groups"] == 1
    assert p["cross_site_repeated_patient_groups"] == 1
    assert not p["patient_independence_established"]
    with pytest.raises(audit.AuditError):
        append(ctx, events, prediction(ctx, "a", site_id="s2"))


def test_hash_chain_rejects_reordering_deletion_and_forged_report():
    ctx = context()
    events, _ = complete(ctx)
    for changed in (events[1:], events[:-1], list(reversed(events))):
        with pytest.raises(audit.AuditError):
            ledger.checkpoint(*ctx, changed, head(events))
    original = projected(ctx, events)
    forged = audit._seal(report.SCHEMA, dict(original["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError):
        report.verify_report(*ctx, events, head(events), CUTOFF, forged, forged["sha256"])


def signal_spec(ctx, *, null=1000):
    return {
        "signal_family_id": "fixed-signal",
        "signal_protocol_sha256": d("signal"),
        "family_alpha_bp": 500,
        "tests": [{"site_id": "s1", "window_index": 0, "null_risk_bp": null,
                   "alpha_bp": 500, "analysis_delay_seconds": 0,
                   "conditional_risk_assumption_sha256": d("conditional-null")}],
    }


def pin(plan, events):
    row = plan["payload"]["tests"][0]
    return {"test_id": row["test_id"], "fixed_cutoff_at": row["fixed_cutoff_at"],
            "head_sha256": head(events), "custody_basis_sha256": d("external-pin")}


def test_fixed_signal_conservative_unknown_and_late_labels():
    ctx = context()
    plan = signal.freeze(*ctx, signal_spec(ctx))
    events, sources = complete(ctx, second_review=False, labels=("event", "event"))
    fixed = pin(plan, events)
    first = signal.analyze(*ctx, plan, plan["sha256"], events, head(events), CUTOFF, [fixed])
    row = first["payload"]["fixed_test_results"][0]
    assert row["registered_n"] == 2
    assert row["definite_events"] == 1
    assert row["unknown_references"] == 1
    assert frac(row["exact_upper_tail_p_value"]) == Fraction(19, 100)
    assert row["status"] == "no_nominal_signal"
    for role in ("primary_a", "primary_b"):
        append(ctx, events, reference("b", sources["b"], role, label="event", time=LATE))
    after = signal.analyze(*ctx, plan, plan["sha256"], events, head(events), LATE, [fixed])
    assert after["payload"]["fixed_test_results"] == first["payload"]["fixed_test_results"]
    assert not after["payload"]["risk_estimates_or_safety_bounds_provided"]
    assert signal.verify_report(*ctx, plan, plan["sha256"], events, head(events),
                                LATE, [fixed], after, after["sha256"])


def test_signal_positive_when_both_events_known_at_frozen_cutoff():
    ctx = context()
    plan = signal.freeze(*ctx, signal_spec(ctx))
    events, _ = complete(ctx, labels=("event", "event"))
    p = signal.analyze(*ctx, plan, plan["sha256"], events, head(events),
                       CUTOFF, [pin(plan, events)])["payload"]
    row = p["fixed_test_results"][0]
    assert frac(row["exact_upper_tail_p_value"]) == Fraction(1, 100)
    assert row["nominal_threshold_crossed"] is True
    assert row["status"] == "assumption_dependent_signal"
    assert not row["signal_establishes_clinical_harm"]


def test_signal_requires_checkpoint_fixed_denominator_and_no_repeat():
    ctx = context()
    plan = signal.freeze(*ctx, signal_spec(ctx))
    events, _ = complete(ctx, repeated=True)
    no_pin = signal.analyze(*ctx, plan, plan["sha256"], events, head(events), CUTOFF, [])
    assert no_pin["payload"]["fixed_test_results"][0]["status"] == "fixed_checkpoint_missing"
    wrong = dict(pin(plan, events), head_sha256=ledger.GENESIS)
    mismatch = signal.analyze(*ctx, plan, plan["sha256"], events, head(events), CUTOFF, [wrong])
    assert mismatch["payload"]["fixed_test_results"][0]["status"] == "fixed_checkpoint_mismatch"
    out = signal.analyze(*ctx, plan, plan["sha256"], events, head(events),
                         CUTOFF, [pin(plan, events)])["payload"]["fixed_test_results"][0]
    assert out["status"] == "not_assessable"
    assert "repeated_patient_group_within_test" in out["reason_codes"]
    assert out["exact_upper_tail_p_value"] is None


def test_signal_future_and_unregistered_look_rejected():
    ctx = context()
    plan = signal.freeze(*ctx, signal_spec(ctx))
    p = signal.analyze(*ctx, plan, plan["sha256"], [], ledger.GENESIS, START, [])["payload"]
    assert p["fixed_test_results"][0]["status"] == "not_due"
    with pytest.raises(audit.AuditError):
        signal.analyze(*ctx, plan, plan["sha256"], [], ledger.GENESIS,
                       START, [pin(plan, [])])
    wrong = signal_spec(ctx)
    wrong["tests"].append(copy.deepcopy(wrong["tests"][0]))
    with pytest.raises(audit.AuditError):
        signal.freeze(*ctx, wrong)
    wrong = signal_spec(ctx)
    wrong["family_alpha_bp"] = 499
    with pytest.raises(audit.AuditError):
        signal.freeze(*ctx, wrong)


@pytest.mark.parametrize("n", range(1, 10))
def test_exact_binomial_tail_matches_direct_fraction_sum(n):
    for p_bp in (0, 1, 500, 3000, 5000, 9999, 10000):
        p = Fraction(p_bp, 10000)
        for k in range(n + 1):
            direct = sum((comb(n, j) * p ** j * (1-p) ** (n-j)
                          for j in range(k, n + 1)), Fraction(0))
            assert signal.upper_tail(n, k, p_bp) == direct


def test_exact_binomial_big_integer_serialization_is_bounded():
    p = signal.upper_tail(signal.MAX_N, 1, 1)
    assert 0 < p < 1
    assert audit._canonical(audit._fraction(p))


def test_performance_complete_census_and_brier():
    ctx = context()
    events, _ = complete(ctx)
    result = performance.analyze(*ctx, events, head(events), CUTOFF)
    p = result["payload"]["mature_registered_frame"]
    assert p["registered_episodes"] == 2
    assert interval(p["conditional_logical_ranges"]["decisive_sensitivity"][
        "logical_range_when_defined"]) == (1, 1)
    assert interval(p["conditional_logical_ranges"]["decisive_specificity"][
        "logical_range_when_defined"]) == (1, 1)
    assert frac(p["score_descriptives"]["complete_case_brier"]) == Fraction(1, 40)
    assert not result["payload"]["clinical_validation"]
    assert performance.verify_report(*ctx, events, head(events), CUTOFF, result, result["sha256"])


def test_performance_unknown_reference_propagated_without_dropping_denominator():
    ctx = context()
    events, _ = complete(ctx, second_review=False)
    p = performance.analyze(*ctx, events, head(events), CUTOFF)["payload"]["mature_registered_frame"]
    assert p["registered_episodes"] == 2
    assert p["unresolved_reference_labels"] == 1
    assert interval(p["conditional_logical_ranges"]["event_flag_rate"][
        "logical_range_when_defined"]) == (Fraction(1, 2), 1)
    assert interval(p["indicator_logical_ranges"]["event_cleared"]["rate_range"]) == (
        0, Fraction(1, 2))
    assert interval(p["score_descriptives"]["known_score_logical_brier_range"]) == (
        Fraction(1, 40), Fraction(17, 40))


def test_performance_opaque_study_not_silently_analyzed_as_binary():
    ctx = context(lambda s: s.update(prediction_projection_mode="opaque"))
    with pytest.raises(audit.AuditError):
        performance.analyze(*ctx, [], ledger.GENESIS, START)


def test_conditional_bounds_exact_exhaustive_cartesian_completions():
    """Independently enumerate every nonempty subset of three ratio states."""
    cell = {0: (0, "clear"), 1: (1, "clear"), 2: (1, "flag")}
    subsets = [tuple(i for i in range(3) if mask & (1 << i)) for mask in range(1, 8)]
    num = lambda y, c: y == 1 and c == "flag"
    den = lambda y, c: y == 1
    for roster in product(subsets, repeat=3):
        possible = [tuple(cell[i] for i in allowed) for allowed in roster]
        actual = []
        denominators = []
        for chosen in product(*possible):
            denominator = sum(den(*c) for c in chosen)
            denominators.append(denominator)
            if denominator:
                actual.append(Fraction(sum(num(*c) for c in chosen), denominator))
        result = performance._ratio_range(possible, num, den)
        expected = [min(actual), max(actual)] if actual else None
        assert result["logical_range_when_defined"] == expected
        assert result["denominator_count_range"] == [min(denominators), max(denominators)]
        assert result["undefined_denominator_possible"] == (min(denominators) == 0)


def review_context(ctx, events):
    plan = review.freeze(*ctx, {
        "review_protocol_sha256": d("blind"), "private_key_commitment": review.key_commitment(KEY),
        "packet_size": 5,
    })
    return (*ctx, plan, plan["sha256"], events, head(events), KEY)


def review_submission(packet, *, label="event"):
    return [{**r, "label": label, "reference_basis_sha256": d("blinded-reference"),
             "endpoint_event_at": EVENT_AT if label == "event" else None,
             "blinded_attested": True} for r in packet["payload"]["assignments"]]


def test_blinded_packet_distinct_by_role_and_submission_replays():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, prediction(ctx, "a"))
    append(ctx, events, outcome("a"))
    inputs = review_context(ctx, events)
    a = review.packet(*inputs, "s1", "s1-primary_a")
    b = review.packet(*inputs, "s1", "s1-primary_b")
    third = review.packet(*inputs, "s1", "s1-adjudicator")
    assert third["payload"]["assignments"] == []
    assert len(a["payload"]["assignments"]) == 1
    assert a["payload"]["assignments"] != b["payload"]["assignments"]
    assignment = a["payload"]["assignments"][0]
    assert set(assignment) == {"assignment_id", "source_commitment"}
    assert assignment["assignment_id"] != d("unit:a")
    assert d("prediction:a") not in json.dumps(a)
    resolved = review.resolve_packet(inputs, "s1", "s1-primary_a", a, a["sha256"])
    assert resolved["payload"]["source_records"][0]["episode_key"] == d("unit:a")
    prepared = review.prepare_submission(inputs, "s1", "s1-primary_a", a, a["sha256"],
                                         REVIEW_AT, review_submission(a))
    p = prepared["payload"]
    assert not p["persisted"]
    for raw_event in p["raw_events"]:
        append(ctx, events, raw_event)
    assert head(events) == p["proposed_head_sha256"]
    assert projected(ctx, events)["payload"]["restricted_episode_results"][0][
        "reference_resolution"] == "missing_primary"
    with pytest.raises(audit.AuditError):
        review.resolve_packet(review_context(ctx, events), "s1", "s1-primary_b", b, b["sha256"])


def test_blinded_submission_wrong_source_role_and_key_rejected():
    ctx = context()
    events = []
    append(ctx, events, exposure(ctx, "a"))
    append(ctx, events, outcome("a"))
    inputs = review_context(ctx, events)
    packet = review.packet(*inputs, "s1", "s1-primary_a")
    rows = review_submission(packet)
    rows[0]["source_commitment"] = d("wrong")
    with pytest.raises(audit.AuditError):
        review.prepare_submission(inputs, "s1", "s1-primary_a", packet, packet["sha256"],
                                  REVIEW_AT, rows)
    with pytest.raises(audit.AuditError):
        review.packet(*inputs, "s1", "s1-exposure_custodian")
    with pytest.raises(audit.AuditError):
        review.packet(*inputs[:-1], "22" * 32, "s1", "s1-primary_a")


def test_journal_batch_atomicity_export_and_restore(tmp_path):
    ctx = context()
    journal = tmp_path / "shadow.sqlite"
    created = store.initialize(journal, *ctx)
    assert created["payload"]["head_sha256"] == ledger.GENESIS
    with pytest.raises(FileExistsError):
        store.initialize(journal, *ctx)
    bad = [exposure(ctx, "a"), exposure(ctx, "a")]
    with pytest.raises(audit.AuditError):
        store.append_batch(journal, *ctx, ledger.GENESIS, bad)
    empty = store.export(journal, *ctx, ledger.GENESIS)
    assert empty["payload"]["events"] == []
    batch = [exposure(ctx, "a"), exposure(ctx, "b"),
             prediction(ctx, "a"), prediction(ctx, "b")]
    saved = store.append_batch(journal, *ctx, ledger.GENESIS, batch)
    expected_head = saved["payload"]["head_sha256"]
    assert saved["payload"]["event_count"] == 4
    with pytest.raises(audit.AuditError, match="head"):
        store.append_batch(journal, *ctx, ledger.GENESIS, [outcome("a")])
    exported = store.export(journal, *ctx, expected_head)
    assert exported["payload"]["events"] == saved["payload"]["added_events"]
    assert store.verify_export(*ctx, expected_head, exported, exported["sha256"])
    restored = store.restore_new(tmp_path / "restored.sqlite", *ctx, expected_head,
                                 exported, exported["sha256"])
    assert restored == exported
    assert not exported["payload"]["publication_safe"]


def test_journal_stale_concurrent_writer_cannot_append(tmp_path):
    ctx = context()
    journal = tmp_path / "shadow.sqlite"
    store.initialize(journal, *ctx)
    def write(unit):
        try:
            return store.append_batch(journal, *ctx, ledger.GENESIS, [exposure(ctx, unit)])
        except audit.AuditError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ("a", "b")))
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    winner = winners[0]["payload"]["head_sha256"]
    assert store.export(journal, *ctx, winner)["payload"]["checkpoint"]["payload"]["event_count"] == 1


def test_journal_tampering_and_insecure_path_fail_closed(tmp_path):
    ctx = context()
    journal = tmp_path / "shadow.sqlite"
    store.initialize(journal, *ctx)
    batch = store.append_batch(journal, *ctx, ledger.GENESIS, [exposure(ctx, "a")])
    pinned = batch["payload"]["head_sha256"]
    with sqlite3.connect(journal) as conn:
        conn.execute("UPDATE shadow_events SET payload = ? WHERE sequence=1", ("{}",))
    with pytest.raises(audit.AuditError):
        store.export(journal, *ctx, pinned)
    if os.name == "posix":
        os.chmod(journal, 0o644)
        with pytest.raises(audit.AuditError):
            store.export(journal, *ctx, pinned)
    alias = tmp_path / "alias.sqlite"
    try:
        alias.symlink_to(journal)
    except OSError:
        return
    with pytest.raises(audit.AuditError):
        store.export(alias, *ctx, pinned)
