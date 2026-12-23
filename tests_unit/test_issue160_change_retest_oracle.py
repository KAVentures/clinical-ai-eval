"""Independent graph and event-history oracle for issue #160 §§2, 8, 13.

Synthetic opaque identity/evidence fixtures only. No clinical references,
patient data, semantic equivalence, or authority to deploy. The graph
oracle uses explicit ancestor reachability instead of the canonical
topological propagation; the journal oracle tracks raw event history
independently of the production event replay class.

Reproduce with:
    python -m pytest -q tests_unit/test_issue160_change_retest_oracle.py
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from itertools import product
import random

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_change_identity as identity
from caeval import oversight_change_impact as impact
from caeval import oversight_retest_progress as progress
from tests_unit.test_oversight_change_impact import (
    BASE_TIME, CANDIDATE_TIME, component, context, d, node,
    snapshot_spec,
)

REVIEW_REQUIREMENTS = {
    "historical_fact": ("historical_source_integrity_review",),
    "measurement_method": ("method_replay", "independent_method_review"),
    "evaluator_qualification": ("untouched_evaluator_qualification",),
    "clinical_study": ("fresh_independent_reference_study",),
    "clinical_claim": ("scope_specific_claim_reassessment",),
    "workflow_validation": ("workflow_and_fallback_rehearsal",),
    "security_validation": ("security_boundary_retest",),
    "monitor_validation": ("monitor_coverage_and_failure_retest",),
    "governance_record": ("authorized_governance_review",),
}
GROUP_REQUIREMENTS = {
    "model": ("target_identity_verification", "matched_and_fresh_target_retest"),
    "application": ("end_to_end_application_retest",),
    "prompt": ("matched_and_fresh_target_retest",),
    "runtime": ("runtime_behavior_retest",),
    "retrieval": ("retrieval_and_grounding_retest",),
    "tools": ("tool_permission_and_failure_retest",),
    "pipeline": ("pipeline_and_data_integrity_retest",),
    "policy": ("policy_escalation_and_fallback_retest",),
    "workflow": ("workflow_and_human_factors_retest",),
    "population": ("target_population_external_validation",),
    "clinical_definition": ("clinical_reference_and_endpoint_review",),
    "reference": ("independent_reference_requalification",),
    "evaluator": ("untouched_evaluator_qualification",),
    "study": ("study_protocol_and_reproducibility_review",),
    "monitoring": ("monitor_coverage_and_failure_retest",),
}
NARROW = ("historical_fact", "measurement_method")
METHOD_ROLES = {
    "clinical_endpoint", "reference_protocol", "sampling_protocol",
    "scoring_implementation",
}
AUTHORITY = (
    "clinical_evidence_transferred", "clinical_validation",
    "decision_grade", "deployment_authorized",
)
FINDINGS = ("received_for_external_review", "inadequate", "conflicting")


def inventory(rows, key="synthetic-inventory"):
    return {
        "inventory_id": key,
        "roster_sha256": d(key + ":roster"),
        "expected_evidence_ids": [r["evidence_id"] for r in rows],
        "evidence": rows,
    }


def ancestors(key, rows):
    """Walk parents directly; independent of production topological order."""
    seen = set()
    todo = list(rows[key]["parents"])
    while todo:
        p = todo.pop()
        assert p != key
        if p not in seen:
            seen.add(p)
            todo.extend(rows[p]["parents"])
    return seen


def direct_reasons(row, material, unresolved, scope_changed):
    effective = (set(row["component_roles"]) if row["kind"] in NARROW
                 else set(identity.ROLES))
    changes = sorted(effective & material)
    gaps = sorted(effective & unresolved)
    reasons = []
    if row["state"] != "available":
        reasons.append("source_" + row["state"])
    if row["expires_at"] and row["expires_at"] <= CANDIDATE_TIME:
        reasons.append("evidence_expired")
    if scope_changed and row["kind"] != "historical_fact":
        reasons.append("candidate_scope_changed")
    if changes:
        reasons.append("component_dependency_changed_or_unresolved")
    if gaps:
        reasons.append("component_identity_unresolved")
    return effective, changes, gaps, reasons


def check_graph(args, material, unresolved, scope_changed):
    """Verify all source, dependency, role and obligation denominators."""
    report = args[6]
    p = report["payload"]
    locked = args[4]["payload"]
    rows = {r["evidence_id"]: r for r in locked["evidence"]}
    observed = {r["evidence_id"]: r for r in p["evidence_impact"]}
    assert set(observed) == set(rows)
    assert p["evidence_inventory_count"] == len(rows)
    delta = p["component_delta"]["payload"]
    assert set(delta["potentially_material_roles"]) == material
    assert set(delta["unresolved_identity_roles"]) == unresolved
    assert delta["scope_changed"] is scope_changed
    assert delta["identity_inventory_equal_without_declared_gaps"] is (
        not scope_changed and not material)
    direct = {k: direct_reasons(r, material, unresolved, scope_changed)
              for k, r in rows.items()}
    roots = {k for k, x in direct.items() if x[-1]}
    blocked = {k for k in rows if k in roots or ancestors(k, rows) & roots}
    expected = defaultdict(lambda: {"ids": set(), "reasons": set()})

    def add(kind, group, key, reasons):
        record = expected[(kind, group)]
        if key is not None:
            record["ids"].add(key)
        record["reasons"].update(reasons)

    for k, r in rows.items():
        actual = observed[k]
        effective, changes, gaps, direct_codes = direct[k]
        parent_blockers = sorted(set(r["parents"]) & blocked)
        reasons = direct_codes + (["upstream_evidence_requires_review"]
                                  if parent_blockers else [])
        groups = sorted({identity.ROLE_GROUPS[role] for role in changes})
        assert actual["declared_component_roles"] == sorted(r["component_roles"])
        assert actual["effective_component_roles"] == sorted(effective)
        assert actual["conservative_all_component_dependency"] is (r["kind"] not in NARROW)
        assert actual["changed_or_unresolved_roles"] == changes
        assert actual["unresolved_identity_roles"] == gaps
        assert actual["affected_change_groups"] == groups
        assert actual["upstream_blocker_ids"] == parent_blockers
        assert actual["reason_codes"] == reasons
        assert actual["current_applicability_unresolved"] is (k in blocked)
        assert actual["historical_record_preserved"] is True
        assert not actual["clinical_claim_transferred"]
        assert not actual["current_applicability_established"]
        assert not actual["decision_grade"]
        assert actual["baseline_artifact_sha256"] == r["artifact_sha256"]
        assert actual["baseline_state"] == r["state"]
        assert actual["baseline_scope_sha256"] == r["scope_sha256"]
        if r["kind"] == "historical_fact":
            status = ("historical_source_requires_review" if k in blocked
                      else "historical_record_retained")
        else:
            status = ("fresh_assessment_or_review_required" if k in blocked
                      else "no_detected_dependency_change_review_still_required")
        assert actual["administrative_status"] == status
        if k in blocked:
            for requirement in REVIEW_REQUIREMENTS[r["kind"]]:
                add(requirement, None, k, reasons)
        for group in groups:
            for requirement in GROUP_REQUIREMENTS[group]:
                add(requirement, group, k, reasons)
    for group in {identity.ROLE_GROUPS[role] for role in material}:
        for requirement in GROUP_REQUIREMENTS[group]:
            if (requirement, group) not in expected:
                add(requirement, group, None, ["unmapped_material_component_change"])
    if scope_changed:
        add("candidate_scope_and_protocol_review", None, None, ["candidate_scope_changed"])
    add("independent_inventory_and_applicability_review", None, None,
        ["external_observation_and_dependency_completeness_unverified"])
    obligations = {(r["retest_kind"], r["change_group"]): r
                   for r in p["retest_obligations"]}
    assert set(obligations) == set(expected)
    assert p["obligation_count"] == len(obligations)
    assert len({r["obligation_id"] for r in obligations.values()}) == len(obligations)
    for key, e in expected.items():
        o = obligations[key]
        assert o["affected_evidence_ids"] == sorted(e["ids"])
        assert o["reason_codes"] == sorted(e["reasons"])
        assert o["candidate_sha256"] == args[3]
        assert o["inventory_sha256"] == args[5]
        assert o["candidate_scope_sha256"] == args[2]["payload"]["scope_sha256"]
        assert o["operator_review_required"] is True
        assert not o["automatic_execution_authorized"]
        assert not o["clinical_completion_established"]
    assert p["evidence_requiring_fresh_review_count"] == len(blocked)
    assert p["evidence_without_detected_blocker_count"] == len(rows) - len(blocked)
    assert p["all_historical_records_retained"] is True
    assert not p["historical_facts_reusable_as_current_claims"]
    assert not p["source_artifacts_independently_verified"]
    assert all(p[k] is False for k in AUTHORITY)
    assert impact.verify_report(*args)
    return blocked


def random_inventory(rng, n, case):
    ids = ["node-%03d" % i for i in range(n)]
    kinds = tuple(REVIEW_REQUIREMENTS)
    roles = sorted(identity.ROLES)
    rows = []
    for i, key in enumerate(ids):
        kind = rng.choice(kinds)
        parents = rng.sample(ids[:i], rng.randrange(min(i, 4) + 1))
        deps = set(rng.sample(roles, rng.randrange(5)))
        if kind == "measurement_method":
            deps.update(METHOD_ROLES)
        state = rng.choice(("available", "available", "available",
                            "unavailable", "conflicting", "withdrawn"))
        expiry = rng.choice((None, None, CANDIDATE_TIME,
                             "2026-02-01T23:59:59Z", "2026-02-02T00:00:01Z"))
        rows.append(node(key, kind, parents=parents, roles=sorted(deps),
                         state=state, expiry=expiry))
    rng.shuffle(rows)
    return inventory(rows, "inventory-%03d" % case)


def mutation(spec, changed, unknown, refreshed, scope_changed):
    for role in changed:
        component(spec, role)["content_sha256"] = d("different:" + role)
    for role in unknown:
        component(spec, role).update(state="unknown", content_sha256=None)
    for role in refreshed:
        component(spec, role)["source_sha256"] = d("new observation:" + role)
    if scope_changed:
        spec["scope_sha256"] = d("different candidate scope")


def test_random_dag_oracle_all_roles_and_mixed_failure_roots():
    rng = random.Random(1601892026)
    roles = sorted(identity.ROLES)
    for case in range(72):
        roster = random_inventory(rng, 1 + case % 23, case)
        chosen = rng.sample(roles, rng.randrange(7))
        changed, unknown, refreshed = set(chosen[:2]), set(chosen[2:4]), set(chosen[4:])
        changed_scope = case % 5 == 0
        args = context(inventory=roster, changes=lambda s: mutation(
            s, changed, unknown, refreshed, changed_scope))
        check_graph(args, changed | unknown, unknown, changed_scope)
        # Reordering source rows, their edges and roles cannot change
        # any frozen digest, observation or obligation identity.
        other = deepcopy(roster)
        other["evidence"].reverse()
        other["expected_evidence_ids"].reverse()
        for row in other["evidence"]:
            row["parents"].reverse()
            row["component_roles"].reverse()
        reordered = context(inventory=other, changes=lambda s: mutation(
            s, changed, unknown, refreshed, changed_scope))
        assert args == reordered


@pytest.mark.parametrize("role", sorted(identity.ROLES))
def test_every_component_change_has_retest_even_if_unmapped(role):
    inv = inventory([node("history", "historical_fact")])
    args = context(inventory=inv, changes=lambda s: mutation(
        s, {role}, set(), set(), False))
    assert check_graph(args, {role}, set(), False) == set()
    for key in GROUP_REQUIREMENTS[identity.ROLE_GROUPS[role]]:
        obligation = next(r for r in args[6]["payload"]["retest_obligations"]
                          if r["retest_kind"] == key
                          and r["change_group"] == identity.ROLE_GROUPS[role])
        assert obligation["affected_evidence_ids"] == []
        assert obligation["reason_codes"] == ["unmapped_material_component_change"]


def test_diamond_and_disconnected_branch_exact_expiry_boundary():
    rows = [
        node("root", "historical_fact", expiry=CANDIDATE_TIME),
        node("left", "measurement_method", parents=("root",), roles=METHOD_ROLES),
        node("right", "clinical_study", parents=("root",)),
        node("join", "clinical_claim", parents=("left", "right")),
        node("unaffected", "clinical_claim", expiry="2026-02-02T00:00:01Z"),
    ]
    args = context(inventory=inventory(rows))
    assert check_graph(args, set(), set(), False) == {"root", "left", "right", "join"}
    report = args[6]["payload"]
    join = next(r for r in report["evidence_impact"] if r["evidence_id"] == "join")
    assert join["upstream_blocker_ids"] == ["left", "right"]
    assert report["evidence_without_detected_blocker_count"] == 1


@pytest.mark.parametrize("bad", ["cycle", "self", "missing", "omitted", "future"])
def test_inventory_refuses_invalid_transitive_history(bad):
    rows = [node("a", "historical_fact"), node("b", "historical_fact", parents=("a",))]
    inv = inventory(rows)
    if bad == "cycle":
        rows[0]["parents"] = ["b"]
    elif bad == "self":
        rows[0]["parents"] = ["a"]
    elif bad == "missing":
        rows[1]["parents"] = ["outside"]
    elif bad == "omitted":
        inv["expected_evidence_ids"].pop()
    else:
        rows[0]["recorded_at"] = "2026-01-03T00:00:00Z"
    with pytest.raises(audit.AuditError):
        context(inventory=inv)


def instant(i):
    origin = datetime(2026, 2, 2, tzinfo=timezone.utc)
    return (origin + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%SZ")


def tracking(args):
    return progress.freeze(*args, {
        "coordinator_id": "coordinator", "submitter_ids": ["alice", "bob"],
        "reviewer_ids": ["ruth", "sven"], "tracking_protocol_sha256": d("protocol"),
    })


def head(events):
    return events[-1]["sha256"] if events else progress.GENESIS


def make_event(slot, kind, actor, t, data):
    return {"slot_id": slot, "kind": kind, "actor_id": actor,
            "recorded_at": instant(t), "data": data}


def artifact(args, name, t):
    return {"artifact_sha256": d(name), "source_scope_sha256": args[2]["payload"]["scope_sha256"],
            "candidate_sha256": args[3], "collected_at": instant(t),
            "provenance_sha256": d("provenance:" + name)}


def submit_data(args, names, t):
    return {"artifacts": sorted([artifact(args, name, t) for name in names],
                                key=lambda r: r["artifact_sha256"]),
            "submission_basis_sha256": d("submission basis")}


class Oracle:
    """Raw-event reference implementation of report-level expectations.

    No production state class or private transition methods are used.
    The input to the oracle is a successful, independently retained
    append receipt plus the raw operator event.
    """
    def __init__(self, plan):
        self.plan = plan
        self.slots = {s["slot_id"]: {"state": "not_started", "attempts": [],
                                     "events": []} for s in plan["payload"]["slots"]}

    def apply(self, raw, receipt):
        s = self.slots[raw["slot_id"]]
        data, kind, actor = raw["data"], raw["kind"], raw["actor_id"]
        at = raw["recorded_at"]
        if kind == "start":
            s["attempts"].append({"attempt": len(s["attempts"]) + 1,
                                  "submitter_id": actor, "started_at": at,
                                  "work_plan_sha256": data["work_plan_sha256"],
                                  "submission": None, "review": None, "reopened": None})
            s["state"] = "in_progress"
        elif kind == "submit":
            s["attempts"][-1]["submission"] = {
                "recorded_at": at, "artifacts": deepcopy(data["artifacts"]),
                "submission_basis_sha256": data["submission_basis_sha256"],
                "submission_sha256": audit._hash("protected-retest-submission/1", data)}
            s["state"] = "submitted"
        elif kind == "review":
            s["attempts"][-1]["review"] = {"reviewer_id": actor,
                                          "recorded_at": at, **data}
            s["state"] = data["finding"]
        elif kind == "reopen":
            s["attempts"][-1]["reopened"] = {"recorded_at": at,
                                            "basis_sha256": data["reopen_basis_sha256"],
                                            "prior_state": s["state"]}
            s["state"] = "reopened"
        else:
            raise AssertionError("invalid test event")
        s["events"].append(receipt["sha256"])

    def current(self, s):
        if not s["attempts"] or s["state"] == "reopened":
            return []
        sub = s["attempts"][-1]["submission"]
        return [] if sub is None else [x["artifact_sha256"] for x in sub["artifacts"]]

    def check(self, args, events):
        report = progress.analyze(args, self.plan, self.plan["sha256"], events, head(events))
        p = report["payload"]
        observed = {r["slot_id"]: r for r in p["slots"]}
        assert set(observed) == set(self.slots)
        reused = Counter()
        counts = Counter()
        for key, s in self.slots.items():
            r = observed[key]
            current = self.current(s)
            reused.update(current)
            counts[s["state"]] += 1
            assert r["administrative_state"] == s["state"]
            assert r["attempt_count"] == len(s["attempts"])
            assert r["attempt_history"] == s["attempts"]
            assert r["event_sha256s"] == s["events"]
            assert r["current_artifact_sha256s"] == current
            assert r["received_for_external_review"] is (s["state"] == FINDINGS[0])
            assert not r["actual_retest_pass_verified"]
            assert not r["clinical_completion_established"]
        assert p["slot_count"] == len(self.slots)
        assert p["slot_state_counts"] == dict(counts)
        assert p["event_count"] == len(events)
        assert p["head_sha256"] == head(events)
        assert p["last_recorded_at"] == (events[-1]["payload"]["recorded_at"] if events
                                         else CANDIDATE_TIME)
        assert p["slots_received_for_external_review"] == counts[FINDINGS[0]]
        assert p["all_slots_received_for_external_review"] is (counts[FINDINGS[0]] == len(self.slots))
        assert p["reused_current_artifacts"] == [
            {"artifact_sha256": k, "slot_count": n}
            for k, n in sorted(reused.items()) if n > 1]
        assert not p["artifact_reuse_independent_replication_claimed"]
        assert not p["actor_authenticity_verified"]
        assert not p["source_artifacts_independently_verified"]
        assert all(p[k] is False for k in AUTHORITY)
        assert progress.verify_report(args, self.plan, self.plan["sha256"], events,
                                      head(events), report, report["sha256"])
        return report


def add(args, plan, events, oracle, raw):
    receipt = progress.append(args, plan, plan["sha256"], events, head(events), raw)
    assert receipt["payload"]["sequence"] == len(events) + 1
    assert receipt["payload"]["parent_sha256"] == head(events)
    assert receipt["payload"]["tracking_plan_sha256"] == plan["sha256"]
    assert all(receipt["payload"][k] == v for k, v in raw.items())
    events.append(receipt)
    oracle.apply(raw, receipt)
    return oracle.check(args, events)


def test_interleaved_retest_slots_and_shared_artifacts_full_history():
    args = context()
    plan = tracking(args)
    oracle = Oracle(plan)
    events = []
    slots = sorted(oracle.slots)
    assert len(slots) >= 2
    # Cover every slot, deliberately interleave stages and reuse artifacts.
    oracle.check(args, events)
    t = 1
    data = {}
    actors = {}
    for i, slot in enumerate(slots):
        actor = ("alice", "bob")[i % 2]
        actors[slot] = actor
        add(args, plan, events, oracle, make_event(
            slot, "start", actor, t, {"work_plan_sha256": d("plan:" + slot)}))
        t += 1
    for i, slot in enumerate(reversed(slots)):
        data[slot] = submit_data(args, ["shared", "specific:" + slot], t)
        add(args, plan, events, oracle, make_event(
            slot, "submit", actors[slot], t, data[slot]))
        t += 1
    for i, slot in enumerate(slots):
        add(args, plan, events, oracle, make_event(slot, "review",
            ("ruth", "sven")[i % 2], t, {
                "submission_sha256": audit._hash("protected-retest-submission/1", data[slot]),
                "finding": FINDINGS[i % 3], "review_basis_sha256": d("review:" + slot)}))
        t += 1
    # Reopen each slot, replace all historical artifacts, and reach a
    # deliberately administrative-only all-received state.
    for slot in reversed(slots):
        add(args, plan, events, oracle, make_event(slot, "reopen", "coordinator", t,
                                                   {"reopen_basis_sha256": d("reopen:" + slot)}))
        t += 1
        actor = "alice" if actors[slot] == "bob" else "bob"
        add(args, plan, events, oracle, make_event(slot, "start", actor, t,
                                                   {"work_plan_sha256": d("new-plan:" + slot)}))
        t += 1
        sub = submit_data(args, ["replacement:" + slot], t)
        add(args, plan, events, oracle, make_event(slot, "submit", actor, t, sub))
        t += 1
        add(args, plan, events, oracle, make_event(slot, "review", "sven", t, {
            "submission_sha256": audit._hash("protected-retest-submission/1", sub),
            "finding": FINDINGS[0], "review_basis_sha256": d("second-review:" + slot)}))
        t += 1
    p = oracle.check(args, events)["payload"]
    assert p["all_slots_received_for_external_review"]
    assert p["reused_current_artifacts"] == []
    assert all(r["attempt_count"] == 2 for r in p["slots"])
    assert not p["deployment_authorized"]
    # Preserve the prior accepted prefix independently of subsequent events.
    initial = progress.analyze(args, plan, plan["sha256"], events[:1], events[0]["sha256"])
    assert initial["payload"]["event_count"] == 1
    with pytest.raises(audit.AuditError):
        progress.analyze(args, plan, plan["sha256"], events, events[0]["sha256"])


@pytest.mark.parametrize("state", ["not_started", "in_progress", "submitted",
                                  "received_for_external_review", "inadequate",
                                  "conflicting", "reopened"])
def test_exhaustive_role_and_event_type_at_each_administrative_state(state):
    args = context()
    plan = tracking(args)
    oracle = Oracle(plan)
    slot = sorted(oracle.slots)[0]
    events = []
    if state != "not_started":
        add(args, plan, events, oracle, make_event(slot, "start", "alice", 1,
                                                   {"work_plan_sha256": d("work")}))
    data = submit_data(args, ["artifact"], 2)
    if state in ("submitted", *FINDINGS):
        add(args, plan, events, oracle, make_event(slot, "submit", "alice", 2, data))
    if state in FINDINGS:
        add(args, plan, events, oracle, make_event(slot, "review", "ruth", 3, {
            "submission_sha256": audit._hash("protected-retest-submission/1", data),
            "finding": state, "review_basis_sha256": d("review")}))
    if state == "reopened":
        add(args, plan, events, oracle, make_event(slot, "reopen", "coordinator", 4,
                                                   {"reopen_basis_sha256": d("reopen")}))
    baseline = oracle.check(args, events)
    alternatives = {
        "start": {"work_plan_sha256": d("alternative")},
        "submit": submit_data(args, ["different"], 5),
        "review": {"submission_sha256": audit._hash("protected-retest-submission/1", data),
                   "finding": FINDINGS[0], "review_basis_sha256": d("alternative review")},
        "reopen": {"reopen_basis_sha256": d("alternative reopen")},
    }
    for kind, actor in product(alternatives, ("alice", "bob", "ruth", "sven",
                                              "coordinator", "outsider")):
        raw = make_event(slot, kind, actor, 5, alternatives[kind])
        allowed = (
            kind == "start" and actor in ("alice", "bob") and state in ("not_started", "reopened")
            or kind == "submit" and actor == "alice" and state == "in_progress"
            or kind == "review" and actor in ("ruth", "sven") and state == "submitted"
            or kind == "reopen" and actor == "coordinator" and state not in ("not_started", "reopened")
        )
        if allowed:
            alternative = progress.append(args, plan, plan["sha256"], events, head(events), raw)
            cloned = deepcopy(oracle)
            cloned.apply(raw, alternative)
            cloned.check(args, events + [alternative])
        else:
            with pytest.raises(audit.AuditError):
                progress.append(args, plan, plan["sha256"], events, head(events), raw)
        assert oracle.check(args, events) == baseline


def test_chain_resealed_report_and_wrong_candidate_refused():
    args = context()
    plan = tracking(args)
    oracle = Oracle(plan)
    slot = sorted(oracle.slots)[0]
    events = []
    add(args, plan, events, oracle, make_event(slot, "start", "alice", 1,
                                               {"work_plan_sha256": d("work")}))
    data = submit_data(args, ["artifact"], 2)
    add(args, plan, events, oracle, make_event(slot, "submit", "alice", 2, data))
    report = oracle.check(args, events)
    for flag in AUTHORITY:
        payload = dict(report["payload"], **{flag: True})
        forged = audit._seal(progress.REPORT_SCHEMA, payload)
        with pytest.raises(audit.AuditError):
            progress.verify_report(args, plan, plan["sha256"], events, head(events),
                                   forged, forged["sha256"])
    for key, value in (("parent_sha256", progress.GENESIS), ("sequence", 99),
                       ("tracking_plan_sha256", d("wrong plan"))):
        changed = audit._seal(progress.EVENT_SCHEMA, dict(events[-1]["payload"], **{key: value}))
        with pytest.raises(audit.AuditError):
            progress.analyze(args, plan, plan["sha256"], [events[0], changed], changed["sha256"])
    for other in (context(changes=lambda s: s.update(scope_sha256=d("other scope"))),
                  context(changes=lambda s: component(s, "system_prompt").update(
                      content_sha256=d("other prompt")))):
        with pytest.raises(audit.AuditError):
            progress.analyze(other, plan, plan["sha256"], events, head(events))
