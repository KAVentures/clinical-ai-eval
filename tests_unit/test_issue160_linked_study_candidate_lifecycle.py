"""Source-bound study, competing candidate, committee and monitor acceptance.

Uses the existing real protected study/replay bridge, restricted metadata
handoff, committee publication, monitor ingestion, and recovery services.
The clinical material, roles and attestations are synthetic fixtures.
No new service or clinical approval path is introduced.
"""
import copy
import os

import pytest

from caeval import buyer_agent as buyer
from caeval import buyer_plan
from caeval import committee_portable as portable
from caeval import institution_access as access
from caeval import institution_backup as backup
from caeval import institution_committee as committee
from caeval import institution_lifecycle_monitor as monitor
from caeval import institution_lifecycle_preflight as preflight
from caeval import monitor_ingestion as ingestion
from caeval import oversight_audit as audit
from caeval import oversight_committee_release as release
from caeval import oversight_institution_store as store
from caeval import oversight_native_audit as native
from caeval import oversight_native_source_dossier as source_dossier
from caeval import oversight_native_study_lock as registration
from caeval import oversight_replay_package as replay
from caeval import oversight_study_ledger as ledger
from caeval import oversight_study_replay_bridge as bridge
from caeval import unified_assessment as unified
from tests_unit.test_oversight_study_replay_bridge import prepare, complete
from tests_unit.test_oversight_institution_handoff import create_native, bundle as standalone_bundle
from tests_unit.test_oversight_native_audit import PASSWORD
from tests_unit.test_oversight_native_source import d
from tests_unit.test_lifecycle_monitor import spec, report

pytestmark = pytest.mark.skipif(
    os.name != "posix" or not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd,
    reason="owner-only POSIX native source custody required",
)


def publications(root, actor):
    result = committee.overview(root, actor)
    assert result["decision_grade"] is False
    # The canonical dossier omits the optional field when no release exists.
    rows = result["lifecycle_inventory"].get("protected_research_publications", [])
    assert len({r["release_sha256"] for r in rows}) == len(rows)
    return {r["release_sha256"]: r for r in rows}


def snapshot_publications(snapshot):
    return {r["release_sha256"]: r for r in snapshot["payload"]["lifecycle_inventory"][
        "protected_research_publications"]}


def restricted(root, actor, plan_id):
    p = store.overview(root, actor, plan_id)["payload"]
    assert p["native_selection_modified"] is False
    assert p["native_claim_authority_modified"] is False
    assert p["package_replayed_during_view"] is False
    assert all(p[k] is False for k in ("clinical_validation", "decision_grade", "deployment_authorized"))
    assert not any(row["canonical_requirement_satisfied"] for row in p["native_suites"])
    return p


def acknowledge(root, actors, association, package, **extra):
    result = store.acknowledge(root, actors["admin"], association, store.ZERO,
                               package, package["sha256"], d("synthetic-distinct-admin-review"),
                               confirmed=True, **extra)
    assert result["association_status"] == "acknowledged_metadata_only"
    assert result["decision_grade"] is False
    assert result["deployment_authorized"] is False
    return result["event_head_sha256"]


def publish(root, admin, plan_id, association, head):
    p = release.publish(root, admin, plan_id, association, head,
                        d("synthetic-committee-sharing:" + plan_id), confirmed=True)
    assert p["decision_grade"] is False
    return p["release_sha256"]


def create_monitor(root, actors, programme, vendor):
    admin = actors["admin"]
    raw = spec(programme)
    raw.update(monitor_id="linked-source-monitor-" + vendor, vendor_id=vendor)
    p = monitor.preview(root, admin, raw)
    ident = monitor.freeze(root, admin, raw, p["digest"], confirmed=True)
    grant = ingestion.issue(root, admin, {
        "monitor_id": ident, "owner": "owner", "scopes": ["report", "check"],
        "ttl_seconds": 3600, "max_uses": 8,
    }, confirmed=True)
    event = {"schema": "lifecycle-ingestion/1", "request_id": "initial-" + vendor,
             "events": [{"kind": "report", "document": report(p, n=2)}], "confirmed": True}
    receipt = ingestion.submit(root, grant["bearer_token"], event)
    assert ingestion.submit(root, grant["bearer_token"], event) == receipt
    return ident, p, grant, event, receipt


def assert_source_bridge(bundle, pins, original):
    verified = bridge.verify(bundle, pins)
    assert verified["original_report_equality_checked"] is True
    assert verified["clinical_scope_equivalence_verified"] is False
    assert verified["external_source_bytes_checked"] is False
    assert verified["external_preregistration_verified"] is False
    package = verified["replay_package"]
    jobs = {row["job_id"]: row for row in replay.verify(package, package["sha256"])["report"]["payload"]["job_results"]}
    assert jobs["fixed"]["result"] == original["payload"]["audit_report"]
    assert jobs["evaluator-present"]["result"] == original["payload"]["evaluator_reports"][0]["report"]
    assert jobs["evaluator-missing"]["result"] is None
    assert jobs["evaluator-missing"]["status"] == "inputs_pending"
    return package


def portable_view(root, actor, snapshot_id, expected_rows, current):
    """Metadata-only offline export with exact frozen publication projection."""
    document = portable.export(root, actor, snapshot_id, confirmed=True)
    receipt = portable.verify(document, expected_digest=document["digest"])
    assert receipt["snapshot_id"] == snapshot_id
    assert receipt["expected_digest_matched"] is True
    assert receipt["snapshot_current_at_export"] is current
    assert snapshot_publications(document["snapshot"]) == expected_rows
    assert document["attachments"] == {"documents": {}, "experimental_reports": {}}
    assert receipt["documents_byte_verified"] == []
    assert receipt["experimental_reports_replayed"] == []
    assert receipt["canonical_manifests_verified"] == []
    assert receipt["decision_grade"] is False
    assert receipt["deployment_authorized"] is False
    # Even the administrator's ordinary export does not attach private
    # study material. No raw independent labels or evidence package
    # can be reconstructed from the deliberately minimized projection.
    assert portable.verify(document)["expected_digest_matched"] is False
    return document


def assert_portable_rejects_malformed_projection(document):
    """Re-seal both nested snapshot and outer dossier, not just corrupt a hash.

    The test uses an export with no recorded dispositions so the mutated
    snapshot ID does not incidentally invalidate an unrelated disposition.
    """
    assert document["snapshot"]["dispositions"] == []
    mutations = (
        "duplicate_release", "unknown_state", "missing_projection",
        "foreign_vendor", "wrong_counts", "bool_count", "bad_provenance",
        "extra_private_field", "clinical", "canonical", "deployment",
        "withdrawn_with_metadata", "unavailable_with_digest_and_metadata",
        "bad_release_digest",
    )
    for mutation in mutations:
        doc = copy.deepcopy(document)
        rows = doc["snapshot"]["payload"]["lifecycle_inventory"]["protected_research_publications"]
        row = next(r for r in rows if r["state"] == "current")
        p = row["projection"]
        if mutation == "duplicate_release":
            rows.append(copy.deepcopy(row))
        elif mutation == "unknown_state":
            row["state"] = "approved"
        elif mutation == "missing_projection":
            row["projection"] = None
        elif mutation == "foreign_vendor":
            p["vendor_id"] = "not-in-the-buyer-register"
        elif mutation == "wrong_counts":
            p["computation_counts"]["recomputed"] += 1
        elif mutation == "bool_count":
            p["job_count"] = True
        elif mutation == "bad_provenance":
            p["provenance"] = "independently_clinically_validated"
        elif mutation == "extra_private_field":
            p["raw_patient_reference"] = "synthetic-private-marker"
        elif mutation == "clinical":
            p["clinical_validation"] = True
        elif mutation == "canonical":
            p["canonical_requirement_satisfied"] = True
        elif mutation == "deployment":
            p["deployment_authorized"] = True
        elif mutation == "withdrawn_with_metadata":
            row["state"] = "association_withdrawn"
        elif mutation == "unavailable_with_digest_and_metadata":
            row["state"] = "unavailable"
        else:
            row["release_sha256"] = "not-a-digest"
        doc["snapshot"]["snapshot_id"] = buyer_plan._digest(doc["snapshot"]["payload"])
        doc["digest"] = buyer_plan._digest({k: v for k, v in doc.items() if k != "digest"})
        with pytest.raises((audit.AuditError, buyer.BuyerError)):
            portable.verify(doc, expected_digest=doc["digest"])


def assert_no_private_reference_reviews(document):
    """Distinguish the exact empty public imaging inventory from private data.

    This fixture creates no imaging study. The unrelated canonical inventory
    field happens to contain the substring "reference_reviews". Exempt only
    that one empty field at its expected structural location; keep scanning
    the rest of the entire dossier, including values and nested keys.
    """
    inspected = copy.deepcopy(document)
    inventory = inspected["snapshot"]["payload"]["lifecycle_inventory"]
    assert inventory.pop("diagnostic_imaging_reference_reviews") == []
    assert b"reference_reviews" not in audit._canonical(inspected)


def test_reference_review_privacy_assertion_exempts_only_empty_public_inventory():
    doc = {"snapshot": {"payload": {"lifecycle_inventory": {
        "diagnostic_imaging_reference_reviews": [], "protected_research_publications": [],
    }}}}
    assert_no_private_reference_reviews(doc)
    for mutation in ("nonempty_public_inventory", "private_key", "private_value",
                     "misplaced_public_inventory", "nested_private_key"):
        changed = copy.deepcopy(doc)
        inv = changed["snapshot"]["payload"]["lifecycle_inventory"]
        if mutation == "nonempty_public_inventory":
            inv["diagnostic_imaging_reference_reviews"] = [{"reference_reviews": []}]
        elif mutation == "private_key":
            changed["reference_reviews"] = []
        elif mutation == "private_value":
            inv["protected_research_publications"] = ["reference_reviews"]
        elif mutation == "misplaced_public_inventory":
            changed["diagnostic_imaging_reference_reviews"] = []
        else:
            inv["protected_research_publications"] = [{"raw_reference_reviews": []}]
        with pytest.raises(AssertionError):
            assert_no_private_reference_reviews(changed)


def test_native_source_linked_research_withdrawal_and_recovery_is_candidate_scoped(tmp_path):
    item = prepare(tmp_path)
    root, actors, tokens = item["workspace"]
    admin, owner, observer = (actors[k] for k in ("admin", "owner", "observer"))
    primary = item["buyer_id"]
    # A competing candidate can have standalone synthetic computations,
    # but must not acquire this prospectively locked study's provenance.
    buyer.add_vendor(root, "competitor", "Fictional competing system")
    competitor = create_native(root, "competitor-v1", vendor="competitor")["plan_id"]
    bundle, pins, original = complete(item)
    package = assert_source_bridge(bundle, pins, original)
    mappings = bridge.index(bundle, pins)["payload"]["mappings"]
    extra = {"source_bridge": bundle, "source_bridge_pins": pins}
    original_pin = pins["ledger_dossier_sha256"]
    original_head = pins["ledger_head_sha256"]
    assert ledger.verify_dossier(original, original_pin, original_head)
    assert restricted(root, admin, primary)["associations"] == []
    assert restricted(root, admin, competitor)["associations"] == []
    with pytest.raises(audit.AuditError):
        store.attach(root, owner, competitor, item["target"], package, package["sha256"],
                     mappings, d("custody"), confirmed=True, **extra)
    assert restricted(root, admin, competitor)["associations"] == []

    a = store.attach(root, owner, primary, item["target"], package, package["sha256"],
                     mappings, d("custody"), confirmed=True, **extra)["association_sha256"]
    b_target, b_package, b_mappings, _ = standalone_bundle(root, competitor)
    b = store.attach(root, owner, competitor, b_target, b_package, b_package["sha256"],
                     b_mappings, d("standalone-custody"), confirmed=True)["association_sha256"]
    assert a != b
    assert not publications(root, observer)
    with pytest.raises(audit.AuditError):
        publish(root, admin, primary, a, store.ZERO)
    with pytest.raises(audit.AuditError):
        store.acknowledge(root, admin, a, store.ZERO, package, package["sha256"],
                          d("missing-link-provenance"), confirmed=True)
    with pytest.raises(access.AccessDenied):
        store.acknowledge(root, owner, a, store.ZERO, package, package["sha256"],
                          d("own-acknowledgement"), confirmed=True, **extra)
    a_head = acknowledge(root, actors, a, package, **extra)
    b_head = acknowledge(root, actors, b, b_package)
    with pytest.raises(audit.AuditError):
        publish(root, admin, competitor, a, a_head)
    assert not publications(root, observer)
    ap = publish(root, admin, primary, a, a_head)
    bp = publish(root, admin, competitor, b, b_head)
    assert ap != bp
    rows = publications(root, observer)
    assert set(rows) == {ap, bp}
    assert rows[ap]["state"] == rows[bp]["state"] == "current"
    a_projection = rows[ap]["projection"]
    b_projection = rows[bp]["projection"]
    assert a_projection["provenance"] == "native_physician_study_replay"
    assert a_projection["buyer_plan_id"] == primary
    assert a_projection["vendor_id"] == "fixture"
    assert a_projection["computation_counts"]["recomputed"] == 2
    assert a_projection["computation_counts"]["inputs_pending"] == 1
    assert a_projection["job_count"] == 3
    assert b_projection["provenance"] == "standalone_replay"
    assert b_projection["buyer_plan_id"] == competitor
    assert b_projection["vendor_id"] == "competitor"
    assert b_projection["computation_counts"]["recomputed"] == 2
    assert b_projection["computation_counts"]["inputs_pending"] == 1
    assert b_projection["computation_counts"]["dependency_not_recomputed"] == 1
    assert b_projection["job_count"] == 4
    for p in (a_projection, b_projection):
        assert not any(p[k] for k in ("canonical_requirement_satisfied", "clinical_validation",
                                      "decision_grade", "deployment_authorized"))
    minimized = audit._canonical(rows)
    for private in (a, b, a_head, b_head, original_head, original_pin, package["sha256"],
                    bundle["sha256"], "reference_reviews", "duration_seconds",
                    "canonical_ledger_dossier", "Synthetic fictional", "private-native-patient"):
        assert private.encode("ascii") not in minimized
    # Owner and administrator can inspect exact restricted metadata;
    # neither an unrelated operator nor observer can retrieve the study.
    for plan_id, association in ((primary, a), (competitor, b)):
        assert [r["association_sha256"] for r in restricted(root, owner, plan_id)["associations"]] == [association]
        assert restricted(root, actors["other"], plan_id)["associations"] == []
        with pytest.raises(access.AccessDenied):
            restricted(root, observer, plan_id)
    with pytest.raises(access.AccessDenied):
        native.dossier(root, observer, item["id"], original_head)

    raw = {"programme_id": "source-bound-competing-programme",
           "plans": [primary, competitor],
           "requirements": [
               {"id": "fhir-primary", "kind": "fhir", "plan_id": primary, "family": None},
               {"id": "fhir-competitor", "kind": "fhir", "plan_id": competitor, "family": None},
           ]}
    p = unified.preview(root, admin, raw)
    programme = unified.freeze(root, admin, raw, p["digest"], confirmed=True)
    c = unified.status(root, observer, programme)
    assert not c["all_planned_sources_available"]
    assert not c["canonical_requirements_satisfied"]
    assert not c["deployment_authorized"]
    # Replayed research jobs are deliberately not canonical FHIR source
    # execution or automatically linked evidence in the native programme.
    assert all(r["state"] == "unlinked" for r in c["requirements"])
    ma, pa, ga, ea, ra = create_monitor(root, actors, programme, "fixture")
    mb, pb, gb, eb, rb = create_monitor(root, actors, programme, "competitor")
    ta, tb = ga["bearer_token"], gb["bearer_token"]
    assert ta != tb
    with pytest.raises((access.AccessDenied, ValueError)):
        ingestion.submit(root, ta, eb)
    with pytest.raises((access.AccessDenied, ValueError)):
        ingestion.submit(root, tb, ea)
    feed_a, feed_b = ingestion.check(root, ta), ingestion.check(root, tb)
    original_a, original_b = monitor.detail(root, admin, ma), monitor.detail(root, admin, mb)

    old = committee.freeze(root, admin)["snapshot_id"]
    assert committee.snapshot(root, observer, old)["current"]
    assert snapshot_publications(committee.snapshot(root, observer, old)) == rows
    exported_before = portable_view(root, observer, old, rows, True)
    assert portable_view(root, admin, old, rows, True) == exported_before
    with pytest.raises(access.AccessDenied):
        portable.export(root, observer, old)
    assert_portable_rejects_malformed_projection(exported_before)
    # A recipient can identify the exact expected original export only
    # through its separately communicated digest.
    path_before = tmp_path / "portable-before.json"
    path_before.write_bytes(portable.encode(exported_before))
    assert portable.load(path_before) == exported_before
    assert_no_private_reference_reviews(portable.load(path_before))
    for private in (a, b, a_head, b_head, original_head, original_pin,
                    package["sha256"], bundle["sha256"], ta, tb,
                    "duration_seconds", "patient_group_key"):
        assert private.encode("ascii") not in path_before.read_bytes()
    # Historical association withdrawal is explicit and terminal, not a
    # clinical control. It cannot change the other candidate or monitor.
    with pytest.raises(audit.AuditError):
        store.withdraw(root, admin, a, a_head, "institutional_withdrawal", d("wrong-plan"),
                       expected_plan=competitor, confirmed=True)
    with pytest.raises(access.AccessDenied):
        store.withdraw(root, owner, a, a_head, "institutional_withdrawal", d("wrong-role"),
                       expected_plan=primary, confirmed=True)
    withdrawn = store.withdraw(root, admin, a, a_head, "source_custody_uncertain",
                               d("synthetic-custody-concern"), expected_plan=primary, confirmed=True)
    whead = withdrawn["event_head_sha256"]
    assert withdrawn["association_status"] == "withdrawn"
    history = store.history(root, owner, a, whead)
    assert len(history["payload"]["events"]) == 2
    assert history["payload"]["events"][1]["payload"]["previous_event_sha256"] == a_head
    assert history["payload"]["signature_present"] is False
    assert restricted(root, admin, primary)["associations"][0]["association_status"] == "withdrawn"
    assert restricted(root, admin, competitor)["associations"][0]["association_status"] == "acknowledged_metadata_only"
    with pytest.raises(audit.AuditError):
        store.reverify(root, owner, a, whead, package, package["sha256"], **extra)
    assert store.reverify(root, owner, b, b_head, b_package, b_package["sha256"])["payload"]["package_recomputed"]
    after = publications(root, observer)
    assert after[ap] == {"release_sha256": ap, "state": "association_withdrawn", "projection": None}
    assert after[bp] == rows[bp]
    assert monitor.detail(root, admin, ma) == original_a
    assert monitor.detail(root, admin, mb) == original_b
    assert ingestion.check(root, ta) == feed_a and ingestion.check(root, tb) == feed_b
    historical = committee.snapshot(root, observer, old)
    assert not historical["current"]
    assert snapshot_publications(historical) == rows
    with pytest.raises(access.AccessDenied):
        committee.disposition(root, admin, old, "defer", "Synthetic stale snapshot")
    new = committee.freeze(root, admin)["snapshot_id"]
    assert new != old
    assert snapshot_publications(committee.snapshot(root, observer, new)) == after
    exported_historical = portable_view(root, observer, old, rows, False)
    exported_after = portable_view(root, observer, new, after, True)
    assert exported_before["digest"] != exported_historical["digest"]
    assert exported_before["snapshot"]["snapshot_id"] == exported_historical["snapshot"]["snapshot_id"]
    assert exported_before["snapshot"]["payload"] == exported_historical["snapshot"]["payload"]
    assert exported_before["digest"] != exported_after["digest"]
    assert_portable_rejects_malformed_projection(exported_after)
    # Exact historical export remains independently byte-verifiable;
    # neither a later current snapshot nor a fresh historical export
    # can satisfy the original expected export pin.
    for later in (exported_historical, exported_after):
        with pytest.raises(buyer.BuyerError):
            portable.verify(later, expected_digest=exported_before["digest"])
    assert portable.verify(portable.load(path_before),
                           expected_digest=exported_before["digest"])["snapshot_current_at_export"]
    # A separately re-sealed valid minimized projection could be a
    # different document. The pinned original, rather than a structural
    # verifier alone, is needed to refuse that substitution.
    changed = copy.deepcopy(exported_before)
    candidate = next(r for r in changed["snapshot"]["payload"]["lifecycle_inventory"][
        "protected_research_publications"] if r["release_sha256"] == ap)
    candidate["state"] = "association_withdrawn"
    candidate["projection"] = None
    changed["snapshot"]["snapshot_id"] = buyer_plan._digest(changed["snapshot"]["payload"])
    changed["digest"] = buyer_plan._digest({k: v for k, v in changed.items() if k != "digest"})
    assert not portable.verify(changed)["expected_digest_matched"]
    with pytest.raises(buyer.BuyerError):
        portable.verify(changed, expected_digest=exported_before["digest"])
    disposition = committee.disposition(root, admin, new, "defer", "Synthetic independent evidence missing")
    assert disposition["deployment_authorized"] is False
    exported_decision = portable_view(root, observer, new, after, True)
    assert exported_decision["snapshot"]["snapshot_id"] == new
    assert exported_decision["digest"] != exported_after["digest"]
    assert portable.verify(exported_decision, expected_digest=exported_decision["digest"])["n_dispositions"] == 1
    changed_decision = copy.deepcopy(exported_decision)
    changed_decision["snapshot"]["dispositions"][0]["disposition"] = "approve_purchase"
    changed_decision["digest"] = buyer_plan._digest({k: v for k, v in changed_decision.items() if k != "digest"})
    with pytest.raises(buyer.BuyerError):
        portable.verify(changed_decision, expected_digest=changed_decision["digest"])

    # Backup the native workspace only. The independently held private
    # source directory and bridge package are not in the workspace.
    with access.db(root) as conn:
        register_checkpoint = registration.inspect_connection(conn)
    assert register_checkpoint["payload"]["registration_count"] == 1
    initial = preflight.check(root, services_stopped=True)
    assert initial["ok"] and not initial["deployment_authorized"]
    assert initial["authorization_counts"]["unrevoked_monitor_ingestion_grants"] == 2
    output = tmp_path / "linked-native-backup"
    restored = tmp_path / "linked-native-restored"
    backup.create(root, output, services_stopped=True)
    recovery = backup.restore(output, restored, services_stopped=True)
    assert recovery["monitoring_ingestion_grants_revoked"]
    assert recovery["sessions_revoked"]
    assert not recovery["decision_grade"]
    checked = preflight.check(restored, services_stopped=True, expect_restored=True)
    assert checked["ok"] and checked["restored_authorization_cleared"]
    assert checked["protected_metadata_checkpoint"] == initial["protected_metadata_checkpoint"]
    for token in (ta, tb):
        with pytest.raises(access.AccessDenied):
            ingestion.check(restored, token)
    with pytest.raises(access.AccessDenied):
        access.session(restored, tokens["owner"])
    with access.db(restored) as conn:
        assert registration.check_checkpoint(conn, register_checkpoint,
                                             register_checkpoint["sha256"]) == register_checkpoint
    restored_admin_token = access.login(restored, "admin", PASSWORD)
    restored_owner_token = access.login(restored, "owner", PASSWORD)
    try:
        adm = access.session(restored, restored_admin_token)
        own = access.session(restored, restored_owner_token)
        assert publications(restored, adm) == after
        assert snapshot_publications(committee.snapshot(restored, adm, old)) == rows
        assert snapshot_publications(committee.snapshot(restored, adm, new)) == after
        assert portable_view(restored, adm, old, rows, False) == exported_historical
        assert portable_view(restored, adm, new, after, True) == exported_decision
        assert portable.verify(portable.load(path_before),
                               expected_digest=exported_before["digest"])["n_dispositions"] == 0
        assert store.history(restored, own, a, whead) == history
        recovered_dossier = native.dossier(restored, own, item["id"], original_head)
        assert recovered_dossier == original
        assert ledger.verify_dossier(recovered_dossier, original_pin, original_head)
        recovered_source = source_dossier.export(
            restored, own, item["id"], pins["native_binding_sha256"], pins["source_roster_sha256"],
            original_pin, original_head)
        assert recovered_source == bundle["payload"]["source_dossier"]
        assert assert_source_bridge(bundle, pins, recovered_dossier) == package
        assert store.reverify(restored, own, b, b_head, b_package, b_package["sha256"])["payload"]["package_recomputed"]
        with pytest.raises(audit.AuditError):
            store.reverify(restored, own, a, whead, package, package["sha256"], **extra)
    finally:
        access.logout(restored, restored_admin_token)
        access.logout(restored, restored_owner_token)

    # Restoring a backup clears authorization in the copy, not the
    # original instance. Raw source bytes are not asserted restored.
    assert ingestion.check(root, ta) == feed_a and ingestion.check(root, tb) == feed_b
    assert ingestion.submit(root, ta, ea) == ra and ingestion.submit(root, tb, eb) == rb
    assert access.session(root, tokens["owner"])["user_id"] == "owner"
