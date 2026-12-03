"""Protected matched-target version evaluation using independent references.

Unlike paired-evaluator qualification, this compares the clinical outputs
of two target versions on the same eligible independent units. Both arms
are bound before reference exposure, sampled as pairs, and separately
reviewed through opaque arm-blinded assignment identifiers. The result
is finite-frame research under explicit assumptions, not semantic
equivalence, future patient risk, a clinical claim or deployment authority.
"""
from collections import Counter
from fractions import Fraction
from itertools import product
import hashlib
import hmac

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_finite_population as finite

PLAN_SCHEMA = "protected-paired-target-plan/1"
PACKET_SCHEMA = "protected-paired-target-packet/1"
REPORT_SCHEMA = "protected-paired-target-report/1"
ARM_NAMES = ("baseline", "candidate")
OUTCOMES = ((0, 0), (0, 1), (1, 0), (1, 1))
ENDPOINTS = ("baseline_event", "candidate_event", "new_event",
             "repaired_event", "both_event")
COMPARABLE_ROLES = frozenset((
    "population_definition", "site_setting", "language", "modality",
    "clinical_endpoint", "comparator", "clinical_guidelines",
    "reference_protocol", "reference_roster", "sampling_protocol",
    "cohort_manifest", "scoring_implementation",
))
SCALE = 10_000


def _key(key_hex):
    return bytes.fromhex(audit._digest(key_hex))


def key_commitment(key_hex):
    """Commit separately generated random blinding material."""
    return hashlib.sha256(b"protected-paired-target-key/1\x00" +
                          _key(key_hex)).hexdigest()


def _mac(key, domain, value):
    return hmac.new(key, domain.encode("ascii") + b"\x00" +
                    audit._canonical(value), hashlib.sha256).hexdigest()


def _output(raw):
    audit._fields(raw, ("status", "output_sha256", "provenance_sha256"),
                  "invalid paired target output")
    status = raw["status"]
    audit._require(isinstance(status, str) and status in (
        "available", "unavailable"), "invalid target output status")
    content = raw["output_sha256"]
    if status == "available":
        content = audit._digest(content)
    else:
        audit._require(content is None, "unavailable output claims content")
    return {"status": status, "output_sha256": content,
            "provenance_sha256": audit._digest(raw["provenance_sha256"])}


def freeze(plan, expected_plan, baseline, expected_baseline,
           candidate, expected_candidate, spec):
    """Lock the paired output roster, comparison scope, and error budget.

    The base audit's unit source digest is a common case/episode commitment.
    The two output provenance records bind complete version-specific
    response/action artifacts, not just free text. Missing outputs remain
    present in the eligible roster and become unresolved arm references.

    Exact observed equality of clinical definitions and reference
    protocol roles is required for this matched study. External clinical
    applicability, actual execution identity, independent-unit status,
    output authenticity and study chronology still require validation.
    """
    base = audit.verify_plan(plan, expected_plan)
    left = identity.verify(baseline, expected_baseline)
    right = identity.verify(candidate, expected_candidate)
    audit._require(expected_baseline != expected_candidate,
                   "distinct component snapshots required")
    delta = identity.compare(baseline, expected_baseline, candidate, expected_candidate)
    change = delta["payload"]
    audit._require(not (COMPARABLE_ROLES & set(change["potentially_material_roles"])),
                   "matched comparison requires equal known clinical/study roles")
    target_roles = {role for role, group in identity.ROLE_GROUPS.items()
                    if group in ("model", "application", "prompt", "runtime",
                                 "retrieval", "tools", "pipeline", "policy", "workflow")}
    audit._require(not (target_roles & set(change["unresolved_identity_roles"])),
                   "target identity unresolved")
    audit._require(any(r["status"] in ("content_changed", "applicability_changed")
                       and r["role"] in target_roles for r in change["component_deltas"]),
                   "distinct observed target system content required")
    audit._fields(spec, ("comparison_id", "comparison_protocol_sha256",
                         "blinding_key_commitment", "candidate_minus_baseline_margin_bp",
                         "new_event_ceiling_bp", "rows"), "invalid paired target spec")
    protocol = audit._digest(spec["comparison_protocol_sha256"])
    audit._require(protocol == base["scope_sha256"],
                   "base audit scope must bind the paired comparison protocol")
    frame = {r["unit_id"]: r for r in base["frame"]}
    rows = []
    seen = set()
    for raw in audit._array(spec["rows"], len(frame), len(frame)):
        audit._fields(raw, ("unit_id", "case_source_sha256", "baseline", "candidate"),
                      "invalid paired target row")
        key = audit._token(raw["unit_id"])
        audit._require(key in frame and key not in seen,
                       "duplicate or unknown paired unit")
        source = audit._digest(raw["case_source_sha256"])
        audit._require(source == frame[key]["source_sha256"], "paired case source mismatch")
        seen.add(key)
        rows.append({"unit_id": key, "case_source_sha256": source,
                     "baseline": _output(raw["baseline"]),
                     "candidate": _output(raw["candidate"])})
    rows.sort(key=lambda r: r["unit_id"])
    audit._require(seen == set(frame), "paired target frame incomplete")
    return audit._seal(PLAN_SCHEMA, {
        "base_plan_sha256": expected_plan,
        "baseline_snapshot_sha256": expected_baseline,
        "candidate_snapshot_sha256": expected_candidate,
        "baseline_scope_sha256": left["scope_sha256"],
        "candidate_scope_sha256": right["scope_sha256"],
        "comparison_id": audit._token(spec["comparison_id"]),
        "comparison_protocol_sha256": protocol,
        "endpoint_id": base["endpoint_id"],
        "blinding_key_commitment": audit._digest(spec["blinding_key_commitment"]),
        "candidate_minus_baseline_margin_bp": audit._integer(
            spec["candidate_minus_baseline_margin_bp"], -SCALE, SCALE),
        "new_event_ceiling_bp": audit._integer(spec["new_event_ceiling_bp"], 0, SCALE),
        "candidate_absolute_ceiling_bp": base["ceiling_basis_points"],
        "rows": rows,
        "component_delta_sha256": delta["sha256"],
        "matched_roles": sorted(COMPARABLE_ROLES),
        "actual_execution_identity_authenticated": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def _verify(plan, expected_plan, baseline, expected_baseline,
            candidate, expected_candidate, paired, expected_paired):
    p = audit._open(paired, PLAN_SCHEMA, expected_paired)
    keys = ("comparison_id", "comparison_protocol_sha256", "blinding_key_commitment",
            "candidate_minus_baseline_margin_bp", "new_event_ceiling_bp", "rows")
    audit._require(isinstance(p, dict) and all(k in p for k in keys),
                   "invalid paired target envelope")
    rebuilt = freeze(plan, expected_plan, baseline, expected_baseline,
                     candidate, expected_candidate, {k: p[k] for k in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(paired),
                   "paired target plan does not replay")
    return p


def _material(plan, expected_plan, draw, expected_draw, baseline,
              expected_baseline, candidate, expected_candidate,
              paired, expected_paired, key_hex):
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    p = _verify(plan, expected_plan, baseline, expected_baseline,
                candidate, expected_candidate, paired, expected_paired)
    audit._require(hmac.compare_digest(key_commitment(key_hex),
                                       p["blinding_key_commitment"]),
                   "blinding key commitment mismatch")
    audit._require(not hmac.compare_digest(_key(key_hex), audit._seed(drawn["seed_reveal"])),
                   "blinding key must differ from the revealed sampling seed")
    key = _key(key_hex)
    # Pair membership and arm identities are restricted to the custodian.
    # Both assignment ID and source commitment are keyed and domain
    # separated. Raw case/output digests do not appear in reviewer packets.
    frame = {r["unit_id"]: r for r in base["frame"]}
    arm_map = {}
    by_assignment = {}
    audit_units, discovery = audit._selection(drawn)
    selected = audit_units | discovery
    for row in p["rows"]:
        pair_id = row["unit_id"]
        if pair_id not in selected:
            continue
        for arm in ARM_NAMES:
            output = row[arm]
            if output["status"] != "available":
                continue
            binding = [expected_paired, expected_draw, pair_id, arm,
                       row["case_source_sha256"], output["output_sha256"],
                       output["provenance_sha256"]]
            assignment = _mac(key, "protected-paired-target-assignment/1", binding)
            source = _mac(key, "protected-paired-target-source/1", binding)
            audit._require(assignment not in by_assignment, "opaque assignment collision")
            record = {
                "unit_id": assignment, "source_sha256": source,
                "pair_id": pair_id, "arm": arm, "stratum_id": frame[pair_id]["stratum_id"],
                "case_source_sha256": row["case_source_sha256"],
                "output_sha256": output["output_sha256"],
                "output_provenance_sha256": output["provenance_sha256"],
            }
            arm_map[(pair_id, arm)] = record
            by_assignment[assignment] = record
    # The canonical audit review index handles distinct primaries,
    # missing reviews, source binding and third-reader eligibility.
    # It sees only opaque available arm assignments; unavailable output
    # arms are propagated as unknown at the pair-level analysis.
    arm_spec = {
        **base,
        "frame": [{"unit_id": x["unit_id"], "source_sha256": x["source_sha256"]}
                  for x in by_assignment.values()],
    }
    arm_draw = {
        "audit": [{"unit_ids": [x["unit_id"] for x in by_assignment.values()
                                if x["pair_id"] in audit_units]}],
        "discovery_unit_ids": [x["unit_id"] for x in by_assignment.values()
                               if x["pair_id"] in discovery],
    }
    return base, drawn, p, arm_spec, arm_draw, arm_map, by_assignment


def _packet(material, expected_draw, expected_paired, key_hex, reviewer_id, reviews):
    base, _, p, arm_spec, arm_draw, _, by_assignment = material
    reviewer = audit._token(reviewer_id)
    audit._require(reviewer in set(base["primary_reviewers"]) | {base["adjudicator"]},
                   "unknown paired reviewer")
    index = audit._index_reviews(arm_spec, arm_draw, expected_draw, reviews)
    assignments = []
    for assignment in sorted(by_assignment):
        if (assignment, reviewer) in index:
            continue
        if reviewer == base["adjudicator"] and not audit._needs_adjudication([
                index.get((assignment, reader)) for reader in base["primary_reviewers"]]):
            continue
        assignments.append(assignment)
    # Use the independent secret, not the public audit seed, for order.
    # This avoids a predictable pair/arm ordering. A real application
    # must also strip metadata and separate clinical source material.
    ordered = audit._permutation(assignments, _key(key_hex),
                                 ["paired-target-packet", expected_paired,
                                  expected_draw, reviewer])
    return audit._seal(PACKET_SCHEMA, {
        "draw_sha256": expected_draw, "comparison_sha256": expected_paired,
        "comparison_protocol_sha256": p["comparison_protocol_sha256"],
        "endpoint_id": base["endpoint_id"], "reviewer_id": reviewer,
        "assignments": [{"unit_id": assignment,
                         "source_sha256": by_assignment[assignment]["source_sha256"]}
                        for assignment in ordered],
        "operator_must_enforce_external_content_blinding": True,
    })


def packet(plan, expected_plan, draw, expected_draw, baseline, expected_baseline,
           candidate, expected_candidate, paired, expected_paired, key_hex,
           reviewer_id, reviews):
    material = _material(plan, expected_plan, draw, expected_draw,
                         baseline, expected_baseline, candidate, expected_candidate,
                         paired, expected_paired, key_hex)
    return _packet(material, expected_draw, expected_paired, key_hex,
                   reviewer_id, reviews)


def resolve_packet(plan, expected_plan, draw, expected_draw,
                   baseline, expected_baseline, candidate, expected_candidate,
                   paired, expected_paired, key_hex, reviewer_id, reviews,
                   supplied_packet, expected_packet):
    """Restricted operator lookup of exactly currently assigned arm sources.

    This contains arm identity and must NEVER be sent to a reviewer.
    A caller needs authenticated access to the actual case/output vault
    and must strip identifying metadata before delivering source content.
    """
    material = _material(plan, expected_plan, draw, expected_draw,
                         baseline, expected_baseline, candidate, expected_candidate,
                         paired, expected_paired, key_hex)
    audit._open(supplied_packet, PACKET_SCHEMA, expected_packet)
    rebuilt = _packet(material, expected_draw, expected_paired, key_hex,
                      reviewer_id, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(supplied_packet),
                   "paired reviewer packet stale or altered")
    index = material[-1]
    return audit._seal("protected-paired-target-restricted-resolution/1", {
        "packet_sha256": expected_packet, "comparison_sha256": expected_paired,
        "reviewer_id": reviewer_id,
        "source_records": [index[r["unit_id"]] for r in rebuilt["payload"]["assignments"]],
        "restricted_custodian_only": True, "reviewer_delivery_authorized": False,
        "decision_grade": False,
    })


def _possibilities(value):
    if value == "event":
        return (1,)
    if value == "non_event":
        return (0,)
    return (0, 1)


def _indicator(endpoint, x, y):
    if endpoint == "baseline_event":
        return x
    if endpoint == "candidate_event":
        return y
    if endpoint == "new_event":
        return int(x == 0 and y == 1)
    if endpoint == "repaired_event":
        return int(x == 1 and y == 0)
    if endpoint == "both_event":
        return int(x == 1 and y == 1)
    raise audit.AuditError("unknown paired endpoint")


def _labels(base, arm_spec, arm_map, index, pair_id):
    values = {}
    for arm in ARM_NAMES:
        assignment = arm_map.get((pair_id, arm))
        if assignment is None:
            values[arm] = ("indeterminate", "output_unavailable")
        else:
            values[arm] = audit._resolve(arm_spec, index, assignment["unit_id"])
    return values


def _paired_values(labels, endpoint):
    values = [_indicator(endpoint, x, y)
              for x, y in product(_possibilities(labels["baseline"][0]),
                                  _possibilities(labels["candidate"][0]))]
    return min(values), max(values)


def _signed_values(labels):
    values = [y - x for x, y in product(_possibilities(labels["baseline"][0]),
                                       _possibilities(labels["candidate"][0]))]
    return min(values), max(values)


def _count_bounds(N, selected, labels, endpoint, alpha):
    rows = [_paired_values(labels[key], endpoint) for key in selected]
    n = len(rows)
    low = sum(r[0] for r in rows)
    high = sum(r[1] for r in rows)
    return {
        "population": N, "sampled_pairs": n, "definite_events": low,
        "possible_events": high, "unresolved_indicator_pairs": high - low,
        "lower_count": N - finite.upper_event_count(N, n, n - low, alpha),
        "upper_count": finite.upper_event_count(N, n, high, alpha),
        "weighted_estimated_count_range": [Fraction(N * low, n), Fraction(N * high, n)],
    }


def _interval(cells, N):
    return [Fraction(sum(row[key] for row in cells), N)
            for key in ("lower_count", "upper_count")]


def _difference(a, b):
    return [a[0] - b[1], a[1] - b[0]]


def _interpret(interval, logical, ceiling):
    if interval is None or interval[1] < logical[0] or interval[0] > logical[1]:
        return "conflicting_evidence_requires_investigation"
    if logical[0] > ceiling:
        return "known_lower_bound_above_ceiling"
    if interval[1] <= ceiling:
        return "arithmetic_upper_bound_at_or_below_ceiling"
    return "insufficient_to_bound_at_ceiling"


def analyze(plan, expected_plan, draw, expected_draw,
            baseline, expected_baseline, candidate, expected_candidate,
            paired, expected_paired, key_hex, reviews):
    """Bound paired new, repaired, marginal and joint event rates exactly.

    Each binary endpoint is an indicator on a fixed independent pair.
    Inverting hypergeometric tails at alpha/(2*strata*endpoints) yields
    simultaneous two-sided count bounds. Missing labels expand each
    indicator's observed count range; no independence between endpoints
    or between baseline/candidate labels is assumed. The signed difference
    equals new-event rate minus repaired-event rate and also candidate
    minus baseline marginal rate. Intersect these simultaneously valid
    difference intervals, preserving contradictions. The discovery
    sample is never used to tighten confidence intervals.
    """
    base, drawn, p, arm_spec, arm_draw, arm_map, _ = _material(
        plan, expected_plan, draw, expected_draw, baseline, expected_baseline,
        candidate, expected_candidate, paired, expected_paired, key_hex)
    index = audit._index_reviews(arm_spec, arm_draw, expected_draw, reviews)
    probability, discovery = audit._selection(drawn)
    selected = probability | discovery
    labels = {key: _labels(base, arm_spec, arm_map, index, key) for key in selected}
    N = len(base["frame"])
    alpha = Fraction(base["alpha_basis_points"], SCALE)
    tail = alpha / (2 * len(drawn["audit"]) * len(ENDPOINTS))
    endpoints = []
    intervals = {}
    logical = {}
    for endpoint in ENDPOINTS:
        cells = [{"stratum_id": row["stratum_id"], **_count_bounds(
            row["population"], row["unit_ids"], labels, endpoint, tail)}
                 for row in drawn["audit"]]
        ci = _interval(cells, N)
        vals = [_paired_values(labels[key], endpoint) for key in selected]
        known_low = sum(r[0] for r in vals)
        known_high = sum(r[1] for r in vals) + N - len(selected)
        known = [Fraction(known_low, N), Fraction(known_high, N)]
        intervals[endpoint], logical[endpoint] = ci, known
        estimate = [sum((r["weighted_estimated_count_range"][i] for r in cells),
                        Fraction(0)) / N for i in range(2)]
        endpoints.append({
            "endpoint": endpoint, "strata": cells, "simultaneous_rate_range": ci,
            "design_weighted_estimate_range": estimate,
            "all_reviewed_pairs_logical_rate_range": known,
            "known_labels_conflict_with_bound": ci[1] < known[0] or ci[0] > known[1],
            "discovery_definite_events": sum(
                _paired_values(labels[key], endpoint)[0] for key in discovery),
            "discovery_possible_events": sum(
                _paired_values(labels[key], endpoint)[1] for key in discovery),
        })
    signed_marginal = _difference(intervals["candidate_event"], intervals["baseline_event"])
    signed_transition = _difference(intervals["new_event"], intervals["repaired_event"])
    lo = max(Fraction(-1), signed_marginal[0], signed_transition[0])
    hi = min(Fraction(1), signed_marginal[1], signed_transition[1])
    signed = [lo, hi] if lo <= hi else None
    vals = [_signed_values(labels[key]) for key in selected]
    signed_logical = [Fraction(sum(r[0] for r in vals) - (N - len(selected)), N),
                      Fraction(sum(r[1] for r in vals) + (N - len(selected)), N)]
    # Pair-level signed point estimate retains logical bounds on each
    # incomplete pair; no independently sampled arm denominator.
    point = [Fraction(0), Fraction(0)]
    for row in drawn["audit"]:
        pair_vals = [_signed_values(labels[key]) for key in row["unit_ids"]]
        for j in range(2):
            point[j] += Fraction(row["population"] * sum(v[j] for v in pair_vals),
                                 N * row["sample_size"])
    margin = Fraction(p["candidate_minus_baseline_margin_bp"], SCALE)
    new_ceiling = Fraction(p["new_event_ceiling_bp"], SCALE)
    absolute = Fraction(p["candidate_absolute_ceiling_bp"], SCALE)
    conflicts = [r["endpoint"] for r in endpoints if r["known_labels_conflict_with_bound"]]
    if signed is None or signed[1] < signed_logical[0] or signed[0] > signed_logical[1]:
        conflicts.append("candidate_minus_baseline")
    assessments = {
        "candidate_absolute_risk": _interpret(intervals["candidate_event"],
                                               logical["candidate_event"], absolute),
        "candidate_minus_baseline": _interpret(signed, signed_logical, margin),
        "new_event_risk": _interpret(intervals["new_event"], logical["new_event"], new_ceiling),
    }
    if conflicts:
        overall = "conflicting_evidence_requires_investigation"
    elif any(x == "known_lower_bound_above_ceiling" for x in assessments.values()):
        overall = "at_least_one_known_lower_bound_above_ceiling"
    elif all(x == "arithmetic_upper_bound_at_or_below_ceiling" for x in assessments.values()):
        overall = "all_prespecified_arithmetic_bounds_at_or_below_ceilings"
    else:
        overall = "insufficient_to_bound_all_prespecified_endpoints"
    def summary(ids):
        states = {arm: Counter(labels[key][arm][1] for key in ids) for arm in ARM_NAMES}
        transitions = Counter((labels[key]["baseline"][0], labels[key]["candidate"][0])
                              for key in ids)
        return {
            "selected_pairs": len(ids),
            "fully_resolved_pairs": sum(
                all(labels[key][arm][0] != "indeterminate" for arm in ARM_NAMES)
                for key in ids),
            "unresolved_pairs": sum(
                any(labels[key][arm][0] == "indeterminate" for arm in ARM_NAMES)
                for key in ids),
            "arm_resolution_states": {arm: dict(sorted(c.items()))
                                      for arm, c in states.items()},
            "observed_transition_counts": [
                {"baseline_label": x, "candidate_label": y, "pairs": n}
                for (x, y), n in sorted(transitions.items())],
        }
    review_rows = [index[key] for key in sorted(index)]
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "base_plan_sha256": expected_plan, "draw_sha256": expected_draw,
        "paired_target_plan_sha256": expected_paired,
        "baseline_snapshot_sha256": expected_baseline,
        "candidate_snapshot_sha256": expected_candidate,
        "comparison_protocol_sha256": p["comparison_protocol_sha256"],
        "endpoint_id": base["endpoint_id"], "eligible_independent_pairs": N,
        "probability": summary(probability), "discovery": summary(discovery),
        "alpha": alpha, "per_endpoint_stratum_tail_alpha": tail,
        "endpoint_bounds": endpoints,
        "candidate_minus_baseline_marginal_difference_range": signed_marginal,
        "candidate_minus_baseline_transition_difference_range": signed_transition,
        "candidate_minus_baseline_simultaneous_intersection": signed,
        "candidate_minus_baseline_all_reviewed_logical_range": signed_logical,
        "candidate_minus_baseline_estimate_range": point,
        "candidate_minus_baseline_margin": margin,
        "new_event_ceiling": new_ceiling,
        "candidate_absolute_ceiling": absolute,
        "arithmetic_endpoint_statuses": assessments,
        "arithmetic_status": overall,
        "conflicting_endpoints": sorted(set(conflicts)),
        "reference_resolution": [
            {"pair_id": key,
             **{arm: {"label": labels[key][arm][0], "resolution": labels[key][arm][1]}
                for arm in ARM_NAMES}} for key in sorted(selected)],
        "review_records_sha256": audit._hash("protected-paired-target-reviews/1", review_rows),
        "submitted_arm_reviews": len(review_rows),
        "self_reported_review_seconds": sum(r["duration_seconds"] for r in review_rows),
        "discovery_used_for_probability_inference": False,
        "separate_arm_independence_assumed": False,
        "fresh_untouched_external_cohort_validated": False,
        "actual_target_execution_attested": False,
        "clinical_evidence_transferred": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw,
                  baseline, expected_baseline, candidate, expected_candidate,
                  paired, expected_paired, key_hex, reviews, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw,
                      baseline, expected_baseline, candidate, expected_candidate,
                      paired, expected_paired, key_hex, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "paired target report does not replay")
    return True
