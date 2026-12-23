"""Simultaneous paired routing contrasts and evaluator-family dropout tests.

The input cell bounds already cover every frozen joint-output cell.
Linear contrasts of the same unknown event count retain the dependence
between alternative policies, instead of subtracting independently
constructed intervals for policy risks. No extra confidence budget is
claimed for the cell-derived projections. Family dropout is a frozen
deterministic synthetic stress test, not an observed outage experiment.
"""
from collections import Counter
from fractions import Fraction
from itertools import combinations

from . import oversight_audit as audit
from . import oversight_panel_protocol as protocol
from . import oversight_panel_analysis as analysis

SCHEMA = "protected-panel-contrasts/1"
MAX_CONTRASTS = 120
MAX_DROPOUT_SCENARIOS = 40


def _coefficient(row, left, right, endpoint):
    """Return a,b for a*K+b, where K is cell reference-event count."""
    N = row["population"]
    if endpoint == "missed_event":
        return int(right == "auto_clear") - int(left == "auto_clear"), 0
    if endpoint == "false_flag":
        diff = int(right == "auto_flag") - int(left == "auto_flag")
        return -diff, diff*N
    if endpoint == "event_routed_to_review":
        return int(right == "physician_review") - int(left == "physician_review"), 0
    raise audit.AuditError("unknown panel contrast endpoint")


def _contrast(cells, left, right, endpoint, logical=False):
    key = "known_label_logical_event_count_range" if logical else "simultaneous_event_count_range"
    lo = hi = 0
    for row in cells:
        a, b = _coefficient(row, left(row), right(row), endpoint)
        x, y = row[key]
        lo += min(a*x+b, a*y+b)
        hi += max(a*x+b, a*y+b)
    return [lo, hi]


def _transition(cells, left, right):
    counts = Counter()
    for row in cells:
        counts[(left(row), right(row))] += row["population"]
    return [{"left_route": a, "right_route": b, "population": counts[a,b]}
            for a in protocol.ROUTES for b in protocol.ROUTES]


def _compare(cells, N, left, right, left_id, right_id):
    endpoints = []
    for endpoint in ("missed_event", "false_flag", "event_routed_to_review"):
        bounds = _contrast(cells, left, right, endpoint)
        logical = _contrast(cells, left, right, endpoint, logical=True)
        endpoints.append({
            "endpoint": endpoint,
            "right_minus_left_count_range": bounds,
            "right_minus_left_simultaneous_rate_range": [Fraction(v, N) for v in bounds],
            "right_minus_left_logical_rate_range": [Fraction(v, N) for v in logical],
            "confidence_and_logical_conflict": bounds[0] > logical[1] or bounds[1] < logical[0],
        })
    review_change = sum(r["population"] * (
        int(right(r) == "physician_review") - int(left(r) == "physician_review")) for r in cells)
    return {
        "left_policy_id": left_id, "right_policy_id": right_id,
        "route_transitions": _transition(cells, left, right),
        "right_minus_left_review_fraction": Fraction(review_change, N),
        "paired_endpoint_contrasts": endpoints,
        "additional_independent_reference_sample_claimed": False,
        "actual_labor_savings_established": False,
    }


def _dropout(cells, N, policy, evaluators, family):
    failed = sorted(key for key in policy["evaluator_ids"]
                    if evaluators[key]["provider_family_id"] == family)
    if not failed:
        return None
    def normal(row):
        return protocol.route(policy, evaluators, row["outputs"])
    def failed_route(row):
        outputs = dict(row["outputs"])
        for key in failed:
            outputs[key] = "abstain"
        return protocol.route(policy, evaluators, outputs)
    projection = _compare(cells, N, normal, failed_route,
                          policy["policy_id"], "simulated-family-dropout")
    count = sum(r["population"] for r in cells if failed_route(r) == "auto_clear")
    # All labels are the original clinical target references. A dropout
    # only changes a routing input; it does not simulate changes to
    # actual candidate output, clinician behavior or patient outcomes.
    missed = analysis._endpoint(cells, lambda r: failed_route(r) == "auto_clear", N)
    prior_flags_lost = sum(r["population"] for r in cells
                          if normal(r) == "auto_flag" and failed_route(r) != "auto_flag")
    return {
        "policy_id": policy["policy_id"], "provider_family_id": family,
        "failed_evaluator_ids": failed, "simulated_input_replacement": "abstain",
        "hypothetical_auto_clear_population": count,
        "hypothetical_auto_clear_missed_events": missed,
        "prior_auto_flags_lost": prior_flags_lost,
        "paired_change_from_normal": projection,
        "observed_outage_test": False,
        "clinical_outcomes_recomputed": False,
        "deployment_authorized": False,
    }


def analyze(plan, expected_plan, draw, expected_draw, evaluators,
            panel, expected_panel, reviews):
    """Replay the same evidence; enumerate all frozen policy contrasts.

    The policies are fixed in the panel plan before reference exposure.
    Dropout scenarios are deterministically all single provider-family
    replacements by abstentions. We do not optimize or choose a winning
    policy on these labels. All comparisons retain the full denominator.
    """
    base = analysis.analyze(plan, expected_plan, draw, expected_draw, evaluators,
                            panel, expected_panel, reviews)
    locked = protocol.verify(plan, expected_plan, evaluators, panel, expected_panel)
    p = base["payload"]
    cells = p["joint_cells"]
    N = p["eligible_units"]
    mapping = {r["evaluator_id"]: r for r in locked["evaluators"]}
    policies = locked["policies"]
    families = sorted({r["provider_family_id"] for r in locked["evaluators"]})
    audit._require(len(policies)*(len(policies)-1)//2 <= MAX_CONTRASTS,
                   "too many policy contrasts")
    audit._require(sum(len({mapping[k]["provider_family_id"] for k in row["evaluator_ids"]})
                       for row in policies if row["mode"] != "review_all") <= MAX_DROPOUT_SCENARIOS,
                   "too many dropout scenarios")
    contrasts = []
    for left, right in combinations(policies, 2):
        def l(row):
            return protocol.route(left, mapping, row["outputs"])
        def r(row):
            return protocol.route(right, mapping, row["outputs"])
        contrasts.append(_compare(cells, N, l, r, left["policy_id"], right["policy_id"]))
    dropouts = []
    for policy in policies:
        if policy["mode"] == "review_all":
            continue
        for family in families:
            result = _dropout(cells, N, policy, mapping, family)
            if result is not None:
                dropouts.append(result)
    return audit._seal(SCHEMA, audit._fraction({
        "panel_analysis_sha256": base["sha256"],
        "panel_plan_sha256": expected_panel, "draw_sha256": expected_draw,
        "eligible_units": N, "policy_contrasts": contrasts,
        "single_family_dropout_scenarios": dropouts,
        "conflicting_cell_evidence": p["conflicting_cell_evidence"],
        "simultaneous_cell_bounds_reused": True,
        "provider_family_independence_assumed": False,
        "policy_selected_using_reference_labels": False,
        "actual_operational_resilience_established": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, evaluators,
                  panel, expected_panel, reviews, supplied, expected_report):
    audit._open(supplied, SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, evaluators,
                      panel, expected_panel, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(supplied),
                   "panel contrast report does not replay")
    return True
