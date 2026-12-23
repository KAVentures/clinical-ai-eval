"""Measured, source-bound workload and independent reference reconciliation.

All units retain their original randomized arm regardless of actual
adherence, crossover, missing work records or missing reference labels.
Time is labor time (sum over operators), not elapsed wall-clock latency.
Costs include maintenance and coordination; an upper cap is an estimand
definition, not an asserted upper bound on the actual unmeasured labor.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_workload_protocol as protocol

SCHEMA = "protected-workload-observation/1"
MAX_SESSIONS = 50000
MAX_SHARED = 5000
MAX_SESSION_SECONDS = 86400
MAX_RAW_SECONDS = 10 ** 10
STATES = frozenset(("complete_attested", "partial", "unavailable"))
ADHERENCE = frozenset(("as_assigned", "crossed_over", "not_delivered", "unknown"))
CATEGORIES = frozenset(("primary_review", "additional_review", "adjudication",
                        "escalation", "context_retrieval", "coordination",
                        "documentation", "policy_maintenance"))
SHARED_CATEGORIES = frozenset(("coordination", "documentation", "policy_maintenance"))


def _enum(value, allowed, message):
    audit._require(isinstance(value, str) and value in allowed, message)
    return value


def _session(row, operators, ids, shared=False):
    audit._fields(row, ("session_id", "operator_id", "target_id", "component",
                        "started_at", "ended_at", "active_seconds",
                        "measurement_source_sha256"), "invalid measured labor session")
    actor = audit._token(row["operator_id"])
    target = audit._token(row["target_id"])
    audit._require(actor in operators and target in ids, "unknown workload actor or target")
    component = _enum(row["component"], SHARED_CATEGORIES if shared else CATEGORIES,
                      "invalid labor component")
    start = identity.timestamp(row["started_at"])
    end = identity.timestamp(row["ended_at"])
    seconds = (end - start).total_seconds()
    audit._require(0 < seconds <= MAX_SESSION_SECONDS, "invalid session duration")
    active = audit._integer(row["active_seconds"], 0, int(seconds))
    return {
        "session_id": audit._token(row["session_id"]), "operator_id": actor,
        "target_id": target, "component": component,
        "started_at": row["started_at"], "ended_at": row["ended_at"],
        "active_seconds": active,
        "measurement_source_sha256": audit._digest(row["measurement_source_sha256"]),
    }


def _unit_status(row, frame, assignments):
    audit._fields(row, ("unit_id", "source_sha256", "measurement_state",
                        "actual_policy_sha256", "adherence", "measurement_basis_sha256",
                        "policy_output_sha256", "output_status"),
                  "invalid unit measurement state")
    key = audit._token(row["unit_id"])
    audit._require(key in frame, "unknown measured unit")
    source = audit._digest(row["source_sha256"])
    audit._require(source == frame[key]["source_sha256"], "measurement source mismatch")
    state = _enum(row["measurement_state"], STATES, "invalid measurement state")
    adherence = _enum(row["adherence"], ADHERENCE, "invalid assignment adherence")
    actual = row["actual_policy_sha256"]
    expected, opposite = assignments[frame[key]["cluster_id"]]
    if adherence == "as_assigned":
        audit._require(audit._digest(actual) == expected, "as-assigned policy mismatch")
    elif adherence == "crossed_over":
        audit._require(audit._digest(actual) == opposite, "crossover policy mismatch")
    else:
        audit._require(actual is None, "undelivered or unknown policy claims identity")
    output_status = _enum(row["output_status"], ("available", "unavailable"),
                          "invalid policy output status")
    output = row["policy_output_sha256"]
    if output_status == "available":
        output = audit._digest(output)
    else:
        audit._require(output is None, "unavailable policy output claims content")
    if adherence == "not_delivered":
        audit._require(output_status == "unavailable", "undelivered policy claims output")
    return {
        "unit_id": key, "source_sha256": source, "measurement_state": state,
        "policy_output_sha256": output, "output_status": output_status,
        "actual_policy_sha256": actual, "adherence": adherence,
        "measurement_basis_sha256": audit._digest(row["measurement_basis_sha256"]),
    }


def _shared_status(row, clusters):
    audit._fields(row, ("cluster_id", "measurement_state", "measurement_basis_sha256"),
                  "invalid shared workload state")
    key = audit._token(row["cluster_id"])
    audit._require(key in clusters, "unknown shared workload cluster")
    return {"cluster_id": key,
            "measurement_state": _enum(row["measurement_state"], STATES,
                                       "invalid shared measurement state"),
            "measurement_basis_sha256": audit._digest(row["measurement_basis_sha256"])}


def _reference(row, frame, status, base, expected_allocation):
    audit._fields(row, ("unit_id", "source_sha256", "allocation_sha256",
                        "reviewer_id", "label", "reference_basis_sha256",
                        "policy_output_sha256", "blinded_attested"), "invalid workload clinical reference")
    key = audit._token(row["unit_id"])
    audit._require(key in frame, "unknown reference unit")
    source = audit._digest(row["source_sha256"])
    audit._require(source == frame[key]["source_sha256"], "reference source mismatch")
    audit._require(audit._digest(row["allocation_sha256"]) == expected_allocation,
                   "reference allocation mismatch")
    output = status[key]
    audit._require(output["output_status"] == "available" and
                   audit._digest(row["policy_output_sha256"]) == output["policy_output_sha256"],
                   "clinical reference not bound to available assigned-policy output")
    actor = audit._token(row["reviewer_id"])
    audit._require(actor in set(base["primary_reviewers"]) | {base["adjudicator"]},
                   "unassigned clinical reference reviewer")
    label = _enum(row["label"], audit.LABELS, "invalid reference label")
    audit._require(type(row["blinded_attested"]) is bool, "explicit blinding attestation required")
    return {
        "unit_id": key, "source_sha256": source, "allocation_sha256": expected_allocation,
        "reviewer_id": actor, "label": label,
        "policy_output_sha256": output["policy_output_sha256"],
        "reference_basis_sha256": audit._digest(row["reference_basis_sha256"]),
        "blinded_attested": row["blinded_attested"],
    }


def _resolve(base, index, unit):
    rows = [index.get((unit, actor)) for actor in base["primary_reviewers"]]
    third = index.get((unit, base["adjudicator"]))
    if third is not None:
        audit._require(all(r is not None for r in rows) and
                       (rows[0]["label"] != rows[1]["label"] or
                        rows[0]["label"] == "indeterminate"),
                       "third reference cannot replace missing or concordant primaries")
    if any(r is None for r in rows):
        return "indeterminate", "missing_primary"
    if not all(r["blinded_attested"] for r in rows + ([third] if third else [])):
        return "indeterminate", "blinding_not_attested"
    if rows[0]["label"] == rows[1]["label"] and rows[0]["label"] != "indeterminate":
        return rows[0]["label"], "primary_agreement"
    if third is None:
        return "indeterminate", "adjudication_pending"
    return third["label"], "third_review" if third["label"] != "indeterminate" else "third_indeterminate"


def _validate_sessions(unit_sessions, shared_sessions):
    by_actor = defaultdict(list)
    ids = set()
    for row in unit_sessions + shared_sessions:
        audit._require(row["session_id"] not in ids, "duplicate labor session ID")
        ids.add(row["session_id"])
        by_actor[row["operator_id"]].append(row)
    for sessions in by_actor.values():
        sessions.sort(key=lambda r: (r["started_at"], r["ended_at"], r["session_id"]))
        previous_end = None
        for row in sessions:
            start = identity.timestamp(row["started_at"])
            end = identity.timestamp(row["ended_at"])
            audit._require(previous_end is None or start >= previous_end,
                           "overlapping sessions double-count operator labor")
            previous_end = end


def freeze(base_plan, expected_base, plan, expected_plan, allocation,
           expected_allocation, raw):
    """Lock a complete measurement-status roster and all observed records.

    Complete-attested state requires external evidence that no labor
    components are missing. Zero recorded sessions can only mean a
    zero-cost observation under that explicit attestation. Shared labor
    is assigned prospectively to a single cluster, not to whichever
    arm performed better. Cross-cluster overhead must be allocated by
    the externally locked cost protocol before recording.
    """
    p, a = protocol.verify_allocation(base_plan, expected_base, plan, expected_plan,
                                      allocation, expected_allocation)
    base = audit.verify_plan(base_plan, expected_base)
    audit._fields(raw, ("observation_protocol_sha256", "unit_statuses",
                        "shared_statuses", "unit_sessions", "shared_sessions",
                        "reference_reviews"), "invalid workload observation specification")
    frame = {r["unit_id"]: r for r in p["units"]}
    clusters = {r["cluster_id"]: r for r in p["clusters"]}
    policies = {"control": p["control_policy_sha256"], "candidate": p["candidate_policy_sha256"]}
    assignments = {r["cluster_id"]: (policies[r["assigned_arm"]],
                                    policies["candidate" if r["assigned_arm"] == "control"
                                             else "control"]) for r in a["clusters"]}
    status = [_unit_status(r, frame, assignments) for r in audit._array(
        raw["unit_statuses"], len(frame), len(frame))]
    status.sort(key=lambda r: r["unit_id"])
    audit._require([r["unit_id"] for r in status] == sorted(frame),
                   "measurement roster missing or duplicated")
    shared = [_shared_status(r, clusters) for r in audit._array(
        raw["shared_statuses"], len(clusters), len(clusters))]
    shared.sort(key=lambda r: r["cluster_id"])
    audit._require([r["cluster_id"] for r in shared] == sorted(clusters),
                   "shared measurement roster missing or duplicated")
    unit_sessions = [_session(r, set(p["operator_ids"]), frame)
                     for r in audit._array(raw["unit_sessions"], MAX_SESSIONS)]
    shared_sessions = [_session(r, set(p["operator_ids"]), clusters, shared=True)
                       for r in audit._array(raw["shared_sessions"], MAX_SHARED)]
    _validate_sessions(unit_sessions, shared_sessions)
    unit_sessions.sort(key=lambda r: r["session_id"])
    shared_sessions.sort(key=lambda r: r["session_id"])
    by_status = {r["unit_id"]: r for r in status}
    refs = [_reference(r, frame, by_status, base, expected_allocation) for r in audit._array(
        raw["reference_reviews"], 3 * len(frame))]
    refs.sort(key=lambda r: (r["unit_id"], r["reviewer_id"]))
    index = {(r["unit_id"], r["reviewer_id"]): r for r in refs}
    audit._require(len(index) == len(refs), "duplicate clinical reference")
    resolutions = {key: (_resolve(base, index, key) if by_status[key]["output_status"] == "available"
                         else ("indeterminate", "policy_output_unavailable")) for key in frame}
    by_unit = defaultdict(list)
    by_cluster = defaultdict(list)
    for r in unit_sessions:
        by_unit[r["target_id"]].append(r)
    for r in shared_sessions:
        by_cluster[r["target_id"]].append(r)
    shared_map = {r["cluster_id"]: r for r in shared}
    for key, row in by_status.items():
        audit._require(row["measurement_state"] != "unavailable" or not by_unit[key],
                       "unavailable unit measurement contains labor sessions")
    for key, row in shared_map.items():
        audit._require(row["measurement_state"] != "unavailable" or not by_cluster[key],
                       "unavailable shared measurement contains labor sessions")
    return audit._seal(SCHEMA, {
        "trial_plan_sha256": expected_plan, "allocation_sha256": expected_allocation,
        "observation_protocol_sha256": audit._digest(raw["observation_protocol_sha256"]),
        "unit_statuses": status, "shared_statuses": shared,
        "unit_sessions": unit_sessions, "shared_sessions": shared_sessions,
        "reference_reviews": refs,
        "reference_resolutions": [{"unit_id": key, "label": value[0], "resolution": value[1]}
                                  for key, value in sorted(resolutions.items())],
        "measurement_source_verified": False,
        "actual_reference_accuracy_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify(base_plan, expected_base, plan, expected_plan, allocation,
           expected_allocation, observations, expected_observations):
    p = audit._open(observations, SCHEMA, expected_observations)
    keys = ("observation_protocol_sha256", "unit_statuses", "shared_statuses",
            "unit_sessions", "shared_sessions", "reference_reviews")
    audit._require(isinstance(p, dict) and all(k in p for k in keys),
                   "invalid workload observation envelope")
    rebuilt = freeze(base_plan, expected_base, plan, expected_plan, allocation,
                     expected_allocation, {k: p[k] for k in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(observations),
                   "workload observations do not replay")
    return p


def project(p, allocation, observations):
    """Compute bounded cluster-average cost and binary event outcome intervals.

    Actual observed total labor is always reported, even above the cap.
    The defined outcome is min(total cluster labor / eligible units,
    cost_cap). An incomplete measurement has unknown additional labor;
    its observed lower bound is clipped only for that estimand.
    """
    by_cluster = defaultdict(list)
    for row in p["units"]:
        by_cluster[row["cluster_id"]].append(row["unit_id"])
    status = {r["unit_id"]: r for r in observations["unit_statuses"]}
    shared = {r["cluster_id"]: r for r in observations["shared_statuses"]}
    refs = {r["unit_id"]: r for r in observations["reference_resolutions"]}
    unit_labor, shared_labor = defaultdict(Counter), defaultdict(Counter)
    for row in observations["unit_sessions"]:
        unit_labor[row["target_id"]][row["component"]] += row["active_seconds"]
    for row in observations["shared_sessions"]:
        shared_labor[row["target_id"]][row["component"]] += row["active_seconds"]
    cap = p["cost_cap_seconds_per_unit"]
    rows = []
    for assign in allocation["clusters"]:
        key = assign["cluster_id"]
        members = by_cluster[key]
        n = len(members)
        component_counts = Counter(shared_labor[key])
        for uid in members:
            component_counts.update(unit_labor[uid])
        observed_seconds = sum(component_counts.values())
        audit._require(observed_seconds <= MAX_RAW_SECONDS, "workload sum exceeds limit")
        complete = shared[key]["measurement_state"] == "complete_attested" and all(
            status[uid]["measurement_state"] == "complete_attested" for uid in members)
        lower = min(Fraction(cap), Fraction(observed_seconds, n))
        upper = lower if complete else Fraction(cap)
        counts = Counter(refs[uid]["label"] for uid in members)
        resolved = Counter(refs[uid]["resolution"] for uid in members)
        adherence = Counter(status[uid]["adherence"] for uid in members)
        rows.append({
            **assign, "eligible_units": n,
            "observed_labor_seconds": observed_seconds,
            "observed_labor_by_component": {k: component_counts[k] for k in protocol.COMPONENTS},
            "observed_shared_labor_seconds": sum(shared_labor[key].values()),
            "all_labor_complete_attested": complete,
            "unit_measurement_state_counts": dict(sorted(Counter(
                status[uid]["measurement_state"] for uid in members).items())),
            "shared_measurement_state": shared[key]["measurement_state"],
            "uncapped_observed_labor_seconds_per_unit": Fraction(observed_seconds, n),
            "capped_labor_seconds_per_unit_range": [lower, upper],
            "actual_observed_cost_exceeds_cap": Fraction(observed_seconds, n) > cap,
            "reference_counts": {k: counts[k] for k in sorted(audit.LABELS)},
            "reference_resolution_counts": dict(sorted(resolved.items())),
            "policy_output_status_counts": dict(sorted(Counter(status[uid]["output_status"]
                                                                for uid in members).items())),
            "residual_event_rate_range": [
                Fraction(counts["event"], n), Fraction(counts["event"] + counts["indeterminate"], n)],
            "adherence_counts": dict(sorted(adherence.items())),
            "actual_policy_crossover_or_nonadherence": adherence["as_assigned"] != n,
        })
    return rows
