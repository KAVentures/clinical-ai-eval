"""Native protected research association, role boundaries and immutable metadata."""
import copy
import hashlib
import json
import os
from pathlib import Path

import pytest

from caeval import buyer_agent as buyer, buyer_plan, intake
from caeval import institution_access as access
from caeval import research_buyer_coverage as native_coverage
from caeval import oversight_audit as audit
from caeval import oversight_replay_batch as batch
from caeval import oversight_replay_package as replay
from caeval import oversight_replay_rehearsal as rehearsal
from caeval import oversight_institution_handoff as handoff
from caeval import oversight_institution_store as store
from caeval import oversight_institution_web as web

PASSWORD = "Synthetic institution replay password!"


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def create_native(root, version="1.0", vendor="fixture"):
    return buyer_plan.preview(root, {
        "vendor_id": vendor, "target_name": "Synthetic candidate",
        "target_version": version, "profiles": ["clinician_decision_support"],
        "answers": {q: "Synthetic institutional scope answer for " + q
                    for q in intake.INTAKE_QUESTIONS},
    })


@pytest.fixture
def workspace(tmp_path):
    # Native custody and retention checks count the complete workspace.
    # Sharing a mutable database across tests makes those counts order-dependent.
    root = tmp_path / "workspace"
    buyer.init(root, "Synthetic hospital", "Decision support", "ED", "SE")
    buyer.add_vendor(root, "fixture", "Synthetic vendor")
    for actor, role in (("admin", "admin"), ("admin2", "admin"), ("owner", "operator"),
                        ("other", "operator"), ("observer", "observer"),
                        ("reader", "reviewer"), ("disabled", "operator")):
        access.provision(root, actor, role, PASSWORD)
    actors = {name: access.session(root, access.login(root, name, PASSWORD))
              for name in ("admin", "admin2", "owner", "other", "observer", "reader", "disabled")}
    access.disable(root, "disabled")
    return root, actors


@pytest.fixture
def native(workspace, request):
    root, actors = workspace
    plan = create_native(root, "fixture-" + request.node.name)
    return root, actors, plan["plan_id"]


def bundle(root, plan_id, *, wrong_scope=False):
    native = native_coverage._buyer_plan(root, plan_id)
    identity = d("target:" + plan_id)
    scope = handoff.scope(native, identity)
    plan, inputs = rehearsal.fixture(complete=True)
    spec = {k: copy.deepcopy(plan["payload"][k]) for k in (
        "batch_id", "programme_protocol_sha256", "runtime_basis_sha256",
        "source_custody_basis_sha256", "jobs", "research_only")}
    for row in spec["jobs"]:
        row["scope_basis_sha256"] = d("different") if wrong_scope else scope["sha256"]
    plan = batch.freeze(spec)
    values = {r["sha256"]: r["value"] for r in inputs["payload"]["objects"]}
    args = [
        {"job_id": r["job_id"], "arguments": (
            {k: values[v] for k,v in r["arguments"].items()} if r["arguments"] is not None else None),
         "pending_reason_sha256": r["pending_reason_sha256"]}
        for r in inputs["payload"]["bindings"]
    ]
    bound = batch.prepare_inputs(plan, plan["sha256"], args)
    package = replay.build(plan, plan["sha256"], bound, bound["sha256"])
    suite = scope["payload"]["native_required_suites"][0]["suite"]
    mappings = [{"job_id": row["job_id"],
                 "related_suites": [suite] if row["job_id"] != "challenge-pending" else [],
                 "association_basis_sha256": d("mapping:" + row["job_id"])}
                for row in plan["payload"]["jobs"]]
    return identity, package, mappings, scope


def attach(native, *, actor="owner", confirmed=True, supplied=None):
    root, actors, plan_id = native
    identity, package, mappings, scope = supplied or bundle(root, plan_id)
    result = store.attach(root, actors[actor], plan_id, identity, package,
                          package["sha256"], mappings, d("custody"), confirmed=confirmed)
    return result, package, mappings, scope


def ack(native, link, package, *, actor="admin", head=store.ZERO, confirmed=True):
    root, actors, _ = native
    return store.acknowledge(root, actors[actor], link, head, package,
                             package["sha256"], d("independent-review"), confirmed=confirmed)


def view(native, actor="owner"):
    root, actors, plan_id = native
    return store.overview(root, actors[actor], plan_id)["payload"]


def test_native_scope_binding_includes_exact_selection_without_raw_names(native):
    root, actors, plan_id = native
    identity, package, mappings, binding = bundle(root, plan_id)
    assert store.scope(root, actors["owner"], plan_id, identity) == binding
    assert binding["payload"]["buyer_plan_id"] == plan_id
    assert not binding["payload"]["clinical_scope_equivalence_verified"]
    assert "Synthetic candidate" not in json.dumps(binding)
    assert "Synthetic institutional scope answer" not in json.dumps(binding)
    with pytest.raises(access.AccessDenied):
        store.scope(root, actors["reader"], plan_id, identity)


def test_full_metadata_handoff_ack_history_reverify_and_withdraw(native):
    root, actors, plan_id = native
    before = view(native)
    result, package, mappings, binding = attach(native)
    ident = result["association_sha256"]
    assert result["association_status"] == "awaiting_independent_acknowledgement"
    first = view(native)
    row = first["associations"][0]
    assert row["event_head_sha256"] == store.ZERO
    assert row["handoff"]["payload"]["job_count"] == 4
    assert row["handoff"]["payload"]["job_status_counts"] == {
        "recomputed": 2, "inputs_pending": 1, "dependency_not_recomputed": 1}
    assert not any(s["supplementary_research_jobs"] for s in first["native_suites"])
    acknowledged = ack(native, ident, package)
    head = acknowledged["event_head_sha256"]
    current = view(native)
    assert current["associations"][0]["association_status"] == "acknowledged_metadata_only"
    assert sum(len(s["supplementary_research_jobs"]) for s in current["native_suites"]) == 3
    assert current["native_required_but_not_run"] == before["native_required_but_not_run"]
    assert not any(s["canonical_requirement_satisfied"] for s in current["native_suites"])
    assert not current["native_claim_authority_modified"]
    history = store.history(root, actors["owner"], ident, head)
    assert history["payload"]["events"][0]["payload"]["actor_id"] == "admin"
    assert history["payload"]["events"][0]["payload"]["previous_event_sha256"] == store.ZERO
    assert not history["payload"]["signature_present"]
    verified = store.reverify(root, actors["owner"], ident, head, package, package["sha256"])
    assert verified["payload"]["package_recomputed"]
    assert not verified["payload"]["association_state_changed"]
    assert view(native)["associations"][0]["event_count"] == 1
    withdrawn = store.withdraw(root, actors["admin2"], ident, head, "institutional_withdrawal",
                               d("withdrawal"), confirmed=True)
    terminal = view(native)
    assert terminal["associations"][0]["association_status"] == "withdrawn"
    assert not any(s["supplementary_research_jobs"] for s in terminal["native_suites"])
    h = store.history(root, actors["owner"], ident, withdrawn["event_head_sha256"])
    assert len(h["payload"]["events"]) == 2
    assert h["payload"]["events"][1]["payload"]["previous_event_sha256"] == head
    with pytest.raises(audit.AuditError):
        store.reverify(root, actors["owner"], ident, withdrawn["event_head_sha256"],
                       package, package["sha256"])


def test_role_and_owner_isolation_and_explicit_confirmation(native):
    root, actors, plan_id = native
    supplied = bundle(root, plan_id)
    for actor in ("reader", "observer", "disabled"):
        with pytest.raises(access.AccessDenied):
            attach(native, actor=actor, supplied=supplied)
    with pytest.raises(access.AccessDenied):
        attach(native, confirmed=False, supplied=supplied)
    result, package, _, _ = attach(native, supplied=supplied)
    ident = result["association_sha256"]
    assert view(native, "other")["associations"] == []
    assert len(view(native, "admin")["associations"]) == 1
    for actor in ("observer", "reader", "disabled"):
        with pytest.raises(access.AccessDenied):
            view(native, actor)
    with pytest.raises(access.AccessDenied):
        store.history(root, actors["other"], ident, store.ZERO)
    with pytest.raises(access.AccessDenied):
        store.reverify(root, actors["other"], ident, store.ZERO, package, package["sha256"])
    for actor in ("owner", "other", "reader"):
        with pytest.raises(access.AccessDenied):
            ack(native, ident, package, actor=actor)
    with pytest.raises(access.AccessDenied):
        ack(native, ident, package, confirmed=False)


def test_admin_cannot_acknowledge_own_association(native):
    result, package, _, _ = attach(native, actor="admin")
    with pytest.raises(audit.AuditError, match="distinct administrator"):
        ack(native, result["association_sha256"], package, actor="admin")
    assert ack(native, result["association_sha256"], package, actor="admin2")[
        "association_status"] == "acknowledged_metadata_only"


def test_scope_and_mapping_changes_rejected(native):
    root, actors, plan_id = native
    identity, package, mappings, binding = bundle(root, plan_id)
    native_plan = native_coverage._buyer_plan(root, plan_id)
    for mutate in (
        lambda rows: rows.pop(),
        lambda rows: rows.append(copy.deepcopy(rows[0])),
        lambda rows: rows[0].update(job_id="unregistered"),
        lambda rows: rows[0].update(related_suites=["not-native-suite"]),
    ):
        changed = copy.deepcopy(mappings)
        mutate(changed)
        with pytest.raises(audit.AuditError):
            handoff.prepare(native_plan, identity, package, package["sha256"], changed, d("custody"))
    with pytest.raises(audit.AuditError, match="exact native buyer scope"):
        handoff.prepare(native_plan, d("wrong-target"), package, package["sha256"], mappings, d("custody"))
    other = create_native(root, "different-plan-for-" + plan_id[:12])
    with pytest.raises(audit.AuditError, match="exact native buyer scope"):
        handoff.prepare(native_coverage._buyer_plan(root, other["plan_id"]), identity,
                        package, package["sha256"], mappings, d("custody"))
    with pytest.raises(audit.AuditError, match="exact native buyer scope"):
        attach(native, supplied=bundle(root, plan_id, wrong_scope=True))
    assert view(native)["associations"] == []


def test_reimport_stale_head_and_wrong_package_rejected(native):
    root, actors, plan_id = native
    supplied = bundle(root, plan_id)
    result, package, mappings, _ = attach(native, supplied=supplied)
    ident = result["association_sha256"]
    with pytest.raises(access.AccessDenied, match="already associated"):
        attach(native, supplied=supplied)
    with pytest.raises(audit.AuditError):
        ack(native, ident, package, head="f"*64)
    with pytest.raises(audit.AuditError):
        store.acknowledge(root, actors["admin"], ident, store.ZERO, package,
                          "f"*64, d("independent-review"), confirmed=True)
    good = ack(native, ident, package)
    with pytest.raises(audit.AuditError):
        ack(native, ident, package)
    with pytest.raises(audit.AuditError, match="history pin"):
        store.history(root, actors["owner"], ident, store.ZERO)
    with pytest.raises(audit.AuditError, match="stale"):
        store.withdraw(root, actors["admin"], ident, store.ZERO, "incorrect_association",
                       d("withdrawal"), confirmed=True)
    assert view(native)["associations"][0]["event_head_sha256"] == good["event_head_sha256"]


def test_metadata_only_persistence_no_raw_native_results(native):
    root, actors, plan_id = native
    result, package, _, _ = attach(native)
    with access.db(root) as conn:
        row = conn.execute("SELECT payload FROM protected_replay_associations WHERE digest=?",
                           (result["association_sha256"],)).fetchone()
        payload = json.loads(row["payload"])
        assert "reference_reviews" not in row["payload"]
        assert "duration_seconds" not in row["payload"]
        assert "source_sha256" not in row["payload"]
        assert "unit-00" not in row["payload"]
        assert "native_input_values_stored" in row["payload"]
        assert not payload["payload"]["handoff"]["payload"]["native_result_payloads_stored"]
        assert len(row["payload"]) < handoff.MAX_METADATA_BYTES


def test_scope_drift_keeps_history_but_removes_current_related_metadata(native, monkeypatch):
    root, actors, plan_id = native
    result, package, _, _ = attach(native)
    ident = result["association_sha256"]
    acknowledged = ack(native, ident, package)
    monkeypatch.setattr(buyer_plan, "_rules_hash", lambda: "different-rules")
    current = view(native)
    assert not current["native_plan_current"]
    row = current["associations"][0]
    assert row["association_status"] == "native_scope_stale"
    assert row["recorded_association_status"] == "acknowledged_metadata_only"
    assert not any(s["supplementary_research_jobs"] for s in current["native_suites"])
    with pytest.raises(access.AccessDenied):
        store.reverify(root, actors["owner"], ident, acknowledged["event_head_sha256"],
                       package, package["sha256"])
    terminal = store.withdraw(root, actors["admin"], ident, acknowledged["event_head_sha256"],
                              "scope_or_target_changed", d("drift"), confirmed=True)
    assert terminal["association_status"] == "withdrawn"
    assert view(native)["associations"][0]["association_status"] == "withdrawn"


def test_accidental_event_truncation_detected(native):
    root, actors, plan_id = native
    result, package, _, _ = attach(native)
    ident = result["association_sha256"]
    acknowledged = ack(native, ident, package)
    with access.db(root) as conn:
        conn.execute("DELETE FROM protected_replay_association_events WHERE association=?", (ident,))
    row = view(native)["associations"][0]
    assert row["association_status"] == "metadata_unavailable"
    assert row["handoff"] is None
    with pytest.raises(audit.AuditError, match="head or count"):
        store.history(root, actors["owner"], ident, acknowledged["event_head_sha256"])


def test_tampered_stored_metadata_unavailable(native):
    root, actors, plan_id = native
    result, package, _, _ = attach(native)
    ident = result["association_sha256"]
    with access.db(root) as conn:
        conn.execute("UPDATE protected_replay_associations SET payload='{}' WHERE digest=?", (ident,))
    assert view(native)["associations"][0]["association_status"] == "metadata_unavailable"
    assert not any(s["supplementary_research_jobs"] for s in view(native)["native_suites"])


def test_read_only_native_view_adapter(native):
    root, actors, plan_id = native
    result, package, _, _ = attach(native)
    ident = result["association_sha256"]
    ack(native, ident, package)
    html = web.dispatch(root, actors["owner"], "GET", web.PATH, {"plan_id": plan_id}).decode("utf-8")
    assert "Acknowledged supplementary metadata" in html
    assert "No clinical approval" in html
    assert "Inputs pending" in html
    assert "Dependency incomplete" in html
    assert "unit-00" not in html
    assert "duration_seconds" not in html
    assert "password" not in html.lower()
    assert web.dispatch(root, actors["owner"], "GET", "/other", {}) is None
    for method, query in (("POST", {"plan_id": plan_id}), ("GET", {}),
                          ("GET", {"plan_id": plan_id, "actor": "admin"})):
        with pytest.raises(access.AccessDenied):
            web.dispatch(root, actors["owner"], method, web.PATH, query)
    with pytest.raises(access.AccessDenied):
        web.dispatch(root, actors["reader"], "GET", web.PATH, {"plan_id": plan_id})


def test_native_audit_log_records_distinct_actions(native):
    root, actors, _ = native
    result, package, _, _ = attach(native)
    ack(native, result["association_sha256"], package)
    ident = result["association_sha256"]
    events = [r for r in access.audit(root, actors["admin"]) if r["object_id"] == ident]
    assert any(r["actor"] == "owner" and r["action"] == "protected-replay-associated" for r in events)
    assert any(r["actor"] == "admin" and r["action"] == "protected-replay-acknowledge" for r in events)
