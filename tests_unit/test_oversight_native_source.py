"""Synthetic native source custody, authenticated delivery and receipt integrity.

No patient information or real clinical assessment. These fixtures
exercise the native holdout integrity receipt, original audit ledger,
native accounts and mounted institutional browser using synthetic text.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import sqlite3

import pytest

from caeval import dataset_integrity as dataset
from caeval import institution_access as access
from caeval import institution_backup as backup
from caeval import institution_deployment as deployment
from caeval import institution_retention as retention
from caeval import institution_web as web
from caeval import oversight_audit as audit
from caeval import oversight_holdout_bridge as bridge
from caeval import oversight_native_audit as native
from caeval import oversight_native_audit_cli as native_cli
from caeval import oversight_native_source as source
from caeval import oversight_source_projection as projection
from caeval import oversight_source_cli as source_cli
from caeval import oversight_institution_cli as local
from caeval import oversight_replay_io as io
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_institution_live import request, ORIGIN, private_directory
from tests_unit.test_oversight_native_audit import make_workspace, study_id, head, finish, PASSWORD

pytestmark=pytest.mark.skipif(os.name!="posix" or not hasattr(os,"O_NOFOLLOW") or
                               os.open not in os.supports_dir_fd,
                               reason="owner-only POSIX native source custody required")
KEY=b"n"*32
OPAQUE=b"o"*32
SEED="24"*32


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def make_source(i):
    return {"schema":projection.SOURCE_SCHEMA,
            "case_as_shown":"Synthetic fictional case "+str(i)+" <script>not executable</script>",
            "candidate_response":"Synthetic fictional response "+str(i)}


def fixture_inputs(prefix="source-fixture",n=6):
    objects=[make_source(i) for i in range(n)]
    manifest=[{"record_id":"development-private","partition":"train",
               "patient_key":"development-patient","lineage_key":"development-lineage",
               "content_sha256":d("development-content"),"site_key":"development-site",
               "observed_at":"2025-01-01"}]
    for i,value in enumerate(objects):
        manifest.append({"record_id":"private-native-record-"+str(i),"partition":"test",
            "patient_key":"private-native-patient-"+str(i),"lineage_key":"private-native-lineage-"+str(i),
            "content_sha256":projection.content_digest(value),"site_key":"private-test-site",
            "observed_at":"2025-02-01"})
    receipt=dataset.audit(manifest,KEY,design="temporal_site")
    metadata=[{"record_id":r["record_id"],"stratum_id":"all",
               "priority":i,"estimated_review_seconds":30}
              for i,r in enumerate(manifest) if r["partition"]=="test"]
    settings={"study_id":prefix,"endpoint_id":"synthetic-event",
        "protocol_sha256":d(prefix+":protocol"),"strata":[{"stratum_id":"all","sample_size":3}],
        "discovery_budget":1,"seed_commitment":audit.seed_commitment(SEED),
        "alpha_basis_points":500,"ceiling_basis_points":1000,
        "primary_reviewers":["a","b"],"adjudicator":"c"}
    inputs=(manifest,receipt,KEY,OPAQUE,metadata,settings)
    bound=bridge.freeze(*inputs)
    roster=projection.prepare(*inputs,bound,bound["sha256"],
                              governance_basis_sha256=d("governance"))
    plan=bound["payload"]["audit_plan"]
    return inputs,bound,plan,roster,objects


def stage_objects(workspace,root,objects):
    for value in objects:
        digest=projection.content_digest(value)
        result=source_cli.stage(workspace,root,value,digest,confirmed=True)
        assert result["content_sha256"]==digest


def start(ws,root,prefix="source-fixture",*,open_draw=True):
    directory,actors,_=ws
    inputs,bound,plan,roster,objects=fixture_inputs(prefix)
    stage_objects(directory,root,objects)
    created=native.create(directory,actors["owner"],plan,plan["sha256"],
                          roster["sha256"],confirmed=True,source_roster=roster,source_root=root)
    if open_draw:
        created=native.draw(directory,actors["owner"],study_id(created),head(created),
                            SEED,confirmed=True)
    return plan,roster,objects,created


@pytest.fixture
def prepared(tmp_path):
    base=tmp_path.resolve()
    ws=make_workspace(base/"workspace")
    root=private_directory(base/"external-custody")
    plan,roster,objects,opened=start(ws,root)
    return ws,root,plan,roster,objects,study_id(opened)


def packet(ws,ident,who):
    directory,actors,_=ws
    return native.reviewer_packet(directory,actors[who],ident)


def release(ws,root,ident,who,p=None,unit=None):
    directory,actors,_=ws
    p=p or packet(ws,ident,who)
    unit=unit or p["payload"]["assignments"][0]["unit_id"]
    return source.release(directory,actors[who],ident,p["sha256"],unit,root)


def verdict(ws,ident,who,p,unit,label="non_event"):
    directory,actors,_=ws
    return native.submit(directory,actors[who],ident,p["sha256"],
        [{"unit_id":unit,"label":label,"duration_seconds":30}],confirmed=True)


def test_native_holdout_projection_exact_and_no_raw_native_identifiers(tmp_path):
    inputs,bound,plan,roster,objects=fixture_inputs()
    indexed=projection.verify(plan,plan["sha256"],roster,roster["sha256"])
    assert len(indexed)==6
    assert {r["projection_sha256"] for r in indexed.values()}=={
        projection.content_digest(value) for value in objects}
    raw=audit._canonical(roster)
    for private in (b"private-native-record",b"private-native-patient",b"private-native-lineage",
                    b"private-test-site",b"Synthetic fictional",b"stratum_id",b"priority"):
        assert private not in raw
    changed=copy.deepcopy(inputs[0])
    changed[-1]["content_sha256"]=d("changed content")
    with pytest.raises(audit.AuditError):
        projection.prepare(changed,*inputs[1:],bound,bound["sha256"],
                           governance_basis_sha256=d("governance"))
    for mutate in (
        lambda p:p["units"].pop(),
        lambda p:p["units"].reverse(),
        lambda p:p["units"][0].update(source_sha256=d("wrong source")),
        lambda p:p["units"][0].update(projection_sha256=p["units"][1]["projection_sha256"]),
        lambda p:p.update(deployment_authorized=True),
        lambda p:p["units"][0].update(record_id="private-native-record"),
    ):
        p=copy.deepcopy(roster["payload"])
        mutate(p)
        forged=audit._seal(projection.SCHEMA,p)
        with pytest.raises(audit.AuditError):
            projection.verify(plan,plan["sha256"],forged,forged["sha256"])
    with pytest.raises(audit.AuditError):
        projection.verify(plan,plan["sha256"],roster,d("wrong independent pin"))


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(reference_label="event"),
    lambda p:p.update(stratum_id="all"),
    lambda p:p.update(schema="arbitrary"),
    lambda p:p.update(case_as_shown=" "),
    lambda p:p.update(case_as_shown="bad\x00text"),
    lambda p:p.update(case_as_shown="\ud800"),
    lambda p:p.update(candidate_response="x"*(projection.MAX_TEXT+1)),
    lambda p:p.update(candidate_response=["not text"]),
])
def test_projection_allowlist_rejects_bad_fields(mutate):
    p=make_source(0)
    mutate(p)
    with pytest.raises(audit.AuditError):
        projection.content_digest(p)


def test_source_staging_requires_exact_pin_and_separate_private_root(tmp_path):
    base=tmp_path.resolve()
    workspace=base/"workspace"
    workspace.mkdir(mode=0o700)
    root=private_directory(base/"external")
    p=make_source(0)
    digest=projection.content_digest(p)
    with pytest.raises(audit.AuditError):
        source_cli.stage(workspace,root,p,digest)
    with pytest.raises(audit.AuditError):
        source_cli.stage(workspace,root,p,d("wrong"),confirmed=True)
    with pytest.raises(audit.AuditError):
        projection.private_root(workspace,workspace)
    with pytest.raises(audit.AuditError):
        projection.private_root(workspace,base)
    nested=private_directory(workspace/"nested")
    with pytest.raises(audit.AuditError):
        projection.private_root(workspace,nested)
    linked=base/"linked"
    linked.symlink_to(root,target_is_directory=True)
    with pytest.raises(audit.AuditError):
        projection.private_root(workspace,linked)
    root.chmod(0o755)
    with pytest.raises(audit.AuditError):
        projection.private_root(workspace,root)
    root.chmod(0o700)
    assert source_cli.stage(workspace,root,p,digest,confirmed=True)["published_new"]
    assert not source_cli.stage(workspace,root,p,digest,confirmed=True)["published_new"]
    assert projection.load(workspace,root,digest)==p
    f=root/(digest+".json")
    f.chmod(0o644)
    with pytest.raises(audit.AuditError):
        projection.load(workspace,root,digest)
    f.chmod(0o600)
    f.write_bytes(json.dumps(p,indent=2).encode())
    with pytest.raises(audit.AuditError):
        projection.load(workspace,root,digest)
    f.write_bytes(audit._canonical(make_source(1)))
    with pytest.raises(audit.AuditError):
        projection.load(workspace,root,digest)
    f.unlink()
    real=base/"private-real.json"
    io.write(real,p)
    f.symlink_to(real)
    with pytest.raises((OSError,audit.AuditError)):
        projection.load(workspace,root,digest)
    f.unlink()
    os.link(real,f)
    with pytest.raises(audit.AuditError):
        projection.load(workspace,root,digest)
    f.unlink()
    os.mkfifo(f,0o600)
    with pytest.raises(audit.AuditError):
        projection.load(workspace,root,digest)


def test_source_binding_requires_complete_verified_frame_before_creation(tmp_path):
    base=tmp_path.resolve()
    ws=make_workspace(base/"workspace")
    root,actors,_=ws
    custody=private_directory(base/"custody")
    inputs,bound,plan,roster,objects=fixture_inputs()
    stage_objects(root,custody,objects[:-1])
    with pytest.raises(OSError):
        native.create(root,actors["owner"],plan,plan["sha256"],roster["sha256"],
                      source_roster=roster,source_root=custody,confirmed=True)
    assert native.manager_index(root,actors["owner"])["payload"]["studies"]==[]
    stage_objects(root,custody,objects[-1:])
    for who in ("a","observer","unassigned"):
        with pytest.raises(access.AccessDenied):
            native.create(root,actors[who],plan,plan["sha256"],roster["sha256"],
                          source_roster=roster,source_root=custody,confirmed=True)
    created=native.create(root,actors["owner"],plan,plan["sha256"],roster["sha256"],
                          source_roster=roster,source_root=custody,confirmed=True)
    ident=study_id(created)
    p=native.manager_status(root,actors["owner"],ident)["payload"]
    assert p["binding"]["payload"]["source_delivery_mode"]==source.MODE
    assert p["binding"]["payload"]["source_delivery_basis_sha256"]==roster["sha256"]
    assert not p["binding"]["payload"]["external_case_delivery_blinding_verified"]
    assert source.reviewer_mode(root,actors["a"],ident)==source.MODE
    with pytest.raises(audit.AuditError):
        source.release(root,actors["a"],ident,d("unopened"),plan["payload"]["frame"][0]["unit_id"],custody)
    with pytest.raises(audit.AuditError):
        native.create(root,actors["owner"],plan,plan["sha256"],d("alternate"),
                      source_roster=roster,confirmed=True)
    # The source roster and mandatory mode cannot be silently removed.
    with access.db(root) as conn:
        conn.execute("DELETE FROM protected_native_source_rosters WHERE study=?",(ident,))
    with pytest.raises(audit.AuditError,match="roster missing"):
        native.manager_status(root,actors["owner"],ident)


def test_current_own_packet_release_and_verdict_gate(prepared):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,_=ws
    pa=packet(ws,ident,"a")
    pb=packet(ws,ident,"b")
    first=pa["payload"]["assignments"][0]["unit_id"]
    with pytest.raises(audit.AuditError,match="verified source delivery"):
        verdict(ws,ident,"a",pa,first)
    for who in ("owner","admin","observer","unassigned"):
        with pytest.raises(access.AccessDenied):
            source.release(root,actors[who],ident,pa["sha256"],first,custody)
    with pytest.raises(audit.AuditError):
        source.release(root,actors["b"],ident,pa["sha256"],first,custody)
    with pytest.raises(audit.AuditError):
        source.release(root,actors["c"],ident,packet(ws,ident,"c")["sha256"],first,custody)
    all_units={r["unit_id"] for r in plan["payload"]["frame"]}
    chosen={r["unit_id"] for r in pa["payload"]["assignments"]}
    unselected=next(iter(all_units-chosen))
    with pytest.raises(audit.AuditError):
        source.release(root,actors["a"],ident,pa["sha256"],unselected,custody)
    v=release(ws,custody,ident,"a",pa,first)
    assert set(v)=={"unit_id","source_sha256","case_as_shown","candidate_response"}
    assert "Synthetic fictional" in v["case_as_shown"]
    assert release(ws,custody,ident,"a",pa,first)==v
    with access.db(root) as conn:
        pinned=source.inspect_connection(conn)
    assert pinned["payload"]["first_delivery_count"]==1
    # Another reviewer needs their own release, even for the same unit.
    with pytest.raises(audit.AuditError,match="verified source delivery"):
        verdict(ws,ident,"b",pb,first)
    verdict(ws,ident,"a",pa,first)
    with pytest.raises(audit.AuditError):
        release(ws,custody,ident,"a",pa,first)
    with access.db(root) as conn:
        assert source.check_checkpoint(conn,pinned,pinned["sha256"])==pinned
        assert conn.execute("SELECT count(*) FROM audit WHERE action=?",(source.REOPEN_ACTION,)).fetchone()[0]==1
        assert b"Synthetic fictional" not in conn.execute(
            "SELECT payload FROM protected_native_source_deliveries").fetchone()[0]


def test_native_source_read_tamper_does_not_create_receipt(prepared):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,_=ws
    pa=packet(ws,ident,"a")
    first=pa["payload"]["assignments"][0]["unit_id"]
    indexed=projection.verify(plan,plan["sha256"],roster,roster["sha256"])
    f=custody/(indexed[first]["projection_sha256"]+".json")
    original=f.read_bytes()
    f.write_bytes(audit._canonical(make_source(99)))
    with pytest.raises(audit.AuditError):
        release(ws,custody,ident,"a",pa,first)
    with access.db(root) as conn:
        assert source.inspect_connection(conn)["payload"]["first_delivery_count"]==0
    f.write_bytes(original)
    release(ws,custody,ident,"a",pa,first)
    verdict(ws,ident,"a",pa,first)


def test_browser_source_release_and_single_verdict_are_authenticated_and_escaped(prepared):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,tokens=ws
    app=web.InstitutionApp(root,ORIGIN,protected_source_root=custody)
    p=packet(ws,ident,"a")
    first=p["payload"]["assignments"][0]["unit_id"]
    fields={"csrf":actors["a"]["csrf"],"study":ident,"packet_sha256":p["sha256"],"unit":first}
    path="/protected-audit-source"
    review="/protected-audit-review?study="+ident
    html=request(app,tokens["a"],review)["body"]
    assert b"Verified source delivery" in html
    assert b"Synthetic fictional" not in html
    assert request(app,tokens["a"],path)["status"]=="403 Forbidden"
    for extra in ({"csrf":"invalid"},{"unit":"unknown"},{"projection_sha256":d("private")},
                  {"path":"/etc/passwd"},{"reviewer_id":"b"}):
        assert request(app,tokens["a"],path,method="POST",form=dict(fields,**extra))["status"]=="403 Forbidden"
    assert request(app,tokens["a"],path,method="POST",form=fields,
                   origin="https://evil.example")["status"]=="403 Forbidden"
    assert request(app,tokens["b"],path,method="POST",
                   form=dict(fields,csrf=actors["b"]["csrf"]))["status"]=="403 Forbidden"
    no_root=web.InstitutionApp(root,ORIGIN)
    assert request(no_root,tokens["a"],path,method="POST",form=fields)["status"]=="403 Forbidden"
    result=request(app,tokens["a"],path,method="POST",form=fields)
    assert result["status"]=="200 OK"
    assert result["headers"]["Cache-Control"]=="no-store"
    assert b"Synthetic fictional" in result["body"]
    assert b"<script>" not in result["body"]
    assert b"&lt;script&gt;" in result["body"]
    for raw in (b"private-native-record",b"private-native-patient",b"projection_sha256",
                b"seed_reveal",b"stratum_id",b"screening_output"):
        assert raw not in result["body"]
    submitted=dict(fields,label="event",seconds="30",confirm="yes")
    vp="/protected-audit-source-verdict"
    assert request(app,tokens["a"],vp,method="POST",form=dict(submitted,confirm="no"))["status"]=="403 Forbidden"
    assert request(app,tokens["a"],vp,method="POST",form=dict(submitted,unit=p["payload"]["assignments"][1]["unit_id"]))["status"]=="403 Forbidden"
    response=request(app,tokens["a"],vp,method="POST",form=submitted)
    assert response["status"]=="303 See Other"
    assert response["headers"]["Location"]==review
    assert request(app,tokens["a"],vp,method="POST",form=submitted)["status"]=="403 Forbidden"


def test_full_reference_workflow_exact_dossier_and_source_history(prepared):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,_=ws
    for who,label in (("a","event"),("b","non_event"),("c","event")):
        p=packet(ws,ident,who)
        assignments=p["payload"]["assignments"]
        assert len(assignments)==4
        for item in assignments:
            release(ws,custody,ident,who,p,item["unit_id"])
        native.submit(root,actors[who],ident,p["sha256"],
            [{"unit_id":r["unit_id"],"label":label,"duration_seconds":30} for r in assignments],
            confirmed=True)
    final=finish(ws,ident)
    dossier=native.dossier(root,actors["owner"],ident,head(final))
    assert ledger.verify_dossier(dossier,dossier["sha256"],head(final))
    assert dossier["payload"]["audit_report"]["payload"]["audit"]["events"]==3
    with access.db(root) as conn:
        inventory=source.inspect_connection(conn)
    assert inventory["payload"]["first_delivery_count"]==12
    assert not inventory["payload"]["external_source_bytes_checked"]
    assert not inventory["payload"]["decision_grade"]


def test_native_receipt_reordered_after_reference_refused(prepared):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,_=ws
    p=packet(ws,ident,"a")
    first=p["payload"]["assignments"][0]["unit_id"]
    release(ws,custody,ident,"a",p,first)
    verdict(ws,ident,"a",p,first)
    with access.db(root) as conn:
        receipt=conn.execute("SELECT digest FROM protected_native_source_deliveries").fetchone()[0]
        conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(source.DELIVERY_ACTION,receipt))
        access._audit(conn,"a",source.DELIVERY_ACTION,receipt)
    with access.db(root) as conn:
        with pytest.raises(audit.AuditError,match="missing before historical reference"):
            source.inspect_connection(conn)


def test_retention_and_backup_preserve_metadata_not_source_bytes(prepared,tmp_path):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,_=ws
    p=packet(ws,ident,"a")
    first=p["payload"]["assignments"][0]["unit_id"]
    release(ws,custody,ident,"a",p,first)
    verdict(ws,ident,"a",p,first)
    with access.db(root) as conn:
        pinned=source.inspect_connection(conn)
    assert retention.view(root,actors["admin"])["protected_source_metadata"]["first_delivery_count"]==1
    retention.approve(root,actors["admin"],{"expired_session_grace_days":0,
        "failure_retention_days":1,"synthetic_fhir_retention_days":None,"hold_all":False,
        "synthetic_holds":[],"rationale":"Synthetic retention"},None,confirmed=True)
    preview=retention.preview(root,services_stopped=True)
    assert preview["protected_source_inventory_sha256"]==pinned["sha256"]
    retention.apply(root,preview["as_of"],preview["digest"],services_stopped=True,confirmed=True)
    target=tmp_path/"checkpoint"
    restored=tmp_path/"restored"
    backup.create(root,target,services_stopped=True)
    backup.restore(target,restored,services_stopped=True)
    assert not any((target/"workspace").rglob(projection.content_digest(objects[0])+".json"))
    with access.db(restored) as conn:
        assert source.check_checkpoint(conn,pinned,pinned["sha256"])==pinned
        conn.execute("DELETE FROM protected_native_source_deliveries")
    with access.db(restored) as conn:
        with pytest.raises(audit.AuditError):
            source.inspect_connection(conn)


def test_cli_custody_and_deployment_configuration(tmp_path,monkeypatch):
    base=tmp_path.resolve()
    ws=make_workspace(base/"workspace")
    root,actors,_=ws
    custody=private_directory(base/"custody")
    files=private_directory(base/"files")
    inputs,bound,plan,roster,objects=fixture_inputs("cli-source")
    for key,value in zip(("manifest","receipt","keys","unused","metadata","settings"),
                         (inputs[0],inputs[1],{"native_key_hex":KEY.hex(),"opaque_key_hex":OPAQUE.hex()},
                          None,inputs[4],inputs[5])):
        if value is not None:
            io.write(files/(key+".json"),value)
    io.write(files/"holdout-binding.json",bound)
    io.write(files/"plan.json",plan)
    for i,value in enumerate(objects):
        f=files/("case-"+str(i)+".json")
        io.write(f,value)
        assert source_cli.main(["--workspace",str(root),"stage","--source",str(f),
            "--source-root",str(custody),"--content-sha256",projection.content_digest(value),
            "--confirm"])==0
    args=["--workspace",str(root),"prepare","--source-root",str(custody),
          "--holdout-binding-sha256",bound["sha256"],"--governance-basis-sha256",d("governance"),
          "--output",str(files/"roster.json"),"--confirm"]
    for name in ("manifest","receipt","keys","metadata","settings","holdout-binding"):
        args.extend(("--"+name,str(files/(name+".json"))))
    assert source_cli.main(args)==0
    assert io.read(files/"roster.json")==roster
    assert source_cli.main(args)==2
    assert source_cli.main(["--workspace",str(root),"check","--source-root",str(custody),
        "--plan",str(files/"plan.json"),"--plan-sha256",plan["sha256"],
        "--roster",str(files/"roster.json"),"--roster-sha256",roster["sha256"]])==0
    monkeypatch.setattr(local,"_password",lambda:PASSWORD)
    result=native_cli.main(["--workspace",str(root),"--user","owner","create",
        "--plan",str(files/"plan.json"),"--plan-sha256",plan["sha256"],
        "--source-delivery-basis-sha256",roster["sha256"],"--source-roster",str(files/"roster.json"),
        "--source-root",str(custody),"--confirm","--output",str(files/"created.json")])
    assert result==0
    env={"CAEVAL_AUTH_MODE":"local","CAEVAL_WORKSPACE":str(root),
         "CAEVAL_HTTPS_ORIGIN":ORIGIN,"CAEVAL_PROTECTED_SOURCE_ROOT":str(custody)}
    root.chmod(0o700)
    app=deployment.create_app(env)
    assert app.protected_source_root==custody
    assert deployment.preflight(env)["protected_source_custody_configured"]
    assert not deployment.preflight(env)["protected_source_content_verified"]
    env["CAEVAL_PROTECTED_SOURCE_ROOT"]=str(root)
    with pytest.raises(audit.AuditError):
        deployment.create_app(env)
