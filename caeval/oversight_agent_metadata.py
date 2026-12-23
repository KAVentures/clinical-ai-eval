"""Restricted aggregate projection for the existing native live agent broker.

The caller is the native grant broker, not an arbitrary supplied actor.
The broker checks the bearer grant, workspace, generation, expiry,
revocation and call budget, before and after this calculation. This
module independently checks the active account and limits operator
visibility to their own associations. It never includes native plan
identifiers, association/job identifiers, package or scope digests,
clinical labels, result payloads, native suite names, target names,
reviewer details or free text.
"""
from collections import Counter

from . import institution_access as access
from . import buyer_plan
from . import oversight_audit as audit
from . import oversight_institution_store as store
from . import oversight_institution_inventory as inventory

TOOL = "clinical_eval_protected_replay_summary"
SCHEMA = "protected-live-replay-aggregate/1"
ASSOCIATION_STATES = (
    "awaiting_independent_acknowledgement", "acknowledged_metadata_only",
    "native_scope_stale", "withdrawn", "metadata_unavailable",
)
COMPUTATION_STATES = (
    "recomputed", "inputs_pending", "dependency_not_recomputed",
    "input_or_computation_rejected", "result_size_limit",
)


def role(conn, owner):
    row = conn.execute("SELECT role,enabled FROM users WHERE id=?", (owner,)).fetchone()
    if not row or not row["enabled"] or row["role"] not in ("admin", "operator"):
        raise access.AccessDenied("active restricted replay metadata account required")
    return row["role"]


def _empty(visibility):
    return {
        "schema": SCHEMA, "visibility": visibility,
        "association_counts": {k:0 for k in ASSOCIATION_STATES},
        "current_acknowledged_job_counts": {k:0 for k in COMPUTATION_STATES},
        "visible_associations": 0, "current_acknowledged_jobs": 0,
        "source_packages_replayed": False, "scientific_success_inferred": False,
        "canonical_requirements_satisfied": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }


def validate(data):
    """Strict allowlist and algebraic count checks before releasing data."""
    expected = _empty("own_associations")
    audit._fields(data, expected, "invalid protected aggregate fields")
    audit._require(data["schema"] == SCHEMA and
                   data["visibility"] in ("own_associations", "workspace_associations"),
                   "invalid protected aggregate scope")
    for field in ("association_counts", "current_acknowledged_job_counts"):
        audit._fields(data[field], expected[field], "unexpected aggregate count keys")
        for value in data[field].values():
            audit._integer(value, 0, store.MAX_ASSOCIATIONS*60)
    n = audit._integer(data["visible_associations"], 0, store.MAX_ASSOCIATIONS)
    jobs = audit._integer(data["current_acknowledged_jobs"], 0, store.MAX_ASSOCIATIONS*60)
    audit._require(sum(data["association_counts"].values()) == n and
                   sum(data["current_acknowledged_job_counts"].values()) == jobs and
                   jobs <= 60*data["association_counts"]["acknowledged_metadata_only"],
                   "inconsistent aggregate count totals")
    for key, value in expected.items():
        if type(value) is bool:
            audit._require(data[key] is False, "aggregate claims unauthorized evidence status")
    return data


def aggregate(directory, owner):
    """Compute bounded current metadata counts for one native grant owner.

    An administrator receives workspace aggregate counts; an operator
    receives only their own. An observer or reviewer cannot access
    this scope. For a stale native plan, historical associations are
    counted as stale, not current jobs. Integrity failure is rejected
    by the inventory check rather than returning falsely empty data.
    """
    with access.db(directory) as conn:
        conn.execute("BEGIN")
        active_role = role(conn, owner)
        out = _empty("workspace_associations" if active_role == "admin" else "own_associations")
        verified = inventory.inspect_connection(conn)["payload"]
        if not verified["association_count"]:
            return validate(out)
        if active_role == "admin":
            stored = conn.execute(
                "SELECT * FROM protected_replay_associations ORDER BY digest").fetchall()
        else:
            stored = conn.execute(
                "SELECT * FROM protected_replay_associations WHERE owner=? ORDER BY digest",
                (owner,)).fetchall()
        plans = {}
        states = Counter()
        jobs = Counter()
        for row in stored:
            plan_id = row["buyer_plan_id"]
            if plan_id not in plans:
                try:
                    historical = buyer_plan.load(directory, plan_id, include_freshness=False)
                except (ValueError, RuntimeError, OSError, TypeError, KeyError):
                    plans[plan_id] = (False, None)
                else:
                    plans[plan_id] = store._current(directory, historical, plan_id)
            current, native = plans[plan_id]
            if native is None:
                states["metadata_unavailable"] += 1
                continue
            try:
                view = store._view_row(conn, row, native, current)
            except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError):
                states["metadata_unavailable"] += 1
                continue
            status = view["association_status"]
            audit._require(status in ASSOCIATION_STATES, "unexpected protected association state")
            states[status] += 1
            from . import oversight_native_custody_holds as holds
            if status == "acknowledged_metadata_only" and not holds.blocks_sharing(
                    view.get("federation_custody_reviews",[])):
                for job in view["handoff"]["payload"]["job_associations"]:
                    value = job["computation_status"]
                    audit._require(value in COMPUTATION_STATES,
                                   "unexpected protected computation state")
                    jobs[value] += 1
        out.update(
            association_counts={k:states[k] for k in ASSOCIATION_STATES},
            current_acknowledged_job_counts={k:jobs[k] for k in COMPUTATION_STATES},
            visible_associations=len(stored), current_acknowledged_jobs=sum(jobs.values()))
        return validate(out)
