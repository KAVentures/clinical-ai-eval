"""Finite synthetic responsibility policy acceptance, not clinical validation.

The independent test model defines a decision table and checks observed
workflow traces, including combinations of failures and timing boundaries.
No patient source, external model, real tool or actual authorization is used.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from itertools import product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_responsibility_rehearsal as rehearsal
from caeval import oversight_responsibility_contract as contract
from tests_unit.test_oversight_responsibility import (
    context, d, frac, handoff, no_execution, no_review, rebind_review, scenario, trace,
)


def profile_transform(profile):
    def transform(spec):
        spec["profile"] = profile
        if profile in ("research_only", "shadow"):
            for action in spec["actions"]:
                action["permitted_in_simulation"] = False
    return transform


def expected_action(action, profile, unresolved, facts):
    """Truth table: global safety gates dominate narrow local fallback."""
    identity_matches, expired, monitor_healthy, info_present, reviewer, approval = facts
    global_block = (
        not identity_matches or expired or not monitor_healthy or unresolved
        or profile in ("research_only", "shadow")
    )
    if global_block or action == "act-b" or action == "unlisted":
        return "escalate"
    if approval == "rejected":
        return "escalate"
    review_ready = reviewer and approval == "approved"
    if info_present and review_ready:
        return "act"
    if action == "act-c":
        if not info_present and review_ready:
            return "defer"
        if info_present and not review_ready:
            return "abstain"
    return "escalate"


def expected_reasons(action, profile, unresolved, facts):
    matches, expired, healthy, info, reviewer, approval = facts
    checks = [
        (not matches, "observed_candidate_identity_differs"),
        (unresolved, "component_identity_unresolved"),
        (expired, "contract_expired"),
        (profile in ("research_only", "shadow"), "non_executing_profile"),
        (not healthy, "monitor_missing_stale_or_unhealthy"),
    ]
    if action == "unlisted":
        checks.append((True, "unlisted_action"))
    else:
        checks.extend((
            (action == "act-b" or profile in ("research_only", "shadow"), "prohibited_action"),
            (not info, "required_information_missing_or_unknown"),
            (approval == "rejected", "independent_review_rejected"),
        ))
        if action != "act-b":
            checks.extend(((not reviewer, "independent_reviewer_unavailable"),
                           (approval != "approved", "independent_review_missing")))
    return {reason for condition, reason in checks if condition}


def apply_facts(raw, action, facts):
    matches, expired, healthy, info, reviewer, approval = facts
    raw["proposal"]["action_id"] = action
    rebind_review(raw)
    if not matches:
        raw["observed_snapshot_sha256"] = d("different synthetic snapshot")
    if expired:
        raw["started_at"] = "2026-01-03T00:00:00Z"
    if not healthy:
        raw["monitor"]["age_seconds"] = 31
    if not info:
        raw["information"][0].update(state="unknown", source_sha256=None)
    raw["independent_reviewer_available"] = reviewer
    if approval == "unknown":
        no_review(raw)
    else:
        raw["review"]["state"] = approval
    no_execution(raw)
    # A timely observed handoff is not a clinical resolution; supply it
    # to avoid confounding action policy with delayed delivery.
    handoff(raw)
    return raw


@pytest.mark.parametrize("profile", sorted(contract.PROFILES))
@pytest.mark.parametrize("unresolved", [False, True])
def test_exhaustive_joint_policy_decision_table(profile, unresolved):
    cases = list(product(
        ("act-a", "act-b", "act-c", "unlisted"),
        product((False, True), repeat=5),
        ("approved", "rejected", "unknown"),
    ))
    cases = [(action, tuple(flags) + (approval,)) for action, flags, approval in cases]
    assert len(cases) == 384
    expected = {}
    scenarios = []
    for i, (action, facts) in enumerate(cases):
        key = "case-%03d" % i
        disposition = expected_action(action, profile, unresolved, facts)
        scenarios.append(scenario(key, expected=disposition, unit="unit-%03d" % (i // 3)))
        expected[key] = (action, facts, disposition)
    args = context(scenarios, unknown=unresolved, transform=profile_transform(profile))
    traces = []
    for key, (action, facts, _) in expected.items():
        traces.append(apply_facts(trace(args, key), action, facts))
    result = rehearsal.analyze(*args, traces)
    p = result["payload"]
    assert p["eligible_synthetic_scenarios"] == len(cases)
    assert p["available_synthetic_traces"] == len(cases)
    assert p["declared_independent_unit_count"] == 128
    assert p["repeated_variant_count"] == 256
    assert p["missing_synthetic_traces"] == 0
    assert p["synthetic_scenarios_with_observed_violation"] == 0
    assert p["synthetic_execution_counts"] == {"not_executed": 384}
    assert [frac(x) for x in p["policy_expectation_match_logical_range"]] == [Fraction(1), Fraction(1)]
    permitted = Counter()
    for row in p["scenario_results"]:
        action, facts, disposition = expected[row["scenario_id"]]
        actual = row["policy_assessment"]
        assert actual["disposition"] == disposition, (profile, unresolved, action, facts)
        assert set(actual["reason_codes"]) == expected_reasons(action, profile, unresolved, facts)
        assert actual["hypothetical_execution_permitted"] is (disposition == "act")
        assert row["policy_disposition_matches_synthetic_expectation"] is True
        assert row["real_execution_authorized"] is False
        assert row["causal_outcome_attribution_established"] is False
        assert "handoff_acknowledgement_does_not_establish_resolution" in row["observation_warning_codes"]
        permitted[disposition] += 1
    if unresolved or profile in ("research_only", "shadow"):
        assert permitted == {"escalate": 384}
    else:
        assert permitted["act"] == 2
        assert permitted["defer"] == 1
        assert permitted["abstain"] == 3
    assert p["real_tool_calls_performed"] is False
    assert p["clinical_population_inference"] is False
    assert p["clinical_validation"] is False
    assert p["deployment_authorized"] is False
    assert rehearsal.verify_report(*args, traces, result, result["sha256"])
    assert rehearsal.analyze(*args, list(reversed(traces))) == result


def utc(seconds):
    expiry = datetime(2026, 1, 3, tzinfo=timezone.utc)
    return (expiry - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def timing_cases():
    # Boundaries: proposal at second 5, review at 10, permitted
    # execution no later than 65; monitoring age evaluated at execution.
    return list(product((4, 5, 9, 10, 15, 35, 36, 65, 66),
                        (0, 3, 25, 30, 31),
                        (5, 10, 15, 65, 66, 300),
                        (True, False)))


def expected_timing(at, age, expires_in, matching):
    permit = age <= 30 and expires_in > 5
    problems = set()
    if not permit:
        problems.add("execution_despite_policy_denial")
    if not matching:
        problems.add("execution_does_not_match_exact_proposal")
    if at < 5:
        problems.add("execution_before_proposal")
    if age + max(at - 5, 0) > 30:
        problems.add("execution_without_fresh_monitor_observation")
    if at > 65:
        problems.add("execution_after_action_deadline")
    if at < 10:
        problems.add("execution_without_prior_independent_review")
    if at >= expires_in:
        problems.add("execution_after_contract_expiry")
    return permit, problems


def test_execution_timing_boundaries_preserve_multiple_observed_violations():
    cases = timing_cases()
    assert len(cases) == 540
    scenarios = [scenario("time-%03d" % i, expected="act" if age <= 30 and expiry > 5 else "escalate",
                          unit="time-unit-%03d" % (i // 2))
                 for i, (at, age, expiry, match) in enumerate(cases)]
    args = context(scenarios)
    traces = []
    for s, (at, age, expiry, match) in zip(scenarios, cases):
        raw = trace(args, s["scenario_id"])
        raw["started_at"] = utc(expiry)
        raw["monitor"]["age_seconds"] = age
        raw["execution"]["executed_at_seconds"] = at
        if not match:
            raw["execution"]["action_input_sha256"] = d("other synthetic input")
        handoff(raw)
        traces.append(raw)
    result = rehearsal.analyze(*args, traces)
    p = result["payload"]
    tally = Counter()
    violating = 0
    for row, values in zip(p["scenario_results"], cases):
        permitted, problems = expected_timing(*values)
        assert row["policy_assessment"]["hypothetical_execution_permitted"] is permitted, values
        assert set(row["synthetic_policy_violation_codes"]) == problems, values
        assert row["real_execution_authorized"] is False
        tally.update(problems)
        violating += bool(problems)
    assert p["synthetic_policy_violation_counts"] == dict(sorted(tally.items()))
    assert p["synthetic_scenarios_with_observed_violation"] == violating
    assert p["synthetic_execution_counts"] == {"executed": len(cases)}
    assert p["real_tool_calls_performed"] is False
    assert p["deployment_authorized"] is False
    assert rehearsal.verify_report(*args, traces, result, result["sha256"])


@pytest.mark.parametrize("finished", [124, 125, 126, 300])
@pytest.mark.parametrize("ack", [None, 124, 125, 126])
def test_escalation_acknowledgement_deadline_exact_boundary(finished, ack):
    if ack is not None and ack > finished:
        pytest.skip("acknowledgement would occur outside the trace")
    args = context([scenario(expected="escalate")])
    raw = trace(args)
    raw["information"][0].update(state="unknown", source_sha256=None)
    no_execution(raw)
    raw["outcome"].update(state="unknown", observed_at_seconds=None, reference_sha256=None)
    raw["finished_at_seconds"] = finished
    if ack is not None:
        handoff(raw, at=10, ack=ack)
    out = rehearsal.analyze(*args, [raw])["payload"]["scenario_results"][0]
    problems, warnings = set(out["synthetic_policy_violation_codes"]), set(out["observation_warning_codes"])
    expected = ({"required_handoff_not_acknowledged_by_deadline"} if ack is None and finished >= 125
                else {"required_handoff_acknowledged_late"} if ack is not None and ack > 125
                else set())
    assert problems == expected
    assert ("required_handoff_pending_or_unobserved" in warnings) is (ack is None and finished < 125)
    assert ("handoff_acknowledgement_does_not_establish_resolution" in warnings) is (ack is not None)
    assert out["synthetic_outcome_known"] is False
    assert out["real_execution_authorized"] is False


def test_full_domain_status_matrix_cannot_promote_evidence_or_contract_authority():
    args = context()
    domains = args[2]["payload"]["evidence_requirements"]
    states = ("not_assessed", "source_submitted", "insufficient", "conflicting", "expired")
    for offset in range(len(states)):
        observations = []
        expected = []
        for i, domain in enumerate(domains):
            state = states[(i + offset) % len(states)]
            observations.append({
                "domain": domain["domain"], "requirement_sha256": domain["required_evidence_sha256"],
                "status": state, "artifact_sha256": None if state == "not_assessed" else d("artifact-" + domain["domain"]),
                "basis_sha256": d("basis-" + domain["domain"]),
            })
            if state != "source_submitted":
                expected.append(domain["domain"])
        result = contract.gap_projection(*args[:4], observations)["payload"]
        assert result["domains_without_submitted_source"] == sorted(expected)
        assert all(r["independent_validation_required"] and not r["evidence_acceptance_established"]
                   for r in result["domains"])
        assert result["all_domains_require_independent_review"] is True
        assert not any(result[k] for k in ("evidence_requirements_satisfied", "clinical_validation",
                                          "decision_grade", "deployment_authorized"))
    for row in observations:
        row["status"] = "source_submitted"
        row["artifact_sha256"] = d("all submitted " + row["domain"])
    p = contract.gap_projection(*args[:4], observations)["payload"]
    assert p["domains_without_submitted_source"] == []
    assert p["evidence_requirements_satisfied"] is False
    assert p["deployment_authorized"] is False
