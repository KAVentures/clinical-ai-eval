"""Preregistered multiple-endpoint protected audit research dossier.

The family is a thin coordinator over existing protected-audit calculations.
It binds the complete roster of research propositions before seed reveal,
allocates a total familywise error budget across them, and recomputes every
supplied result rather than accepting a claimed favorable summary.

This is not a canonical clinical claim graph, clinical approval, or an
authorization boundary. All data are opaque research artifacts. The
institution must establish external chronology, eligibility, valid clinical
references and a separately approved endpoint-specific protocol.
"""
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_model_assisted as assisted
from . import oversight_sequential as sequential

PLAN_SCHEMA = "protected-inference-family-plan/1"
REPORT_SCHEMA = "protected-inference-family-report/1"
METHODS = frozenset(("fixed", "sequential", "model_assisted"))
MAX_MEMBERS = 20
MAX_FRAME_COPIES = 40_000
MAX_REVIEW_COPIES = 180_000
SCALE = 10_000


def _member(raw):
    audit._fields(raw, ("member_id", "method", "plan", "plan_sha256",
                        "protocol", "protocol_sha256"), "invalid family member")
    key = audit._token(raw["member_id"])
    method = raw["method"]
    audit._require(isinstance(method, str) and method in METHODS,
                   "unsupported family analysis method")
    expected = audit._digest(raw["plan_sha256"])
    plan = audit.verify_plan(raw["plan"], expected)
    protocol_sha = raw["protocol_sha256"]
    if method == "fixed":
        audit._require(raw["protocol"] is None and protocol_sha is None,
                       "fixed member must not provide another protocol")
        consumed = plan["alpha_basis_points"]
    elif method == "sequential":
        protocol_sha = audit._digest(protocol_sha)
        verified = sequential._verify_plan(
            raw["plan"], expected, raw["protocol"], protocol_sha)
        consumed = verified["spent_alpha_basis_points"]
    else:
        protocol_sha = audit._digest(protocol_sha)
        verified = assisted._verify(
            raw["plan"], expected, raw["protocol"], protocol_sha)
        consumed = sum(verified[name + "_alpha_bp"]
                       for name in ("direct", "difference", "poststratified"))
    audit._require(1 <= consumed <= plan["alpha_basis_points"],
                   "member exceeds its base plan alpha")
    return {
        "member_id": key,
        "method": method,
        "plan_sha256": expected,
        "protocol_sha256": protocol_sha,
        "scope_sha256": plan["scope_sha256"],
        "endpoint_id": plan["endpoint_id"],
        "study_id": plan["study_id"],
        "eligible_units": len(plan["frame"]),
        "maximum_probability_units": sum(
            r["sample_size"] for r in plan["strata"]),
        "maximum_discovery_units": plan["discovery_budget"],
        "base_plan_alpha_basis_points": plan["alpha_basis_points"],
        "family_allocated_alpha_basis_points": consumed,
        "ceiling_basis_points": plan["ceiling_basis_points"],
    }


def freeze(spec, members):
    """Lock all endpoints, methods, base plans and allocated error budget.

    A member is a complete base plan plus independently pinned digest,
    with an optional method-specific protocol and digest. The same
    study may reuse a cohort across multiple endpoints; union-bound
    multiplicity control does not require independent studies. The
    total of the actual member method alpha allocations must not exceed
    the family budget. This does not account for unregistered analyses.
    """
    audit._fields(spec, ("family_id", "purpose_sha256",
                         "family_alpha_basis_points", "member_ids"),
                  "invalid inference family spec")
    expected = sorted(audit._token(key) for key in audit._array(
        spec["member_ids"], MAX_MEMBERS, 1))
    audit._require(len(set(expected)) == len(expected),
                   "duplicate prespecified member")
    entries = [_member(raw) for raw in audit._array(
        members, len(expected), len(expected))]
    entries.sort(key=lambda row: row["member_id"])
    audit._require([row["member_id"] for row in entries] == expected,
                   "family roster differs from prespecified member IDs")
    # Disallow duplicate analysis identity, which could give a misleading
    # impression of replicated or independent evidence.
    identities = [(r["plan_sha256"], r["method"], r["protocol_sha256"])
                  for r in entries]
    audit._require(len(set(identities)) == len(identities),
                   "duplicate analysis identity in family")
    audit._require(sum(r["eligible_units"] for r in entries) <= MAX_FRAME_COPIES,
                   "family frame-copy budget exceeds limit")
    total = sum(r["family_allocated_alpha_basis_points"] for r in entries)
    alpha = audit._integer(spec["family_alpha_basis_points"], 1, 2500)
    audit._require(total <= alpha, "familywise alpha budget exceeded")
    return audit._seal(PLAN_SCHEMA, {
        "family_id": audit._token(spec["family_id"]),
        "purpose_sha256": audit._digest(spec["purpose_sha256"]),
        "family_alpha_basis_points": alpha,
        "allocated_alpha_basis_points": total,
        "unallocated_alpha_basis_points": alpha - total,
        "members": entries,
        "scope_and_endpoint_specific": True,
        "no_independence_assumption_between_members": True,
        "decision_grade": False,
    })


def _verify(family, expected_family, members):
    payload = audit._open(family, PLAN_SCHEMA, expected_family)
    audit._require(isinstance(payload, dict) and isinstance(
        payload.get("members"), list), "invalid family plan")
    spec = {key: payload[key] for key in (
        "family_id", "purpose_sha256", "family_alpha_basis_points")
        if key in payload}
    spec["member_ids"] = [row.get("member_id") if isinstance(row, dict)
                          else None for row in payload["members"]]
    rebuilt = freeze(spec, members)
    audit._require(audit._canonical(rebuilt) == audit._canonical(family),
                   "family plan does not replay")
    return payload


def _fraction(value):
    audit._fields(value, ("numerator", "denominator"), "invalid rate")
    n, d = value["numerator"], value["denominator"]
    audit._require(type(n) is int and type(d) is int and d > 0,
                   "invalid rational rate")
    return Fraction(n, d)


def _inputs(member, raw):
    audit._fields(raw, ("member_id", "status", "draw", "draw_sha256",
                        "reviews", "schedule", "schedule_sha256", "snapshots"),
                  "invalid family result input")
    audit._require(raw["member_id"] == member["member_id"],
                   "family member identity mismatch")
    state = raw["status"]
    audit._require(isinstance(state, str) and state in (
        "not_started", "available"), "unsupported family member status")
    evidence = ("draw", "draw_sha256", "reviews", "schedule",
                "schedule_sha256", "snapshots")
    if state == "not_started":
        audit._require(all(raw[k] is None for k in evidence),
                       "not-started member must not hide supplied evidence")
        return 0
    audit._require(raw["draw"] is not None, "missing available member draw")
    audit._digest(raw["draw_sha256"])
    if member["method"] == "sequential":
        audit._require(raw["reviews"] is None and raw["schedule"] is not None,
                       "sequential member requires schedule and snapshots")
        audit._digest(raw["schedule_sha256"])
        snapshots = audit._array(raw["snapshots"], sequential.MAX_LOOKS, 1)
        size = 0
        for snap in snapshots:
            audit._require(isinstance(snap, dict) and
                           isinstance(snap.get("reviews"), list),
                           "invalid sequential snapshot")
            size += len(snap["reviews"])
        return size
    audit._require(raw["schedule"] is None and raw["schedule_sha256"] is None
                   and raw["snapshots"] is None and isinstance(raw["reviews"], list),
                   "fixed or assisted member requires review rows only")
    return len(raw["reviews"])


def _fixed(member, raw):
    result = audit.analyze(member["plan"], member["plan_sha256"],
                           raw["draw"], raw["draw_sha256"], raw["reviews"])
    p = result["payload"]
    rate = p["finite_frame_inference"]["conservative_upper_rate"]
    lower = _fraction(p["all_reviewed_units_logical_rate_range"][0])
    known_upper = _fraction(rate)
    conflict = p["known_events_conflict_with_statistical_bound"]
    return result, known_upper, lower, conflict, True


def _sequential(member, raw):
    result = sequential.analyze(
        member["plan"], member["plan_sha256"], raw["draw"], raw["draw_sha256"],
        member["protocol"], member["protocol_sha256"], raw["schedule"],
        raw["schedule_sha256"], raw["snapshots"])
    p = result["payload"]
    upper = _fraction(p["simultaneous_upper_rate_across_completed_looks"])
    lower = _fraction(p["latest_deterministic_known_event_rate"])
    return result, upper, lower, lower > upper, p["all_planned_looks_completed"]


def _assisted(member, raw):
    result = assisted.analyze(
        member["plan"], member["plan_sha256"], raw["draw"], raw["draw_sha256"],
        member["protocol"], member["protocol_sha256"], raw["reviews"])
    p = result["payload"]
    interval = p["metrics"]["simultaneous_intersection_confidence_range"]
    upper = _fraction(interval[1]) if interval is not None else None
    lower = _fraction(p["all_known_labels_logical_rate_range"][0])
    return result, upper, lower, p["known_labels_conflict_with_intersection"], True


def _result(entry, member, raw):
    ceiling = Fraction(entry["ceiling_basis_points"], SCALE)
    result = {
        **entry,
        "prespecified_ceiling": ceiling,
        "source_report_sha256": None,
        "upper_rate": None,
        "known_lower_rate": None,
        "all_planned_looks_completed": None,
        "arithmetic_status": "not_assessed",
        "decision_grade": False,
    }
    if raw["status"] == "not_started":
        return result, None
    methods = {"fixed": _fixed, "sequential": _sequential,
               "model_assisted": _assisted}
    report, upper, lower, conflict, completed = methods[entry["method"]](
        member, raw)
    if conflict or upper is None:
        status = "conflicting_evidence_requires_investigation"
    elif lower > ceiling:
        status = "known_events_above_ceiling"
    elif upper > ceiling:
        status = "insufficient_to_bound_at_ceiling"
    elif not completed:
        status = "interim_bound_at_or_below_ceiling_not_final"
    else:
        status = "arithmetic_bound_at_or_below_ceiling"
    result.update({
        "source_report_sha256": report["sha256"],
        "upper_rate": upper,
        "known_lower_rate": lower,
        "all_planned_looks_completed": completed,
        "arithmetic_status": status,
    })
    return result, report


def analyze(family, expected_family, members, inputs):
    """Recompute all supplied family member analyses with no omitted slots.

    Each member must appear once. Explicit not-started members remain in
    the complete inventory and prevent an all-members arithmetic
    statement. Partial sequential results remain interim. No comparison
    of unlike endpoints, patient populations, or scope is made. The
    family does not pool events or denominators across members.

    If each fixed, sequential or assisted analysis has its stated
    marginal coverage guarantee and all plans were locked independently
    of reference outcomes, the union bound gives simultaneous coverage
    across the prespecified family using the sum of member alpha budgets.
    This remains conditional on all method-specific assumptions, and is
    not a medical recommendation or authorization.
    """
    locked = _verify(family, expected_family, members)
    roster = {row["member_id"]: row for row in locked["members"]}
    definitions = {row["member_id"]: row for row in members}
    seen = set()
    copies = 0
    normalized = []
    for raw in audit._array(inputs, len(roster), len(roster)):
        audit._require(isinstance(raw, dict), "invalid member input")
        key = audit._token(raw.get("member_id"))
        audit._require(key in roster and key not in seen,
                       "unknown or duplicate member input")
        seen.add(key)
        copies += _inputs(roster[key], raw)
        audit._require(copies <= MAX_REVIEW_COPIES,
                       "family review-copy budget exceeds limit")
        normalized.append(raw)
    audit._require(seen == set(roster), "family result roster incomplete")
    summaries = []
    reports = []
    for raw in sorted(normalized, key=lambda row: row["member_id"]):
        key = raw["member_id"]
        row, report = _result(roster[key], definitions[key], raw)
        summaries.append(row)
        reports.append({"member_id": key, "report": report})
    statuses = [row["arithmetic_status"] for row in summaries]
    if "conflicting_evidence_requires_investigation" in statuses:
        overall = "conflicting_member_evidence"
    elif "known_events_above_ceiling" in statuses:
        overall = "at_least_one_member_has_known_events_above_ceiling"
    elif "not_assessed" in statuses:
        overall = "family_incomplete"
    elif "insufficient_to_bound_at_ceiling" in statuses:
        overall = "at_least_one_member_inconclusive"
    elif "interim_bound_at_or_below_ceiling_not_final" in statuses:
        overall = "at_least_one_member_is_interim"
    else:
        overall = "all_members_arithmetic_bounds_at_or_below_respective_ceilings"
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "family_plan_sha256": expected_family,
        "family_id": locked["family_id"],
        "purpose_sha256": locked["purpose_sha256"],
        "family_alpha": Fraction(locked["family_alpha_basis_points"], SCALE),
        "allocated_alpha": Fraction(locked["allocated_alpha_basis_points"], SCALE),
        "member_count": len(summaries),
        "available_member_count": sum(r["source_report_sha256"] is not None
                                      for r in summaries),
        "complete_member_inventory": summaries,
        "restricted_member_reports": reports,
        "arithmetic_family_status": overall,
        "pooled_patient_denominator": None,
        "member_independence_claimed": False,
        "cross_endpoint_ranking_supported": False,
        "unregistered_analysis_coverage_claimed": False,
        "protocol_chronology_verified": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(family, expected_family, members, inputs,
                  report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(family, expected_family, members, inputs)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "family report does not replay")
    return True
