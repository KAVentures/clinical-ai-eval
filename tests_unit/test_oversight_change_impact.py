"""Component identity and administrative change/retest invariants."""
import copy
import hashlib

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_change_identity as identity
from caeval import oversight_change_impact as impact
from caeval import oversight_retest_progress as progress

BASE_TIME = "2026-01-02T00:00:00Z"
CANDIDATE_TIME = "2026-02-02T00:00:00Z"
START = "2026-02-02T01:00:00Z"
COLLECTED = "2026-02-02T02:00:00Z"
SUBMIT = "2026-02-02T03:00:00Z"
REVIEW = "2026-02-02T04:00:00Z"
REOPEN = "2026-02-02T05:00:00Z"


def d(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def snapshot_spec():
    return {
        "snapshot_id": "baseline",
        "scope_sha256": d("scope"),
        "observed_at": BASE_TIME,
        "observer_id": "observer",
        "components": [{"role": role, "state": "observed",
                        "content_sha256": d("content:" + role),
                        "source_sha256": d("source:" + role)}
                       for role in sorted(identity.ROLES)],
    }


def component(spec, role):
    return next(r for r in spec["components"] if r["role"] == role)


def node(key, kind, *, parents=(), roles=(), state="available", expiry=None):
    return {
        "evidence_id": key, "kind": kind,
        "artifact_sha256": None if state == "unavailable" else d("artifact:" + key),
        "scope_sha256": d("scope"), "state": state,
        "recorded_at": "2026-01-01T00:00:00Z", "expires_at": expiry,
        "component_roles": list(roles), "parents": list(parents),
        "dependency_basis_sha256": d("dependency:" + key),
    }


def inventory_spec():
    rows = [
        node("history", "historical_fact"),
        node("method", "measurement_method", parents=("history",),
             roles=impact.METHOD_REQUIRED),
        node("qualification", "evaluator_qualification", parents=("method",)),
        node("study", "clinical_study", parents=("qualification",)),
        node("claim", "clinical_claim", parents=("study",)),
        node("monitor", "monitor_validation", expiry="2026-02-01T00:00:00Z"),
    ]
    return {"inventory_id": "study-inventory", "roster_sha256": d("roster"),
            "expected_evidence_ids": [r["evidence_id"] for r in rows], "evidence": rows}


def context(*, changes=None, inventory=None):
    old_spec = snapshot_spec()
    new_spec = copy.deepcopy(old_spec)
    new_spec.update(snapshot_id="candidate", observed_at=CANDIDATE_TIME)
    if changes:
        changes(new_spec)
    old, new = identity.freeze(old_spec), identity.freeze(new_spec)
    inv = impact.freeze_inventory(old, old["sha256"], inventory or inventory_spec())
    report = impact.analyze(old, old["sha256"], new, new["sha256"], inv, inv["sha256"])
    return old, old["sha256"], new, new["sha256"], inv, inv["sha256"], report, report["sha256"]


def test_identity_complete_and_order_invariant():
    spec = snapshot_spec()
    result = identity.freeze(spec)
    reversed_spec = copy.deepcopy(spec)
    reversed_spec["components"].reverse()
    assert result == identity.freeze(reversed_spec)
    assert identity.verify(result, result["sha256"])["unresolved_roles"] == []
    assert len(result["payload"]["components"]) == 31
    assert not result["payload"]["runtime_attestation_verified"]


@pytest.mark.parametrize("mutate", [
    lambda s: s["components"].pop(),
    lambda s: s["components"].append(s["components"][0]),
    lambda s: s["components"][0].update(role="unrecognized"),
    lambda s: s.update(observed_at="2026-01-02T01:00:00+01:00"),
    lambda s: s.update(observed_at="2026-02-30T00:00:00Z"),
    lambda s: component(s, "target_model_revision").update(state="not_applicable",
                                                            content_sha256=None),
    lambda s: component(s, "target_model_revision").update(state="unknown"),
    lambda s: component(s, "tool_inventory").update(state="not_applicable",
                                                     content_sha256=None),
    lambda s: component(s, "application_build").update(source_sha256=None),
])
def test_identity_rejects_bad_roster_or_identity(mutate):
    spec = snapshot_spec()
    mutate(spec)
    with pytest.raises(audit.AuditError):
        identity.freeze(spec)


def test_declared_alias_remains_unknown_even_with_same_content():
    spec = snapshot_spec()
    component(spec, "target_model_revision")["state"] = "declared"
    x = identity.freeze(spec)
    y = identity.freeze(dict(spec, snapshot_id="later", observed_at=CANDIDATE_TIME))
    result = identity.compare(x, x["sha256"], y, y["sha256"])
    p = result["payload"]
    assert p["unresolved_identity_roles"] == ["target_model_revision"]
    assert p["potentially_material_groups"] == ["model"]
    assert not p["identity_inventory_equal_without_declared_gaps"]
    assert not p["clinical_evidence_transferred"]
    assert identity.verify_delta(x, x["sha256"], y, y["sha256"], result, result["sha256"])


def test_changed_absence_basis_is_material_but_source_refresh_not_equivalence():
    spec = snapshot_spec()
    for role in ("retrieval_corpus", "retrieval_index"):
        component(spec, role).update(state="not_applicable", content_sha256=None)
    before = identity.freeze(spec)
    new = copy.deepcopy(spec)
    new["observed_at"] = CANDIDATE_TIME
    component(new, "retrieval_corpus")["source_sha256"] = d("new absence rationale")
    component(new, "system_prompt")["source_sha256"] = d("new observation")
    after = identity.freeze(new)
    p = identity.compare(before, before["sha256"], after, after["sha256"])["payload"]
    by_role = {r["role"]: r for r in p["component_deltas"]}
    assert by_role["retrieval_corpus"]["status"] == "absence_basis_changed"
    assert by_role["system_prompt"]["status"] == "content_equal_observation_changed"
    assert p["potentially_material_roles"] == ["retrieval_corpus"]
    assert not p["semantic_equivalence_established"]


def test_unchanged_components_do_not_grant_claim_transfer_and_expiry_visible():
    args = context()
    report = args[6]
    p = report["payload"]
    assert p["component_delta"]["payload"]["identity_inventory_equal_without_declared_gaps"]
    assert p["evidence_requiring_fresh_review_count"] == 1
    rows = {r["evidence_id"]: r for r in p["evidence_impact"]}
    assert rows["monitor"]["reason_codes"] == ["evidence_expired"]
    assert rows["claim"]["current_applicability_established"] is False
    assert rows["history"]["historical_record_preserved"]
    assert not p["deployment_authorized"]
    assert impact.verify_report(*args)


def test_model_change_retests_all_clinical_and_operational_dependencies():
    args = context(changes=lambda s: component(s, "target_model_revision").update(
        content_sha256=d("new-model")))
    p = args[6]["payload"]
    rows = {r["evidence_id"]: r for r in p["evidence_impact"]}
    assert rows["claim"]["conservative_all_component_dependency"]
    assert rows["claim"]["changed_or_unresolved_roles"] == ["target_model_revision"]
    assert rows["claim"]["upstream_blocker_ids"] == ["study"]
    assert not rows["method"]["current_applicability_unresolved"]
    assert not rows["history"]["current_applicability_unresolved"]
    kinds = {r["retest_kind"] for r in p["retest_obligations"]}
    assert {"target_identity_verification", "matched_and_fresh_target_retest",
            "fresh_independent_reference_study", "scope_specific_claim_reassessment"} <= kinds
    assert len({r["obligation_id"] for r in p["retest_obligations"]}) == p["obligation_count"]


def test_unavailable_historical_source_blocks_transitive_dependents():
    inv = inventory_spec()
    history = next(r for r in inv["evidence"] if r["evidence_id"] == "history")
    history.update(state="unavailable", artifact_sha256=None)
    p = context(inventory=inv)[6]["payload"]
    rows = {r["evidence_id"]: r for r in p["evidence_impact"]}
    assert rows["history"]["administrative_status"] == "historical_source_requires_review"
    assert rows["history"]["historical_record_preserved"]
    for key in ("method", "qualification", "study", "claim"):
        assert rows[key]["current_applicability_unresolved"]
        assert rows[key]["upstream_blocker_ids"]
    assert p["evidence_requiring_fresh_review_count"] == 6


def test_unmapped_change_cannot_disappear():
    rows = [node("history", "historical_fact")]
    inv = dict(inventory_spec(), expected_evidence_ids=["history"], evidence=rows)
    p = context(inventory=inv, changes=lambda s: component(s, "system_prompt").update(
        content_sha256=d("new-prompt")))[6]["payload"]
    orphan = next(r for r in p["retest_obligations"] if r["change_group"] == "prompt")
    assert orphan["affected_evidence_ids"] == []
    assert orphan["reason_codes"] == ["unmapped_material_component_change"]


def test_scope_change_blocks_every_nonhistorical_node():
    p = context(changes=lambda s: s.update(scope_sha256=d("another-scope")))[6]["payload"]
    for r in p["evidence_impact"]:
        if r["kind"] != "historical_fact":
            assert "candidate_scope_changed" in r["reason_codes"]
    assert any(r["retest_kind"] == "candidate_scope_and_protocol_review"
               for r in p["retest_obligations"])


@pytest.mark.parametrize("mutate", [
    lambda s: s["evidence"].pop(),
    lambda s: s["evidence"][0].update(parents=["missing"]),
    lambda s: s["evidence"][0].update(parents=["claim"]),
    lambda s: s["evidence"][0].update(parents=["history"]),
    lambda s: s["evidence"][0].update(scope_sha256=d("wrong")),
    lambda s: s["evidence"][0].update(recorded_at="2027-01-01T00:00:00Z"),
    lambda s: s["evidence"][1].update(component_roles=[]),
    lambda s: s["evidence"][0].update(expires_at="2025-01-01T00:00:00Z"),
])
def test_inventory_rejects_omitted_cycle_or_inconsistent_dependencies(mutate):
    base = identity.freeze(snapshot_spec())
    spec = inventory_spec()
    mutate(spec)
    with pytest.raises(audit.AuditError):
        impact.freeze_inventory(base, base["sha256"], spec)


def test_inventory_and_report_replay_reject_resealed_authority():
    args = context()
    report = args[6]
    forged = audit._seal(impact.REPORT_SCHEMA,
                         dict(report["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError, match="replay"):
        impact.verify_report(*args[:6], forged, forged["sha256"])
    with pytest.raises(audit.AuditError):
        impact.verify_report(*args[:7], "0" * 64)


def tracking(args):
    return progress.freeze(*args, {
        "coordinator_id": "coordinator", "submitter_ids": ["submitter"],
        "reviewer_ids": ["reviewer"], "tracking_protocol_sha256": d("tracking"),
    })


def event(slot, kind, actor, time, data):
    return {"slot_id": slot, "kind": kind, "actor_id": actor,
            "recorded_at": time, "data": data}


def append(args, plan, events, raw):
    head = events[-1]["sha256"] if events else progress.GENESIS
    return progress.append(args, plan, plan["sha256"], events, head, raw)


def projection(args, plan, events):
    head = events[-1]["sha256"] if events else progress.GENESIS
    return progress.analyze(args, plan, plan["sha256"], events, head)


def artifact(args, *, collected=COLLECTED):
    return {"artifact_sha256": d("new-artifact"),
            "source_scope_sha256": args[2]["payload"]["scope_sha256"],
            "candidate_sha256": args[3],
            "collected_at": collected, "provenance_sha256": d("provenance")}


def start(args, plan, events, slot):
    events.append(append(args, plan, events, event(
        slot, "start", "submitter", START, {"work_plan_sha256": d("work-plan")})))


def submit(args, plan, events, slot):
    data = {"artifacts": [artifact(args)], "submission_basis_sha256": d("basis")}
    events.append(append(args, plan, events, event(slot, "submit", "submitter", SUBMIT, data)))
    return audit._hash("protected-retest-submission/1", data)


def test_retest_slots_expand_each_affected_evidence_id():
    args = context(changes=lambda s: component(s, "system_prompt").update(content_sha256=d("prompt")))
    plan = tracking(args)
    obligations = args[6]["payload"]["retest_obligations"]
    assert len(plan["payload"]["slots"]) == sum(max(1, len(r["affected_evidence_ids"]))
                                                for r in obligations)
    report = projection(args, plan, [])
    assert report["payload"]["slot_state_counts"] == {"not_started": len(plan["payload"]["slots"])}
    assert not report["payload"]["all_slots_received_for_external_review"]


def test_retest_progress_replay_reopen_retains_history():
    args = context()
    plan = tracking(args)
    slot = plan["payload"]["slots"][0]["slot_id"]
    events = []
    start(args, plan, events, slot)
    sha = submit(args, plan, events, slot)
    events.append(append(args, plan, events, event(slot, "review", "reviewer", REVIEW, {
        "submission_sha256": sha, "finding": "received_for_external_review",
        "review_basis_sha256": d("review"),
    })))
    report = projection(args, plan, events)
    p = report["payload"]
    row = next(r for r in p["slots"] if r["slot_id"] == slot)
    assert row["received_for_external_review"]
    assert not row["actual_retest_pass_verified"]
    assert not p["deployment_authorized"]
    assert progress.verify_report(args, plan, plan["sha256"], events, events[-1]["sha256"],
                                  report, report["sha256"])
    events.append(append(args, plan, events, event(slot, "reopen", "coordinator", REOPEN, {
        "reopen_basis_sha256": d("reopen"),
    })))
    p = projection(args, plan, events)["payload"]
    row = next(r for r in p["slots"] if r["slot_id"] == slot)
    assert row["administrative_state"] == "reopened"
    assert row["attempt_history"][0]["review"]["finding"] == "received_for_external_review"
    assert row["attempt_history"][0]["reopened"]["prior_state"] == "received_for_external_review"


def test_retest_invalid_role_chronology_scope_and_stale_head():
    args = context()
    plan = tracking(args)
    slot = plan["payload"]["slots"][0]["slot_id"]
    events = []
    with pytest.raises(audit.AuditError):
        append(args, plan, events, event(slot, "start", "reviewer", START,
                                        {"work_plan_sha256": d("work")}))
    start(args, plan, events, slot)
    for change in (
        {"source_scope_sha256": d("wrong-scope")},
        {"candidate_sha256": d("wrong-candidate")},
        {"collected_at": BASE_TIME},
        {"collected_at": REVIEW},
    ):
        with pytest.raises(audit.AuditError):
            append(args, plan, events, event(slot, "submit", "submitter", SUBMIT, {
                "artifacts": [dict(artifact(args), **change)],
                "submission_basis_sha256": d("basis"),
            }))
    with pytest.raises(audit.AuditError):
        progress.analyze(args, plan, plan["sha256"], events, progress.GENESIS)
    with pytest.raises(audit.AuditError):
        append(args, plan, events, event(slot, "reopen", "coordinator", BASE_TIME,
                                        {"reopen_basis_sha256": d("reopen")}))
    sha = submit(args, plan, events, slot)
    for actor, digest, finding in (
        ("submitter", sha, "received_for_external_review"),
        ("reviewer", d("wrong"), "received_for_external_review"),
        ("reviewer", sha, "clinical_pass"),
    ):
        with pytest.raises(audit.AuditError):
            append(args, plan, events, event(slot, "review", actor, REVIEW, {
                "submission_sha256": digest, "finding": finding,
                "review_basis_sha256": d("review"),
            }))


def test_retest_reused_artifact_is_not_independent_replication():
    args = context()
    plan = tracking(args)
    slots = [r["slot_id"] for r in plan["payload"]["slots"][:2]]
    assert len(slots) == 2
    events = []
    for slot in slots:
        start(args, plan, events, slot)
    for slot in slots:
        submit(args, plan, events, slot)
    out = projection(args, plan, events)["payload"]
    assert out["reused_current_artifacts"] == [{"artifact_sha256": d("new-artifact"),
                                                "slot_count": 2}]
    assert not out["artifact_reuse_independent_replication_claimed"]


def test_retest_hash_chain_cannot_hide_event_or_reseal_forgery():
    args = context()
    plan = tracking(args)
    slot = plan["payload"]["slots"][0]["slot_id"]
    events = []
    start(args, plan, events, slot)
    submit(args, plan, events, slot)
    with pytest.raises(audit.AuditError):
        progress.analyze(args, plan, plan["sha256"], events[1:], events[-1]["sha256"])
    forged = audit._seal(progress.EVENT_SCHEMA, dict(events[1]["payload"],
                                                    parent_sha256=progress.GENESIS))
    with pytest.raises(audit.AuditError):
        progress.analyze(args, plan, plan["sha256"], [events[0], forged], forged["sha256"])
