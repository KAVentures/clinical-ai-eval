"""Prespecified shadow-outcome statistical signals at fixed site-window looks.

This is not an operational alert dispatcher or a clinical safety decision.
It computes exact upper-tail binomial tests under the EXPLICIT assumption
that a prospectively fixed number of ordered eligible episodes has binary
endpoint indicators with conditional event probability at most a specified
null risk. Independent Bernoulli observations with risk <= p0 suffice,
but are not established by distinct pseudonyms. Missing references are
coded as zero ONLY for this one-sided increase-detection test, never for
risk estimation. A non-signal cannot establish safety.
"""
from collections import Counter
from datetime import timedelta
from fractions import Fraction
from math import comb

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_protocol as protocol
from . import oversight_shadow_ledger as ledger
from . import oversight_shadow_report as report

PLAN_SCHEMA = "protected-shadow-signal-plan/1"
REPORT_SCHEMA = "protected-shadow-signal-report/1"
MAX_TESTS = 100
MAX_N = 1000  # exact rational JSON remains below Python's default digit limit
SCALE = 10000
MAX_DELAY = 31 * 86400


def upper_tail(n, k, p_bp):
    """Exact P(Bin(n, p_bp/10000) >= k), as a rational.

    Integer numerator/denominator arithmetic avoids numerical underflow
    and boundary rounding. The term recurrence remains integer because
    it is algebraically identical to the next binomial numerator term.
    Complexity is O(n-k+1) big-integer operations; n is bounded.
    """
    n = audit._integer(n, 1, MAX_N)
    k = audit._integer(k, 0, n)
    p_bp = audit._integer(p_bp, 0, SCALE)
    if k == 0:
        return Fraction(1)
    if p_bp == 0:
        return Fraction(0)
    if p_bp == SCALE:
        return Fraction(1)
    q = SCALE - p_bp
    term = comb(n, k) * p_bp ** k * q ** (n - k)
    total = term
    for j in range(k, n):
        num = term * (n - j) * p_bp
        den = (j + 1) * q
        term, remainder = divmod(num, den)
        audit._require(remainder == 0, "internal nonintegral binomial recurrence")
        total += term
    return Fraction(total, SCALE ** n)


def _test_id(expected_protocol, site, window):
    return audit._hash("protected-shadow-signal-test/1",
                       [expected_protocol, site, window])


def _test(p, expected_protocol, raw):
    audit._fields(raw, ("site_id", "window_index", "null_risk_bp",
                        "alpha_bp", "analysis_delay_seconds",
                        "conditional_risk_assumption_sha256"),
                  "invalid shadow signal test")
    site = audit._token(raw["site_id"])
    by_site = {r["site_id"]: r for r in p["sites"]}
    audit._require(site in by_site, "unknown shadow signal site")
    window = audit._integer(raw["window_index"], 0, p["windows"] - 1)
    quota = by_site[site]["window_expected_exposures"][window]
    audit._require(quota is not None, "signal test requires fixed exposure quota")
    n = audit._integer(quota, 1, MAX_N)
    delay = audit._integer(raw["analysis_delay_seconds"], 0, MAX_DELAY)
    dates = protocol.window_deadlines(p, window)
    cutoff = max(dates["feed_due"], dates["all_outcomes_grace_end"]) + timedelta(seconds=delay)
    return {
        "test_id": _test_id(expected_protocol, site, window),
        "site_id": site, "window_index": window, "planned_n": n,
        "null_risk_bp": audit._integer(raw["null_risk_bp"], 0, SCALE - 1),
        "alpha_bp": audit._integer(raw["alpha_bp"], 1, 2500),
        "analysis_delay_seconds": delay,
        "conditional_risk_assumption_sha256": audit._digest(
            raw["conditional_risk_assumption_sha256"]),
        "fixed_cutoff_at": protocol.format_time(cutoff),
    }


def freeze(snapshot, expected_snapshot, locked, expected_protocol, spec):
    """Lock a family of fixed, one-sided looks before any outcomes.

    Each site/window with a prospectively specified quota must have
    exactly one test. Site/windows without a quota remain descriptive.
    The total error budget is shared using Bonferroni, so no independence
    between tests is required. There is no adaptive rerun, additional
    look, or claim about clinical thresholds in this research sidecar.
    """
    p = protocol.verify(snapshot, expected_snapshot, locked, expected_protocol)
    audit._fields(spec, ("signal_family_id", "signal_protocol_sha256",
                         "family_alpha_bp", "tests"), "invalid shadow signal plan")
    expected = {(r["site_id"], i) for r in p["sites"]
                for i, n in enumerate(r["window_expected_exposures"]) if n is not None}
    audit._require(1 <= len(expected) <= MAX_TESTS, "unsupported fixed test roster size")
    rows = [_test(p, expected_protocol, r) for r in audit._array(
        spec["tests"], len(expected), len(expected))]
    rows.sort(key=lambda r: (r["fixed_cutoff_at"], r["site_id"], r["window_index"]))
    actual = {(r["site_id"], r["window_index"]) for r in rows}
    audit._require(actual == expected and len(actual) == len(rows),
                   "incomplete or duplicated fixed signal test roster")
    alpha = audit._integer(spec["family_alpha_bp"], 1, 2500)
    consumed = sum(r["alpha_bp"] for r in rows)
    audit._require(consumed <= alpha, "signal family alpha budget exceeded")
    return audit._seal(PLAN_SCHEMA, {
        "protocol_sha256": expected_protocol,
        "signal_family_id": audit._token(spec["signal_family_id"]),
        "signal_protocol_sha256": audit._digest(spec["signal_protocol_sha256"]),
        "family_alpha_bp": alpha, "allocated_alpha_bp": consumed,
        "tests": rows, "method": "fixed_look_exact_binomial_upper_tail_bonferroni",
        "null_assumptions_independently_verified": False,
        "automatic_alert_delivery_authorized": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def _verify(snapshot, expected_snapshot, locked, expected_protocol, plan, expected_plan):
    p = audit._open(plan, PLAN_SCHEMA, expected_plan)
    fields = ("signal_family_id", "signal_protocol_sha256", "family_alpha_bp", "tests")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid signal plan envelope")
    keys = ("site_id", "window_index", "null_risk_bp", "alpha_bp",
            "analysis_delay_seconds", "conditional_risk_assumption_sha256")
    raw = {k: p[k] for k in fields}
    raw["tests"] = [{k: r[k] for k in keys} for r in p["tests"]]
    rebuilt = freeze(snapshot, expected_snapshot, locked, expected_protocol, raw)
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "signal plan does not replay")
    return p


def _checkpoints(tests, checkpoints):
    expected = {r["test_id"]: r for r in tests}
    rows = {}
    for raw in audit._array(checkpoints, len(expected)):
        audit._fields(raw, ("test_id", "fixed_cutoff_at", "head_sha256",
                            "custody_basis_sha256"), "invalid fixed-cutoff checkpoint")
        key = audit._digest(raw["test_id"])
        audit._require(key in expected and key not in rows, "unknown or duplicate checkpoint")
        audit._require(raw["fixed_cutoff_at"] == expected[key]["fixed_cutoff_at"],
                       "checkpoint cutoff differs from frozen analysis time")
        rows[key] = {
            "test_id": key, "fixed_cutoff_at": raw["fixed_cutoff_at"],
            "head_sha256": audit._digest(raw["head_sha256"]),
            "custody_basis_sha256": audit._digest(raw["custody_basis_sha256"]),
        }
    return rows


def _empty(test, state, checkpoint, status, reasons):
    return {
        **test, "status": status, "reason_codes": reasons,
        "fixed_cutoff_head_sha256": state.head if state is not None else None,
        "supplied_checkpoint": checkpoint,
        "registered_n": None, "definite_events": None, "unknown_references": None,
        "exact_upper_tail_p_value": None,
        "nominal_threshold_crossed": None,
        "null_assumptions_independently_verified": False,
        "signal_establishes_clinical_harm": False,
        "no_signal_establishes_safety": False,
        "automatic_alert_delivery_authorized": False,
    }


def _assess(state, test, checkpoint):
    if checkpoint is None:
        return _empty(test, state, checkpoint, "fixed_checkpoint_missing",
                      ["independently_retained_fixed_cutoff_head_required"])
    if checkpoint["head_sha256"] != state.head:
        return _empty(test, state, checkpoint, "fixed_checkpoint_mismatch",
                      ["pinned_head_does_not_match_cutoff_prefix"])
    now = identity.timestamp(test["fixed_cutoff_at"])
    site_id, window = test["site_id"], test["window_index"]
    rows = [report._episode(ep, state.p, now) for ep in state.episodes.values()
            if ep["site_id"] == site_id and ep["window"] == window]
    summary = report._window(state, state.sites[site_id], window, rows, now)
    groups = {r["patient_group_key"] for r in rows}
    counts = summary["registered_frame"]
    n, k, unknown = (counts["registered_episodes"], counts["known_reference_events"],
                     counts["unknown_reference_labels"])
    reasons = []
    if not summary["complete_feed_attestation_matches_count_and_roster"]:
        reasons.append("eligible_feed_not_reconciled")
    if n != test["planned_n"] or summary["source_expected_exposures"] != test["planned_n"]:
        reasons.append("fixed_exposure_count_mismatch")
    if not summary["all_outcome_grace_periods_elapsed"]:
        reasons.append("outcome_grace_not_elapsed")
    if n != len(groups):
        reasons.append("repeated_patient_group_within_test")
    # Cross-window/site repeats among the already registered exposures
    # are an additional conservative blocker. No future repeat can be
    # known at this frozen cutoff. External independence remains essential.
    if any(len(state.patient_groups[g]) > 1 for g in groups):
        reasons.append("repeated_patient_group_in_observed_study")
    if summary["concern_count"]:
        reasons.append("noninterference_or_identity_concern_reported")
    if summary["prediction_integrity_gap_counts"]:
        reasons.append("prediction_integrity_gaps_present")
    if summary["reference_resolution_counts"].get("reference_blinding_not_attested", 0):
        reasons.append("reference_blinding_gap_present")
    if reasons:
        result = _empty(test, state, checkpoint, "not_assessable", sorted(set(reasons)))
        result.update(registered_n=n, definite_events=k, unknown_references=unknown)
        return result
    value = upper_tail(n, k, test["null_risk_bp"])
    crossed = value <= Fraction(test["alpha_bp"], SCALE)
    result = _empty(test, state, checkpoint,
                    "assumption_dependent_signal" if crossed else "no_nominal_signal",
                    ["conditional_risk_assumption_not_independently_verified"])
    result.update(registered_n=n, definite_events=k, unknown_references=unknown,
                  exact_upper_tail_p_value=value, nominal_threshold_crossed=crossed)
    return result


def analyze(snapshot, expected_snapshot, locked, expected_protocol, plan,
            expected_plan, events, expected_head, as_of, checkpoints):
    """Evaluate every predeclared test from its exact fixed-cutoff prefix.

    The externally pinned present-day ledger is first replayed in full.
    A second forward pass visits each fixed cutoff once; later labels
    cannot improve or dilute its recorded result. Independently retained
    cutoff heads are mandatory, not inferred from the current ledger.
    A future or missing test remains present in the complete inventory.

    Statistical rationale: under the fixed-n conditional null, the
    sum of true binary events is stochastically dominated by Bin(n,p0)
    (induction or sequential uniform coupling). Correctly identified
    event labels with unknown labels replaced by zero are pathwise <=
    the true event count, hence a conservative upper-tail rejection.
    Bonferroni over frozen tests controls familywise error conditional
    on those assumptions and genuine fixed chronology. A missing signal
    is NOT a confidence bound or proof of low harm.
    """
    p = _verify(snapshot, expected_snapshot, locked, expected_protocol, plan, expected_plan)
    full = ledger.replay(snapshot, expected_snapshot, locked, expected_protocol,
                         events, expected_head)
    now = identity.timestamp(as_of)
    audit._require(now >= full.last_at, "as-of precedes pinned ledger")
    pins = _checkpoints(p["tests"], checkpoints)
    state = ledger.State(full.p, expected_protocol)
    index = 0
    results = []
    for test in p["tests"]:
        cutoff = identity.timestamp(test["fixed_cutoff_at"])
        pin = pins.get(test["test_id"])
        if now < cutoff:
            audit._require(pin is None, "checkpoint supplied for future fixed look")
            results.append(_empty(test, None, None, "not_due", ["fixed_cutoff_in_future"]))
            continue
        while index < len(events) and identity.timestamp(
                events[index]["payload"]["recorded_at"]) <= cutoff:
            state.apply(events[index])
            index += 1
        results.append(_assess(state, test, pin))
    statuses = Counter(r["status"] for r in results)
    signals = [r["test_id"] for r in results if r["nominal_threshold_crossed"] is True]
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "shadow_protocol_sha256": expected_protocol,
        "signal_plan_sha256": expected_plan, "current_ledger_head_sha256": expected_head,
        "as_of": as_of, "family_alpha": Fraction(p["family_alpha_bp"], SCALE),
        "allocated_alpha": Fraction(p["allocated_alpha_bp"], SCALE),
        "test_count": len(results), "test_status_counts": dict(sorted(statuses.items())),
        "fixed_test_results": results, "nominal_signal_test_ids": signals,
        "all_planned_tests_assessable": all(
            r["nominal_threshold_crossed"] is not None for r in results),
        "unknown_references_treated_as_zero_only_for_upper_tail_signal": True,
        "risk_estimates_or_safety_bounds_provided": False,
        "null_assumptions_independently_verified": False,
        "fixed_cutoff_custody_independently_verified": False,
        "automatic_alert_delivery_authorized": False,
        "operational_monitoring_replaced": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(snapshot, expected_snapshot, locked, expected_protocol, plan,
                  expected_plan, events, expected_head, as_of, checkpoints,
                  result, expected_result):
    audit._open(result, REPORT_SCHEMA, expected_result)
    rebuilt = analyze(snapshot, expected_snapshot, locked, expected_protocol, plan,
                      expected_plan, events, expected_head, as_of, checkpoints)
    audit._require(audit._canonical(rebuilt) == audit._canonical(result),
                   "shadow signal report does not replay")
    return True
