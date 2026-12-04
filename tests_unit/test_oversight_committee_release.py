"""Native protected research release: explicit sharing, provenance and revocation."""
import copy
import json

import pytest

from caeval import buyer_plan
from caeval import committee_portable
from caeval import institution_access as access
from caeval import oversight_audit as audit
from caeval import oversight_committee_release as release
from caeval import oversight_institution_store as store
from caeval import oversight_institution_routes as routes
from caeval import oversight_institution_web as web
from tests_unit.test_oversight_institution_handoff import (
    workspace, native, attach, ack, d, create_native,
)


def inventory(root):
    with access.db(root) as conn:
        return release.committee_inventory(root,conn,{"fixture"})


def prepare(native):
    root,actors,plan=native
    result,package,_,_=attach(native)
    ident=result["association_sha256"]
    acknowledged=ack(native,ident,package)
    return ident,acknowledged["event_head_sha256"],package


def publish(native,ident,head):
    root,actors,plan=native
    return release.publish(root,actors["admin"],plan,ident,head,
                           d("sharing"),confirmed=True)["release_sha256"]


def find(root,ident):
    return next(row for row in inventory(root) if row["release_sha256"]==ident)


def test_no_automatic_sharing_and_admin_only(native):
    root,actors,plan=native
    ident,head,package=prepare(native)
    before=inventory(root)
    for actor in ("owner","other","observer","reader","disabled"):
        with pytest.raises(access.AccessDenied):
            release.publish(root,actors[actor],plan,ident,head,d("sharing"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        release.publish(root,actors["admin"],plan,ident,head,d("sharing"))
    with pytest.raises(audit.AuditError):
        release.publish(root,actors["admin"],plan,ident,store.ZERO,d("sharing"),confirmed=True)
    assert inventory(root)==before
    assert "Release committee metadata" not in web.render(root,actors["owner"],plan,actions=True).decode()
    assert "Release committee metadata" in web.render(root,actors["admin"],plan,actions=True).decode()


def test_pending_and_wrong_scope_cannot_release(native):
    root,actors,plan=native
    result,package,_,_=attach(native)
    ident=result["association_sha256"]
    with pytest.raises(audit.AuditError):
        publish(native,ident,store.ZERO)
    h=ack(native,ident,package)["event_head_sha256"]
    other=create_native(root,"wrong-release-scope")["plan_id"]
    with pytest.raises(audit.AuditError):
        release.publish(root,actors["admin"],other,ident,h,d("sharing"),confirmed=True)


def test_projection_is_minimal_and_counts_are_not_results(native):
    root,actors,plan=native
    ident,head,package=prepare(native)
    digest=publish(native,ident,head)
    row=find(root,digest)
    assert row["state"]=="current"
    p=row["projection"]
    assert p["buyer_plan_id"]==plan
    assert p["vendor_id"]=="fixture"
    assert p["job_count"]==4
    assert p["computation_counts"]["recomputed"]==2
    assert p["computation_counts"]["inputs_pending"]==1
    assert p["computation_counts"]["dependency_not_recomputed"]==1
    assert p["provenance"]=="standalone_replay"
    assert not p["canonical_requirement_satisfied"]
    assert not p["clinical_validation"]
    assert not p["decision_grade"]
    assert not p["deployment_authorized"]
    serialized=json.dumps(row)
    for secret in (ident,head,package["sha256"],"reviewer","reference_reviews",
                   "source_sha256","job_id","job_associations","sharing_basis_sha256",
                   "released_by","package_sha256","result_sha256"):
        assert secret not in serialized
    with pytest.raises(audit.AuditError):
        publish(native,ident,head)
    assert release.admin_status(root,actors["admin"],plan)[ident]["release_sha256"]==digest


def test_retraction_terminal_and_history_preserved(native):
    root,actors,plan=native
    ident,head,_=prepare(native)
    digest=publish(native,ident,head)
    frozen=copy.deepcopy(find(root,digest))
    for role in ("owner","observer","reader"):
        with pytest.raises(access.AccessDenied):
            release.retract(root,actors[role],plan,digest,d("retract"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        release.retract(root,actors["admin"],plan,digest,d("retract"))
    release.retract(root,actors["admin2"],plan,digest,d("retract"),confirmed=True)
    assert find(root,digest)=={"release_sha256":digest,"state":"retracted","projection":None}
    assert frozen["projection"]["job_count"]==4
    assert release.validate_inventory([frozen],{"fixture"})==[frozen]
    assert release.admin_status(root,actors["admin"],plan)[ident]["retracted"]
    with pytest.raises(audit.AuditError):
        release.retract(root,actors["admin"],plan,digest,d("retract-again"),confirmed=True)
    with pytest.raises(audit.AuditError):
        publish(native,ident,head)


def test_withdrawal_suppresses_previously_shared_counts(native):
    root,actors,plan=native
    ident,head,_=prepare(native)
    digest=publish(native,ident,head)
    store.withdraw(root,actors["admin"],ident,head,"institutional_withdrawal",
                   d("withdrawal"),confirmed=True)
    assert find(root,digest)=={"release_sha256":digest,
        "state":"association_withdrawn","projection":None}
    release.retract(root,actors["admin"],plan,digest,d("retract"),confirmed=True)
    assert find(root,digest)["state"]=="retracted"


def test_scope_stale_is_not_current(native,monkeypatch):
    root,actors,plan=native
    ident,head,_=prepare(native)
    digest=publish(native,ident,head)
    previous=store._current
    def stale(directory,historical,plan_id):
        return (False,historical) if plan_id==plan else previous(directory,historical,plan_id)
    monkeypatch.setattr(store,"_current",stale)
    assert find(root,digest)=={"release_sha256":digest,
        "state":"native_scope_stale","projection":None}


def test_routes_strict_confirmation_and_plan_binding(native):
    root,actors,plan=native
    ident,head,_=prepare(native)
    fields={"plan_id":plan,"association":ident,"expected_head":head,
            "basis_sha256":d("sharing"),"confirm":"yes"}
    with pytest.raises(access.AccessDenied):
        routes.write(root,actors["owner"],"/protected-replay-publish",fields)
    with pytest.raises(audit.AuditError):
        routes.write(root,actors["admin"],"/protected-replay-publish",dict(fields,extra="x"))
    with pytest.raises(audit.AuditError):
        routes.write(root,actors["admin"],"/protected-replay-publish",dict(fields,confirm="no"))
    action,url=routes.write(root,actors["admin"],"/protected-replay-publish",fields)
    assert action=="redirect" and plan in url
    digest=release.admin_status(root,actors["admin"],plan)[ident]["release_sha256"]
    fields={"plan_id":plan,"release":digest,"basis_sha256":d("retract"),"confirm":"yes"}
    assert routes.write(root,actors["admin"],"/protected-replay-retract",fields)[0]=="redirect"
    assert find(root,digest)["state"]=="retracted"


def test_portable_validation_rejects_promoted_or_private_fields(native):
    root,actors,plan=native
    ident,head,_=prepare(native)
    digest=publish(native,ident,head)
    row=find(root,digest)
    payload={"schema":"institution-committee-evidence/1","decision_grade":False,
             "vendors":[{"vendor_id":"fixture"}],"lifecycle_inventory":
             {"protected_research_publications":[row]}}
    def saved(p):
        return {"snapshot_id":buyer_plan._digest(p),"payload":p,"current":False,
                "dispositions":[],"decision_grade":False}
    assert committee_portable._snapshot(saved(payload))==payload
    for mutation in (
        lambda p:p.update(deployment_authorized=True),
        lambda p:p.update(source_sha256=d("secret")),
        lambda p:p.update(job_count=True),
        lambda p:p.update(job_count=1000000),
        lambda p:p.update(vendor_id="other"),
        lambda p:p["computation_counts"].update(recomputed=100),
        lambda p:p.update(provenance="clinically_validated"),
    ):
        changed=copy.deepcopy(payload)
        mutation(changed["lifecycle_inventory"]["protected_research_publications"][0]["projection"])
        with pytest.raises(audit.AuditError):
            committee_portable._snapshot(saved(changed))
    changed=copy.deepcopy(row)
    changed["state"]="retracted"
    with pytest.raises(audit.AuditError):
        release.validate_inventory([changed],{"fixture"})


@pytest.mark.parametrize("kind",["release_receipt","audit_event","orphan_retraction"])
def test_inventory_rejects_tampering(native,kind):
    root,actors,plan=native
    ident,head,_=prepare(native)
    digest=publish(native,ident,head)
    with access.db(root) as conn:
        prior=release.inspect_connection(conn)
        conn.execute("SAVEPOINT tamper")
        try:
            if kind=="release_receipt":
                conn.execute("UPDATE protected_committee_releases SET payload='{}' WHERE digest=?",(digest,))
            elif kind=="audit_event":
                conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(release.RELEASE_ACTION,digest))
            else:
                env=release._retraction(digest,"admin",d("bad"))
                conn.execute("INSERT INTO protected_committee_retractions VALUES(?,?,?)",
                    (digest,env["sha256"],audit._canonical(env).decode("ascii")))
            with pytest.raises(audit.AuditError):
                release.inspect_connection(conn)
            assert release.committee_inventory(root,conn,{"fixture"})==[
                {"release_sha256":None,"state":"unavailable","projection":None}]
        finally:
            conn.execute("ROLLBACK TO tamper")
            conn.execute("RELEASE tamper")
        assert release.inspect_connection(conn)==prior


def test_exhaustive_small_computation_rosters():
    """Enumerate all five computation status counts in [0,3], nonempty."""
    import itertools
    from caeval import oversight_institution_handoff as handoff
    statuses=sorted(handoff.STATUSES)
    plan={"plan_id":d("plan"),"vendor_id":"fixture","plan":{"target":{"version":"1"}}}
    for counts in itertools.product(range(4),repeat=len(statuses)):
        if not sum(counts):
            continue
        totals=dict(zip(statuses,counts))
        rows=[{"computation_status":s,"job_id":"PRIVATE","source_sha256":"SECRET"}
              for s,n in totals.items() for _ in range(n)]
        for linked in (False,True):
            metadata={"buyer_plan_id":plan["plan_id"],"job_associations":rows,
                      "job_status_counts":{k:v for k,v in totals.items() if v},
                      "job_count":len(rows)}
            if linked:
                metadata["native_study_replay_provenance"]={"private":"SECRET"}
            p=release._projection(plan,metadata)
            assert p["computation_counts"]==totals and p["job_count"]==len(rows)
            assert "PRIVATE" not in json.dumps(p) and "SECRET" not in json.dumps(p)
            assert p["provenance"]==("native_physician_study_replay" if linked else "standalone_replay")
            row={"release_sha256":d("release"),"state":"current","projection":p}
            assert release.validate_inventory([row],{"fixture"})==[row]
            for state in release.STATES[1:]:
                with pytest.raises(audit.AuditError):
                    release.validate_inventory([dict(row,state=state)],{"fixture"})
                assert release.validate_inventory([dict(row,state=state,projection=None)],{"fixture"})
            for field in ("clinical_validation","decision_grade","deployment_authorized",
                          "canonical_requirement_satisfied"):
                with pytest.raises(audit.AuditError):
                    release.validate_projection(dict(p,**{field:True}))
            for changes in ({"job_count":True},{"job_count":p["job_count"]+1},
                            {"raw_source":"SECRET"}):
                with pytest.raises(audit.AuditError):
                    release.validate_projection(dict(p,**changes))


def test_committee_lifecycle_inventory_has_same_released_projection_for_all_roles(native):
    from caeval import institution_dossier
    root,actors,plan=native
    ident,head,_=prepare(native)
    digest=publish(native,ident,head)
    expected=inventory(root)
    for role in ("admin","owner","other","observer"):
        result=institution_dossier.collect(root,actors[role],{"fixture"})
        assert result["protected_research_publications"]==expected
    with pytest.raises(access.AccessDenied):
        institution_dossier.collect(root,actors["reader"],{"fixture"})
    release.retract(root,actors["admin"],plan,digest,d("retract"),confirmed=True)
    after=institution_dossier.collect(root,actors["observer"],{"fixture"})
    assert next(row for row in after["protected_research_publications"]
                if row["release_sha256"]==digest)["projection"] is None
