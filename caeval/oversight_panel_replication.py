"""Independent-cohort replication of a locked multi-evaluator routing policy.

This is a research coordinator over the protected panel engine, not a new
clinical claim authority. Every external cohort, source roster and policy
is frozen before its reference results are opened. Exact declared
patient/content/lineage overlaps are rejected, but pseudonym consistency,
actual cohort independence, clinical comparability, and real-world
generalization require independent verification.
"""
from collections import Counter
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_panel_protocol as protocol
from . import oversight_panel_analysis as analysis

SCHEMA = "protected-panel-replication-plan/1"
REPORT_SCHEMA = "protected-panel-replication-report/1"
MAX_MEMBERS = 12
MAX_UNITS_TOTAL = 30000
SCALE = 10000
LINK_FIELDS = ("patient_group_sha256", "lineage_sha256", "content_sha256")


def _link(raw, frame):
    audit._fields(raw, ("unit_id", "source_sha256", *LINK_FIELDS),
                  "invalid replication linkage record")
    key = audit._token(raw["unit_id"])
    audit._require(key in frame, "unknown replication linkage unit")
    source = audit._digest(raw["source_sha256"])
    audit._require(source == frame[key]["source_sha256"], "replication source mismatch")
    return {"unit_id": key, "source_sha256": source,
            **{name: audit._digest(raw[name]) for name in LINK_FIELDS}}


def _cohort(raw):
    audit._fields(raw, ("cohort_id", "site_id", "role", "cohort_protocol_sha256",
                        "linkage_protocol_sha256", "plan", "plan_sha256",
                        "evaluators", "panel", "panel_sha256", "links"),
                  "invalid replication cohort")
    role = raw["role"]
    audit._require(isinstance(role, str) and role in ("development", "external"),
                   "unsupported replication cohort role")
    plan_sha = audit._digest(raw["plan_sha256"])
    panel_sha = audit._digest(raw["panel_sha256"])
    base = audit.verify_plan(raw["plan"], plan_sha)
    panel = protocol.verify(raw["plan"], plan_sha, raw["evaluators"],
                            raw["panel"], panel_sha)
    frame = {r["unit_id"]: r for r in base["frame"]}
    links = [_link(r, frame) for r in audit._array(raw["links"], len(frame), len(frame))]
    links.sort(key=lambda r: r["unit_id"])
    audit._require([r["unit_id"] for r in links] == sorted(frame),
                   "replication linkage roster is incomplete or duplicated")
    for field in LINK_FIELDS:
        audit._require(len({r[field] for r in links}) == len(links),
                       "within-cohort patient, content or lineage duplicate")
    return {
        "cohort_id": audit._token(raw["cohort_id"]),
        "site_id": audit._token(raw["site_id"]), "role": role,
        "cohort_protocol_sha256": audit._digest(raw["cohort_protocol_sha256"]),
        "linkage_protocol_sha256": audit._digest(raw["linkage_protocol_sha256"]),
        "base_plan_sha256": plan_sha, "panel_sha256": panel_sha,
        "scope_sha256": base["scope_sha256"], "endpoint_id": base["endpoint_id"],
        "population": len(frame), "alpha_basis_points": base["alpha_basis_points"],
        "base_seed_commitment": base["seed_commitment"],
        "links_sha256": audit._hash("protected-panel-replication-links/1", links),
    }, base, panel, links


def _identity(panel):
    return [{k: r[k] for k in ("evaluator_id", "provider_family_id", "evaluator_sha256")}
            for r in panel["evaluators"]]


def freeze(members, spec):
    """Lock a single selected development policy on all external cohorts.

    The development selection basis is an external pinned receipt; this
    function does not determine whether the selection preceded exposure to
    external labels. Identical evaluator versions and policy semantics
    are required across cohorts. A different target site scope is allowed
    but cannot be assumed transportable merely because the endpoint ID
    matches. Each member's source eligibility and comparator definition
    are bound by its external cohort protocol.
    """
    audit._fields(spec, ("replication_id", "replication_protocol_sha256",
                         "selection_basis_sha256", "comparability_basis_sha256",
                         "shared_linkage_protocol_sha256", "selected_policy_id",
                         "family_alpha_bp", "require_distinct_external_sites"),
                  "invalid replication specification")
    items = [_cohort(r) for r in audit._array(members, MAX_MEMBERS, 3)]
    items.sort(key=lambda t: t[0]["cohort_id"])
    roster = [r for r, _, _, _ in items]
    audit._require(len({r["cohort_id"] for r in roster}) == len(roster),
                   "duplicate replication cohort")
    audit._require(len({r["base_plan_sha256"] for r in roster}) == len(roster),
                   "reused replication plan")
    audit._require(len({r["base_seed_commitment"] for r in roster}) == len(roster),
                   "reused protected sampling seed commitment")
    development = [item for item in items if item[0]["role"] == "development"]
    external = [item for item in items if item[0]["role"] == "external"]
    audit._require(len(development) == 1 and len(external) >= 2,
                   "one development and at least two external cohorts required")
    dev, dev_base, dev_panel, _ = development[0]
    distinct = spec["require_distinct_external_sites"]
    audit._require(type(distinct) is bool, "explicit site replication requirement")
    if distinct:
        sites = {r[0]["site_id"] for r in external}
        audit._require(len(sites) == len(external) and dev["site_id"] not in sites,
                       "external sites must be distinct from each other and development")
    linked_protocol = audit._digest(spec["shared_linkage_protocol_sha256"])
    selected = audit._token(spec["selected_policy_id"])
    dev_policies = {r["policy_id"]: r for r in dev_panel["policies"]}
    audit._require(selected in dev_policies, "selected policy missing in development")
    selected_policy = dev_policies[selected]
    audit._require(selected_policy["mode"] != "review_all",
                   "replication requires a selected selective policy")
    total = sum(r["population"] for r in roster)
    audit._require(total <= MAX_UNITS_TOTAL, "replication roster exceeds limit")
    seen = {k: set() for k in ("source_sha256", *LINK_FIELDS)}
    for row, base, panel, links in items:
        audit._require(row["linkage_protocol_sha256"] == linked_protocol,
                       "cohorts must use the same governed linkage protocol")
        audit._require(base["endpoint_id"] == dev_base["endpoint_id"],
                       "replication endpoint mismatch")
        audit._require(_identity(panel) == _identity(dev_panel),
                       "replication evaluator version or provider grouping differs")
        audit._require(panel["provider_grouping_basis_sha256"] ==
                       dev_panel["provider_grouping_basis_sha256"],
                       "replication provider grouping basis differs")
        policies = {r["policy_id"]: r for r in panel["policies"]}
        audit._require(policies.get(selected) == selected_policy,
                       "selected policy changed across replication cohorts")
        for field in seen:
            current = {r[field] for r in links}
            audit._require(not seen[field] & current,
                           "cross-cohort declared patient, lineage, content or source overlap")
            seen[field].update(current)
    family = audit._integer(spec["family_alpha_bp"], 1, 2500)
    consumed = sum(r[0]["alpha_basis_points"] for r in external)
    audit._require(consumed <= family, "external replication family alpha exceeded")
    return audit._seal(SCHEMA, {
        "replication_id": audit._token(spec["replication_id"]),
        "replication_protocol_sha256": audit._digest(spec["replication_protocol_sha256"]),
        "selection_basis_sha256": audit._digest(spec["selection_basis_sha256"]),
        "comparability_basis_sha256": audit._digest(spec["comparability_basis_sha256"]),
        "shared_linkage_protocol_sha256": linked_protocol,
        "selected_policy_id": selected, "selected_policy": selected_policy,
        "family_alpha_bp": family, "allocated_external_alpha_bp": consumed,
        "require_distinct_external_sites": distinct, "cohorts": roster,
        "endpoint_id": dev_base["endpoint_id"],
        "development_cohort_id": dev["cohort_id"],
        "external_cohort_count": len(external),
        "declared_linkage_overlap_detected": False,
        "actual_independent_replication_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _verify(members, plan, expected_plan):
    p = audit._open(plan, SCHEMA, expected_plan)
    fields = ("replication_id", "replication_protocol_sha256", "selection_basis_sha256",
              "comparability_basis_sha256", "shared_linkage_protocol_sha256",
              "selected_policy_id", "family_alpha_bp", "require_distinct_external_sites")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid replication plan")
    rebuilt = freeze(members, {k: p[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "replication plan does not replay")
    return p


def _frac(value):
    audit._fields(value, ("numerator", "denominator"), "invalid panel rational")
    audit._require(type(value["numerator"]) is int and
                   type(value["denominator"]) is int and value["denominator"] > 0,
                   "invalid rational components")
    return Fraction(value["numerator"], value["denominator"])


def _range(value):
    return [_frac(x) for x in value]


def _results(locked, members, inputs):
    by_id = {r["cohort_id"]: r for r in members}
    expected = {r["cohort_id"]: r for r in locked["cohorts"] if r["role"] == "external"}
    supplied = {}
    for raw in audit._array(inputs, len(expected)):
        audit._fields(raw, ("cohort_id", "draw", "draw_sha256", "reviews"),
                      "invalid replication result input")
        key = audit._token(raw["cohort_id"])
        audit._require(key in expected and key not in supplied,
                       "unknown, development or duplicate external result")
        supplied[key] = raw
    rows = []
    for key, entry in sorted(expected.items()):
        raw = supplied.get(key)
        if raw is None:
            rows.append({**entry, "result_status": "not_submitted",
                         "panel_analysis_sha256": None, "policy_result": None})
            continue
        member = by_id[key]
        calculated = analysis.analyze(member["plan"], member["plan_sha256"],
                                      raw["draw"], raw["draw_sha256"],
                                      member["evaluators"], member["panel"],
                                      member["panel_sha256"], raw["reviews"])
        p = calculated["payload"]
        policy = next(r for r in p["prespecified_policies"]
                      if r["policy_id"] == locked["selected_policy_id"])
        status = "conflicting_evidence" if p["conflicting_cell_evidence"] else (
            "arithmetic_criteria_met" if policy["all_arithmetic_criteria_met"]
            else "arithmetic_criteria_not_met_or_inconclusive")
        rows.append({**entry, "result_status": status,
                     "panel_analysis_sha256": calculated["sha256"],
                     "policy_result": policy})
    return rows


def _mixture(rows, endpoint):
    """Fixed external roster mixture; no site generalization claim.

    A missing cohort contributes its full [0,N] count range. The
    simultaneous site intervals imply this deterministic mixture bound
    under the same assumptions, with no independent site assumption.
    This pooled description never overrides any site-specific failure.
    """
    N = sum(r["population"] for r in rows)
    lower = upper = 0
    by_site = []
    for row in rows:
        result = row["policy_result"]
        n = row["population"]
        if result is None:
            a, b = 0, n
        else:
            a, b = result[endpoint]["simultaneous_count_range"]
        lower += a
        upper += b
        by_site.append([Fraction(a, n), Fraction(b, n)])
    # Site heterogeneity is a range over possible site-level risks,
    # not a model-based between-site variance estimate.
    smallest_possible_max = max(r[0] for r in by_site)
    largest_possible_max = max(r[1] for r in by_site)
    min_possible = min(r[0] for r in by_site)
    max_possible_min = min(r[1] for r in by_site)
    return {
        "eligible_external_units": N,
        "fixed_external_roster_weighted_rate_range": [Fraction(lower, N), Fraction(upper, N)],
        "worst_external_cohort_rate_range": [smallest_possible_max, largest_possible_max],
        "best_external_cohort_rate_range": [min_possible, max_possible_min],
        "possible_between_cohort_rate_spread_upper_bound": largest_possible_max-min_possible,
        "pooled_rate_overrides_site_criteria": False,
        "future_site_risk_established": False,
    }


def analyze(members, plan, expected_plan, inputs):
    p = _verify(members, plan, expected_plan)
    rows = _results(p, members, inputs)
    counts = Counter(r["result_status"] for r in rows)
    complete = counts["not_submitted"] == 0
    all_arithmetic = complete and counts["arithmetic_criteria_met"] == len(rows)
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "replication_plan_sha256": expected_plan, "endpoint_id": p["endpoint_id"],
        "selected_policy_id": p["selected_policy_id"],
        "external_cohort_count": len(rows),
        "submitted_external_cohorts": len(rows)-counts["not_submitted"],
        "external_cohort_status_counts": dict(sorted(counts.items())),
        "external_results": rows,
        "external_family_alpha": Fraction(p["family_alpha_bp"], SCALE),
        "allocated_external_alpha": Fraction(p["allocated_external_alpha_bp"], SCALE),
        "missed_event_external_mixture": _mixture(rows, "auto_clear_missed_events"),
        "false_flag_external_mixture": _mixture(rows, "auto_flag_false_events"),
        "all_external_arithmetic_criteria_met": all_arithmetic,
        "missing_or_unfavorable_cohorts_excluded": False,
        "development_labels_used_for_external_inference": False,
        "actual_independent_replication_verified": False,
        "selection_chronology_independently_verified": False,
        "clinical_comparability_independently_verified": False,
        "policy_transfer_to_unseen_sites_established": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    }))


def verify_report(members, plan, expected_plan, inputs, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(members, plan, expected_plan, inputs)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "external panel replication report does not replay")
    return True
