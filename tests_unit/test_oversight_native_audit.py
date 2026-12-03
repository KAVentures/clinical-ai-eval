"""Native account and browser integration using the original scientific ledger."""
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from caeval import buyer_agent as buyer, institution_access as access
from caeval import institution_backup as backup, institution_retention as retention
from caeval import institution_web as web
from caeval import oversight_audit as audit
from caeval import oversight_study_ledger as ledger
from caeval import oversight_native_audit as native
from caeval import oversight_native_audit_inventory as inventory
from caeval import oversight_native_audit_cli as cli
from caeval import oversight_institution_cli as local
from caeval import oversight_replay_io as io
from tests_unit.test_oversight_institution_live import request, ORIGIN, private_directory

PASSWORD="Synthetic native audit fixture password!"
SEED="24"*32


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def make_workspace(root):
    buyer.init(root,"Synthetic native audit","Decision support","ED","SE")
    for user,role in (("owner","operator"),("other","operator"),("admin","admin"),
                      ("a","reviewer"),("b","reviewer"),("c","reviewer"),
                      ("unassigned","reviewer"),("observer","observer")):
        access.provision(root,user,role,PASSWORD)
    tokens={name:access.login(root,name,PASSWORD)
            for name in ("owner","other","admin","a","b","c","unassigned","observer")}
    actors={name:access.session(root,token) for name,token in tokens.items()}
    return root,actors,tokens


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    return make_workspace(tmp_path_factory.mktemp("native-protected-audit")/"workspace")


def make_plan(prefix,*,sample=3,discovery=1,primaries=("a","b"),third="c",n=6):
    return audit.freeze({
        "study_id":prefix,"scope_sha256":d(prefix+":scope"),"endpoint_id":"synthetic-event",
        "frame":[{"unit_id":"u%03d"%i,"source_sha256":d(prefix+":source:"+str(i)),
                  "stratum_id":"all","priority":i,"estimated_review_seconds":30}
                 for i in range(n)],
        "strata":[{"stratum_id":"all","sample_size":sample}],
        "discovery_budget":discovery,"seed_commitment":audit.seed_commitment(SEED),
        "alpha_basis_points":500,"ceiling_basis_points":1000,
        "primary_reviewers":list(primaries),"adjudicator":third,
    })


def study_id(receipt):
    return receipt["payload"]["native_study_id"]


def head(receipt):
    return receipt["payload"]["canonical_ledger_checkpoint"]["payload"]["head_sha256"]


def create(workspace,prefix,**kwargs):
    root,actors,_=workspace
    plan=make_plan(prefix,**kwargs)
    created=native.create(root,actors["owner"],plan,plan["sha256"],
                          d("delivery:"+prefix),confirmed=True)
    return plan,created


def open_study(workspace,prefix,**kwargs):
    root,actors,_=workspace
    plan,created=create(workspace,prefix,**kwargs)
    draw=native.draw(root,actors["owner"],study_id(created),head(created),SEED,confirmed=True)
    return plan,draw


def rows(packet,label="non_event"):
    return [{"unit_id":row["unit_id"],"label":label,"duration_seconds":30}
            for row in packet["payload"]["assignments"]]


def send(workspace,ident,who,label="non_event",packet=None,subset=None):
    root,actors,_=workspace
    packet=packet or native.reviewer_packet(root,actors[who],ident)
    data=rows(packet,label)
    if subset is not None:
        data=data[:subset]
    return native.submit(root,actors[who],ident,packet["sha256"],data,confirmed=True)


def status(workspace,ident):
    root,actors,_=workspace
    return native.manager_status(root,actors["owner"],ident)["payload"]


def finish(workspace,ident):
    root,actors,_=workspace
    p=status(workspace,ident)
    return native.finalize(root,actors["owner"],ident,head(p["native_checkpoint"]),
                           p["status"]["review_progress"]["review_records_sha256"],confirmed=True)


def test_native_original_ledger_end_to_end_and_offline_dossier(workspace):
    root,actors,_=workspace
    plan,created=create(workspace,"full-native")
    ident=study_id(created)
    screening=[{"unit_id":r["unit_id"],"source_sha256":r["source_sha256"],
                "screening_output":"non_event"} for r in plan["payload"]["frame"]]
    screened=native.freeze_screening(root,actors["owner"],ident,head(created),
                                     d("evaluator"),screening,confirmed=True)
    drawn=native.draw(root,actors["owner"],ident,head(screened),SEED,confirmed=True)
    # Adjudication is unavailable before both primary reviews exist.
    assert native.reviewer_packet(root,actors["c"],ident)["payload"]["assignments"]==[]
    first=native.reviewer_packet(root,actors["a"],ident)
    second=native.reviewer_packet(root,actors["b"],ident)
    receipt=send(workspace,ident,"a","event",first)
    assert receipt["payload"]["submitted_count"]==4
    assert "head_sha256" not in json.dumps(receipt)
    assert native.reviewer_packet(root,actors["c"],ident)["payload"]["assignments"]==[]
    # A primary packet remains valid after another primary submits.
    assert native.reviewer_packet(root,actors["b"],ident)==second
    send(workspace,ident,"b","non_event",second)
    third=native.reviewer_packet(root,actors["c"],ident)
    assert len(third["payload"]["assignments"])==4
    for private in ("priority","stratum_id","seed_reveal","discovery_unit_ids",
                    "screening_output","primary_reviewers","label"):
        assert private not in json.dumps(third)
    send(workspace,ident,"c","event",third)
    final=finish(workspace,ident)
    assert status(workspace,ident)["status"]["phase"]=="finalized"
    dossier=native.dossier(root,actors["owner"],ident,head(final))
    assert ledger.verify_dossier(dossier,dossier["sha256"],head(final))
    p=dossier["payload"]
    assert len(p["events"])==7
    assert p["audit_report"]["payload"]["audit"]["events"]==3
    assert p["audit_report"]["payload"]["discovery"]["events"]==1
    assert len(p["evaluator_reports"])==1
    assert not p["deployment_authorized"]
    with pytest.raises(audit.AuditError):
        native.reviewer_packet(root,actors["a"],ident)


def test_native_frozen_roster_role_and_owner_boundaries(workspace):
    root,actors,_=workspace
    plan,created=create(workspace,"role-boundaries")
    ident=study_id(created)
    for who in ("a","observer","unassigned"):
        with pytest.raises(access.AccessDenied):
            native.manager_status(root,actors[who],ident)
    with pytest.raises(access.AccessDenied):
        native.manager_status(root,actors["other"],ident)
    assert native.manager_status(root,actors["admin"],ident)["payload"]["native_study_id"]==ident
    for who in ("admin","other","a"):
        with pytest.raises(access.AccessDenied):
            native.draw(root,actors[who],ident,head(created),SEED,confirmed=True)
    with pytest.raises(audit.AuditError):
        native.draw(root,actors["owner"],ident,"0"*64,SEED,confirmed=True)
    with pytest.raises(access.AccessDenied):
        native.draw(root,actors["owner"],ident,head(created),SEED)
    native.draw(root,actors["owner"],ident,head(created),SEED,confirmed=True)
    for who in ("owner","admin","observer","unassigned"):
        with pytest.raises(access.AccessDenied):
            native.reviewer_packet(root,actors[who],ident)
    own=native.reviewer_index(root,actors["a"])["payload"]
    assert any(r["native_study_id"]==ident for r in own["own_assignments"])
    assert "head_sha256" not in json.dumps(own)
    assert "review_progress" not in json.dumps(own)
    assert not any(r["native_study_id"]==ident for r in
                   native.reviewer_index(root,actors["unassigned"])["payload"]["own_assignments"])


def test_native_creation_rejects_nonreviewer_and_reused_plan(workspace):
    root,actors,_=workspace
    plan=make_plan("invalid-native-roster",primaries=("a","observer"))
    with pytest.raises(audit.AuditError,match="active native reviewer"):
        native.create(root,actors["owner"],plan,plan["sha256"],d("basis"),confirmed=True)
    plan,created=create(workspace,"duplicate-native")
    with pytest.raises(audit.AuditError,match="already registered"):
        native.create(root,actors["owner"],plan,plan["sha256"],d("new-basis"),confirmed=True)
    oversized=make_plan("native-over-limit",sample=1001,discovery=0,n=1001)
    with pytest.raises(audit.AuditError,match="native browser review limits"):
        native.create(root,actors["owner"],oversized,oversized["sha256"],d("basis"),confirmed=True)


def test_partial_review_stale_packet_and_crafted_verdict_rejected(workspace):
    root,actors,_=workspace
    _,opened=open_study(workspace,"partial")
    ident=study_id(opened)
    packet=native.reviewer_packet(root,actors["a"],ident)
    data=rows(packet)
    for mutation in (dict(data[0],reviewer_id="b"),dict(data[0],unit_id="not-assigned"),
                     dict(data[0],source_sha256=d("different")),dict(data[0],label="safe"),
                     dict(data[0],duration_seconds=True)):
        with pytest.raises(audit.AuditError):
            native.submit(root,actors["a"],ident,packet["sha256"],[mutation],confirmed=True)
    with pytest.raises(audit.AuditError):
        native.submit(root,actors["a"],ident,packet["sha256"],[data[0],data[0]],confirmed=True)
    send(workspace,ident,"a",packet=packet,subset=1)
    with pytest.raises(audit.AuditError,match="stale"):
        native.submit(root,actors["a"],ident,packet["sha256"],data[1:],confirmed=True)
    fresh=native.reviewer_packet(root,actors["a"],ident)
    assert len(fresh["payload"]["assignments"])==3
    send(workspace,ident,"a",packet=fresh)
    assert native.reviewer_packet(root,actors["a"],ident)["payload"]["assignments"]==[]


def test_independent_concurrent_primaries_and_duplicate_same_packet(workspace):
    root,actors,_=workspace
    _,opened=open_study(workspace,"concurrent")
    ident=study_id(opened)
    pa=native.reviewer_packet(root,actors["a"],ident)
    pb=native.reviewer_packet(root,actors["b"],ident)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda p:send(workspace,ident,p["payload"]["reviewer_id"],packet=p),(pa,pb)))
    assert all(r["payload"]["submitted_count"]==4 for r in results)
    assert status(workspace,ident)["status"]["review_progress"]["primary_submissions_received"]==8
    _,opened=open_study(workspace,"same-packet")
    ident=study_id(opened)
    p=native.reviewer_packet(root,actors["a"],ident)
    def attempt(_):
        try:
            send(workspace,ident,"a",packet=p)
            return True
        except audit.AuditError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(attempt,range(2)))==1
    assert status(workspace,ident)["status"]["review_progress"]["primary_submissions_received"]==4


def test_fixed_end_preserves_missing_refs_and_stale_review_pin(workspace):
    root,actors,_=workspace
    _,opened=open_study(workspace,"missing")
    ident=study_id(opened)
    send(workspace,ident,"a")
    p=status(workspace,ident)
    with pytest.raises(audit.AuditError,match="stale"):
        native.finalize(root,actors["owner"],ident,head(p["native_checkpoint"]),"0"*64,confirmed=True)
    final=finish(workspace,ident)
    result=native.dossier(root,actors["owner"],ident,head(final))["payload"]["audit_report"]["payload"]
    assert result["audit"]["unknown"]==3
    assert result["finite_frame_inference"]["conservative_upper_rate"]=={"numerator":1,"denominator":1}


def test_mounted_reviewer_browser_own_packet_and_csrf(workspace):
    root,actors,tokens=workspace
    _,opened=open_study(workspace,"native-http",sample=22,discovery=0,n=24)
    ident=study_id(opened)
    app=web.InstitutionApp(root,ORIGIN)
    path="/protected-audit-review?study="+ident
    packet_path="/protected-audit-packet?study="+ident
    assert request(app,"",path)["status"]=="303 See Other"
    assert request(app,tokens["owner"],path)["status"]=="403 Forbidden"
    assert request(app,tokens["unassigned"],path)["status"]=="403 Forbidden"
    assert request(app,tokens["observer"],"/protected-audit")["status"]=="403 Forbidden"
    assert request(app,tokens["a"],"/protected-audit")["status"]=="200 OK"
    assert request(app,tokens["a"],path+"&actor=b")["status"]=="403 Forbidden"
    res=request(app,tokens["a"],packet_path)
    assert res["status"]=="200 OK"
    assert "attachment" in res["headers"]["Content-Disposition"]
    packet=json.loads(res["body"])
    assert packet==native.reviewer_packet(root,actors["a"],ident)
    html=request(app,tokens["a"],path)["body"]
    assert b"Own protected reference assignment" in html
    assert b"screening_output" not in html and b"seed_reveal" not in html
    assert html.count(b"name='label_")==20
    fields={"csrf":actors["a"]["csrf"],"study":ident,"packet_sha256":packet["sha256"],
            "displayed_count":"20","confirm":"yes"}
    for i,item in enumerate(packet["payload"]["assignments"][:20]):
        fields.update({"unit_"+str(i):item["unit_id"],"label_"+str(i):"event" if i==0 else "",
                       "seconds_"+str(i):"30" if i==0 else ""})
    assert request(app,tokens["a"],"/protected-audit-submit",method="POST",
                   form=fields,origin="https://evil.example")["status"]=="403 Forbidden"
    assert request(app,tokens["a"],"/protected-audit-submit",method="POST",
                   form=dict(fields,csrf="invalid"))["status"]=="403 Forbidden"
    assert request(app,tokens["a"],"/protected-audit-submit",method="POST",
                   form=dict(fields,unit_0=packet["payload"]["assignments"][20]["unit_id"]))["status"]=="403 Forbidden"
    assert request(app,tokens["a"],"/protected-audit-submit",method="POST",
                   form=dict(fields,reviewer_id="b"))["status"]=="403 Forbidden"
    result=request(app,tokens["a"],"/protected-audit-submit",method="POST",form=fields)
    assert result["status"]=="303 See Other"
    assert result["headers"]["Location"]==path
    assert request(app,tokens["a"],"/protected-audit-submit",method="POST",form=fields)["status"]=="403 Forbidden"
    assert len(native.reviewer_packet(root,actors["a"],ident)["payload"]["assignments"])==21


def test_local_native_cli_create_draw_status_and_dossier(workspace,tmp_path,monkeypatch):
    root,actors,_=workspace
    plan=make_plan("cli-native")
    custody=private_directory(tmp_path/"custody")
    p=custody/"plan.json"
    seed=custody/"seed.json"
    io.write(p,plan);io.write(seed,{"seed_hex":SEED})
    monkeypatch.setattr(local,"_password",lambda:PASSWORD)
    def run(user,command,*args,output):
        return cli.main(["--workspace",str(root),"--user",user,command,
                         *map(str,args),"--output",str(output)])
    assert run("owner","create","--plan",p,"--plan-sha256",plan["sha256"],
               "--source-delivery-basis-sha256",d("delivery"),"--confirm",
               output=custody/"created.json")==0
    created=io.read(custody/"created.json");ident=study_id(created)
    assert run("other","draw","--study",ident,"--head",head(created),"--seed",seed,
               "--confirm",output=custody/"denied.json")==2
    assert run("owner","draw","--study",ident,"--head",head(created),"--seed",seed,
               "--confirm",output=custody/"draw.json")==0
    send(workspace,ident,"a")
    assert run("owner","status","--study",ident,output=custody/"status.json")==0
    s=io.read(custody/"status.json")["payload"]
    assert run("owner","finalize","--study",ident,"--head",head(s["native_checkpoint"]),
               "--review-records-sha256",s["status"]["review_progress"]["review_records_sha256"],
               "--confirm",output=custody/"final.json")==0
    final=io.read(custody/"final.json")
    assert run("owner","dossier","--study",ident,"--head",head(final),
               output=custody/"dossier.json")==0
    dossier=io.read(custody/"dossier.json")
    assert ledger.verify_dossier(dossier,dossier["sha256"],head(final))


def test_native_backup_retention_restore_and_tamper(tmp_path):
    root,actors,tokens=make_workspace(tmp_path/"workspace")
    ws=(root,actors,tokens)
    _,opened=open_study(ws,"native-backup")
    ident=study_id(opened)
    send(ws,ident,"a");final=finish(ws,ident)
    with access.db(root) as conn:
        pinned=inventory.inspect_connection(conn)
    assert pinned["payload"]["study_count"]==1
    assert pinned["payload"]["event_count"]==4
    assert retention.view(root,actors["admin"])["protected_audit_metadata"]["study_count"]==1
    retention.approve(root,actors["admin"],{"expired_session_grace_days":0,
        "failure_retention_days":1,"synthetic_fhir_retention_days":None,"hold_all":False,
        "synthetic_holds":[],"rationale":"Synthetic retention"},None,confirmed=True)
    preview=retention.preview(root,services_stopped=True)
    assert preview["protected_audit_inventory_sha256"]==pinned["sha256"]
    retention.apply(root,preview["as_of"],preview["digest"],services_stopped=True,confirmed=True)
    checkpoint=tmp_path/"checkpoint"; restored=tmp_path/"restored"
    backup.create(root,checkpoint,services_stopped=True)
    backup.restore(checkpoint,restored,services_stopped=True)
    with access.db(restored) as conn:
        assert inventory.inspect_connection(conn)==pinned
    token=access.login(restored,"owner",PASSWORD)
    actor=access.session(restored,token)
    dossier=native.dossier(restored,actor,ident,head(final))
    assert ledger.verify_dossier(dossier,dossier["sha256"],head(final))
    with access.db(restored) as conn:
        conn.execute("DELETE FROM protected_native_audit_reviewers WHERE study=? AND reviewer='a'",(ident,))
    with access.db(restored) as conn:
        with pytest.raises(audit.AuditError):
            inventory.inspect_connection(conn)
    with pytest.raises(buyer.BuyerError):
        backup.create(restored,tmp_path/"bad",services_stopped=True)
