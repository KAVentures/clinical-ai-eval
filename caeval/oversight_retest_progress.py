"""Replayable administrative retest progress for one pinned change report.

The canonical institution/version services retain authority. This sidecar
tracks submitted evidence per obligation and per affected historical item,
not whether a clinical or operational test actually passed. Local actor IDs
are assertions, not authentication. No code executes any retest.
"""
from collections import Counter

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_change_impact as impact

PLAN_SCHEMA = "protected-retest-progress-plan/1"
EVENT_SCHEMA = "protected-retest-progress-event/1"
REPORT_SCHEMA = "protected-retest-progress-report/1"
GENESIS = "0" * 64
MAX_SLOTS = 5000
MAX_EVENTS = 20000
MAX_ARTIFACTS = 12
KINDS = frozenset(("start", "submit", "review", "reopen"))
FINDINGS = frozenset(("received_for_external_review", "inadequate", "conflicting"))


def _slot_id(obligation_id, evidence_id):
    return audit._hash("protected-retest-slot/1", [obligation_id, evidence_id])


def freeze(baseline, expected_baseline, candidate, expected_candidate,
           inventory, expected_inventory, report, expected_report, spec):
    """Expand aggregate obligations into individually tracked slots.

    An obligation with several affected evidence items requires one slot
    for each item. A generic/unmapped obligation has one null-item slot.
    A single attached artifact can be cited across slots, but its reuse
    is counted and never interpreted as independent evidence.
    """
    impact.verify_report(baseline, expected_baseline, candidate, expected_candidate,
                         inventory, expected_inventory, report, expected_report)
    audit._fields(spec, ("coordinator_id", "submitter_ids", "reviewer_ids",
                         "tracking_protocol_sha256"), "invalid retest tracking spec")
    coordinator = audit._token(spec["coordinator_id"])
    submitters = sorted(audit._token(x) for x in audit._array(spec["submitter_ids"], 30, 1))
    reviewers = sorted(audit._token(x) for x in audit._array(spec["reviewer_ids"], 30, 1))
    actors = [coordinator] + submitters + reviewers
    audit._require(len(actors) == len(set(actors)), "tracking roles must be segregated")
    p = report["payload"]
    slots = []
    for row in p["retest_obligations"]:
        affected = row["affected_evidence_ids"] or [None]
        for key in affected:
            slots.append({
                "slot_id": _slot_id(row["obligation_id"], key),
                "obligation_id": row["obligation_id"],
                "affected_evidence_id": key,
                "retest_kind": row["retest_kind"],
                "change_group": row["change_group"],
            })
            audit._require(len(slots) <= MAX_SLOTS, "retest slot limit exceeded")
    slots.sort(key=lambda r: r["slot_id"])
    audit._require(len({r["slot_id"] for r in slots}) == len(slots),
                   "duplicate retest slot")
    return audit._seal(PLAN_SCHEMA, {
        "impact_report_sha256": expected_report,
        "baseline_sha256": expected_baseline,
        "candidate_sha256": expected_candidate,
        "candidate_scope_sha256": p["candidate_scope_sha256"],
        "as_of": p["as_of"],
        "coordinator_id": coordinator,
        "submitter_ids": submitters, "reviewer_ids": reviewers,
        "tracking_protocol_sha256": audit._digest(spec["tracking_protocol_sha256"]),
        "slots": slots,
        "actor_authenticity_verified": False,
        "automatic_execution_authorized": False,
        "decision_grade": False,
    })


def _verified_plan(context, tracking, expected_tracking):
    p = audit._open(tracking, PLAN_SCHEMA, expected_tracking)
    keys = ("coordinator_id", "submitter_ids", "reviewer_ids",
            "tracking_protocol_sha256")
    audit._require(isinstance(p, dict) and all(k in p for k in keys),
                   "invalid tracking plan")
    rebuilt = freeze(*context, {k: p[k] for k in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(tracking),
                   "tracking plan does not replay")
    return p


def _event(index, parent, tracking_sha, raw):
    audit._fields(raw, ("kind", "actor_id", "slot_id", "recorded_at", "data"),
                  "invalid retest event")
    kind = raw["kind"]
    audit._require(isinstance(kind, str) and kind in KINDS, "unknown retest event kind")
    identity.timestamp(raw["recorded_at"])
    return audit._seal(EVENT_SCHEMA, {
        "sequence": index, "parent_sha256": parent,
        "tracking_plan_sha256": tracking_sha,
        "kind": kind, "actor_id": audit._token(raw["actor_id"]),
        "slot_id": audit._digest(raw["slot_id"]),
        "recorded_at": raw["recorded_at"], "data": raw["data"],
    })


def _artifact(raw, scope, candidate, started, recorded):
    audit._fields(raw, ("artifact_sha256", "source_scope_sha256",
                        "candidate_sha256", "collected_at", "provenance_sha256"),
                  "invalid retest artifact reference")
    audit._require(audit._digest(raw["source_scope_sha256"]) == scope,
                   "retest artifact scope mismatch")
    audit._require(audit._digest(raw["candidate_sha256"]) == candidate,
                   "retest artifact candidate mismatch")
    at = identity.timestamp(raw["collected_at"])
    audit._require(started <= at <= recorded, "artifact outside retest collection window")
    return {
        "artifact_sha256": audit._digest(raw["artifact_sha256"]),
        "source_scope_sha256": scope, "candidate_sha256": candidate,
        "collected_at": raw["collected_at"],
        "provenance_sha256": audit._digest(raw["provenance_sha256"]),
    }


class _State:
    def __init__(self, plan, expected):
        self.plan = plan
        self.expected = expected
        self.head = GENESIS
        self.count = 0
        self.last_at = identity.timestamp(plan["as_of"])
        self.slots = {row["slot_id"]: {
            "slot": row, "state": "not_started", "attempts": [],
            "active_attempt": None, "events": [],
        } for row in plan["slots"]}

    def apply(self, event):
        p = audit._open(event, EVENT_SCHEMA, event.get("sha256") if isinstance(event, dict) else None)
        keys = ("kind", "actor_id", "slot_id", "recorded_at", "data")
        audit._require(isinstance(p, dict) and all(k in p for k in keys),
                       "invalid progress event payload")
        rebuilt = _event(self.count + 1, self.head, self.expected, {k: p[k] for k in keys})
        audit._require(audit._canonical(rebuilt) == audit._canonical(event),
                       "progress event chain mismatch")
        slot = p["slot_id"]
        audit._require(slot in self.slots, "unknown retest slot")
        at = identity.timestamp(p["recorded_at"])
        audit._require(at >= self.last_at, "progress event chronology reversed")
        state = self.slots[slot]
        kind, actor, data = p["kind"], p["actor_id"], p["data"]
        if kind == "start":
            self._start(state, actor, data, p)
        elif kind == "submit":
            self._submit(state, actor, data, p, at)
        elif kind == "review":
            self._review(state, actor, data, p)
        else:
            self._reopen(state, actor, data, p)
        state["events"].append(event["sha256"])
        self.count += 1
        self.head = event["sha256"]
        self.last_at = at

    def _start(self, state, actor, data, p):
        audit._fields(data, ("work_plan_sha256",), "invalid start record")
        audit._require(actor in self.plan["submitter_ids"] and
                       state["state"] in ("not_started", "reopened"),
                       "invalid slot start or role")
        attempt = {
            "attempt": len(state["attempts"]) + 1,
            "submitter_id": actor, "started_at": p["recorded_at"],
            "work_plan_sha256": audit._digest(data["work_plan_sha256"]),
            "submission": None, "review": None, "reopened": None,
        }
        state["attempts"].append(attempt)
        state["active_attempt"] = attempt
        state["state"] = "in_progress"

    def _submit(self, state, actor, data, p, at):
        audit._fields(data, ("artifacts", "submission_basis_sha256"), "invalid submission")
        attempt = state["active_attempt"]
        audit._require(state["state"] == "in_progress" and attempt is not None
                       and actor == attempt["submitter_id"], "invalid submission role or state")
        artifacts = [_artifact(r, self.plan["candidate_scope_sha256"],
                               self.plan["candidate_sha256"],
                               identity.timestamp(attempt["started_at"]), at)
                     for r in audit._array(data["artifacts"], MAX_ARTIFACTS, 1)]
        artifacts.sort(key=lambda r: r["artifact_sha256"])
        audit._require(len({r["artifact_sha256"] for r in artifacts}) == len(artifacts),
                       "duplicate submission artifact")
        audit._require(audit._canonical(artifacts) == audit._canonical(data["artifacts"]),
                       "submission artifacts must be canonical")
        attempt["submission"] = {
            "recorded_at": p["recorded_at"], "artifacts": artifacts,
            "submission_basis_sha256": audit._digest(data["submission_basis_sha256"]),
            "submission_sha256": audit._hash("protected-retest-submission/1", data),
        }
        state["state"] = "submitted"

    def _review(self, state, actor, data, p):
        audit._fields(data, ("submission_sha256", "finding", "review_basis_sha256"),
                      "invalid review record")
        attempt = state["active_attempt"]
        audit._require(actor in self.plan["reviewer_ids"] and state["state"] == "submitted"
                       and attempt is not None and actor != attempt["submitter_id"],
                       "invalid reviewer or state")
        submission = attempt["submission"]
        audit._require(audit._digest(data["submission_sha256"]) == submission["submission_sha256"],
                       "review not bound to exact submission")
        finding = data["finding"]
        audit._require(isinstance(finding, str) and finding in FINDINGS,
                       "unsupported administrative review finding")
        attempt["review"] = {
            "reviewer_id": actor, "recorded_at": p["recorded_at"],
            "finding": finding, "submission_sha256": submission["submission_sha256"],
            "review_basis_sha256": audit._digest(data["review_basis_sha256"]),
        }
        state["state"] = finding

    def _reopen(self, state, actor, data, p):
        audit._fields(data, ("reopen_basis_sha256",), "invalid reopen record")
        audit._require(actor == self.plan["coordinator_id"] and
                       state["state"] not in ("not_started", "reopened"),
                       "invalid coordinator reopen")
        attempt = state["active_attempt"]
        audit._require(attempt is not None, "missing active attempt")
        attempt["reopened"] = {
            "recorded_at": p["recorded_at"],
            "basis_sha256": audit._digest(data["reopen_basis_sha256"]),
            "prior_state": state["state"],
        }
        state["active_attempt"] = None
        state["state"] = "reopened"

    def projection(self):
        rows = []
        reused = Counter()
        for key, state in sorted(self.slots.items()):
            attempt = state["active_attempt"]
            current_artifacts = []
            if attempt is not None and attempt["submission"] is not None:
                current_artifacts = attempt["submission"]["artifacts"]
                for artifact in current_artifacts:
                    reused[artifact["artifact_sha256"]] += 1
            rows.append({
                **state["slot"], "administrative_state": state["state"],
                "attempt_count": len(state["attempts"]),
                "attempt_history": state["attempts"],
                "event_sha256s": state["events"],
                "current_artifact_sha256s": [r["artifact_sha256"] for r in current_artifacts],
                "received_for_external_review": state["state"] == "received_for_external_review",
                "actual_retest_pass_verified": False,
                "clinical_completion_established": False,
            })
        counts = Counter(r["administrative_state"] for r in rows)
        ready = counts["received_for_external_review"]
        return audit._seal(REPORT_SCHEMA, {
            "tracking_plan_sha256": self.expected,
            "impact_report_sha256": self.plan["impact_report_sha256"],
            "candidate_sha256": self.plan["candidate_sha256"],
            "candidate_scope_sha256": self.plan["candidate_scope_sha256"],
            "event_count": self.count, "head_sha256": self.head,
            "last_recorded_at": self.last_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "slot_count": len(rows), "slot_state_counts": dict(sorted(counts.items())),
            "slots": rows, "slots_received_for_external_review": ready,
            "all_slots_received_for_external_review": ready == len(rows),
            "reused_current_artifacts": [{"artifact_sha256": key, "slot_count": n}
                                        for key, n in sorted(reused.items()) if n > 1],
            "artifact_reuse_independent_replication_claimed": False,
            "source_artifacts_independently_verified": False,
            "actor_authenticity_verified": False,
            "clinical_evidence_transferred": False,
            "clinical_validation": False,
            "decision_grade": False, "deployment_authorized": False,
        })


def _replay(context, tracking, expected_tracking, events, expected_head):
    p = _verified_plan(context, tracking, expected_tracking)
    expected_head = audit._digest(expected_head)
    state = _State(p, expected_tracking)
    for event in audit._array(events, MAX_EVENTS):
        state.apply(event)
    audit._require(state.head == expected_head, "progress head differs from independent pin")
    return state


def append(context, tracking, expected_tracking, events, expected_head, raw):
    """Validate a next event against the exact externally pinned history.

    Caller must transactionally persist the returned event and update the
    independently retained head. This pure function is not durable storage
    or a concurrency/authentication boundary.
    """
    state = _replay(context, tracking, expected_tracking, events, expected_head)
    audit._require(state.count < MAX_EVENTS, "progress event limit exceeded")
    event = _event(state.count + 1, expected_head, expected_tracking, raw)
    state.apply(event)
    return event


def analyze(context, tracking, expected_tracking, events, expected_head):
    return _replay(context, tracking, expected_tracking, events, expected_head).projection()


def verify_report(context, tracking, expected_tracking, events, expected_head,
                  report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(context, tracking, expected_tracking, events, expected_head)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "retest progress report does not replay")
    return True
