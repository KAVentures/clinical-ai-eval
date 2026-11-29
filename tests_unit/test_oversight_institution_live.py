"""Native HTTP, scoped broker, retention and restore integration for replay.

Uses actual native accounts and actual protected audit/reference replay
fixtures. No external model, actual patient data or network credential.
"""
import copy
import io
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlencode, urlsplit

import pytest

from caeval import agent_grants as grants, agent_mcp as mcp, agent_snapshot
from caeval import buyer_agent as buyer, buyer_plan, institution_access as access
from caeval import institution_backup as backup, institution_retention as retention
from caeval import institution_web as native_web
from caeval import oversight_agent_metadata as metadata
from caeval import oversight_audit as audit
from caeval import oversight_institution_inventory as inventory
from caeval import oversight_institution_store as store
from caeval import oversight_institution_cli as cli
from caeval import oversight_replay_io as replay_io
from tests_unit.test_oversight_institution_handoff import (
    PASSWORD, d, workspace, native, bundle, attach, ack, view, create_native,
)

ORIGIN = "https://clinical.example"
TOOL = metadata.TOOL


def request(app, token, path, *, method="GET", form=None,
            origin=ORIGIN, host="clinical.example"):
    parts=urlsplit(path)
    body=urlencode(form or {}).encode("ascii")
    env={
        "REQUEST_METHOD":method, "PATH_INFO":parts.path, "QUERY_STRING":parts.query,
        "HTTP_HOST":host, "HTTP_ORIGIN":origin,
        "HTTP_COOKIE":native_web.COOKIE+"="+token if token else "",
        "CONTENT_TYPE":"application/x-www-form-urlencoded","CONTENT_LENGTH":str(len(body)),
        "wsgi.input":io.BytesIO(body),
    }
    out={}
    def start(status,headers):
        out.update(status=status,headers=dict(headers))
    out["body"]=b"".join(app(env,start))
    return out


def login(root,user):
    return access.login(root,user,PASSWORD)


def test_native_mounted_routes_and_scope_download(native):
    root,actors,plan=native
    app=native_web.InstitutionApp(root,ORIGIN)
    owner=login(root,"owner")
    reader=login(root,"reader")
    url="/protected-replay-coverage?"+urlencode({"plan_id":plan})
    assert request(app,"",url)["status"]=="303 See Other"
    assert request(app,reader,url)["status"]=="403 Forbidden"
    dash=request(app,owner,"/")
    assert b"/protected-replay" in dash["body"]
    landing=request(app,owner,"/protected-replay")
    assert landing["status"]=="200 OK"
    assert b"Saved buyer plan SHA-256" in landing["body"]
    coverage=request(app,owner,url)
    assert coverage["status"]=="200 OK"
    assert b"Prepare a research scope receipt" in coverage["body"]
    assert coverage["headers"]["Cache-Control"]=="no-store"
    assert request(app,owner,url,host="other.example")["status"]=="400 Bad Request"
    assert request(app,owner,url+"&plan_id="+plan)["status"]=="403 Forbidden"
    assert request(app,owner,url+"&actor=admin")["status"]=="403 Forbidden"
    assert request(app,owner,"/protected-replay-scope")["status"]=="403 Forbidden"
    actor=access.session(root,owner)
    fields={"csrf":actor["csrf"],"plan_id":plan,
            "target_identity_sha256":d("target:"+plan),"confirm":"yes"}
    assert request(app,owner,"/protected-replay-scope",method="POST",
                   form=fields,origin="https://evil.example")["status"]=="403 Forbidden"
    assert request(app,owner,"/protected-replay-scope",method="POST",
                   form=dict(fields,csrf="invalid"))["status"]=="403 Forbidden"
    assert request(app,owner,"/protected-replay-scope",method="POST",
                   form=dict(fields,actor="admin"))["status"]=="403 Forbidden"
    assert request(app,owner,"/protected-replay-scope",method="POST",
                   form=dict(fields,confirm="no"))["status"]=="403 Forbidden"
    response=request(app,owner,"/protected-replay-scope",method="POST",form=fields)
    assert response["status"]=="200 OK"
    assert response["headers"]["Content-Type"].startswith("application/json")
    assert "attachment" in response["headers"]["Content-Disposition"]
    scope=json.loads(response["body"])
    assert scope==store.scope(root,actor,plan,fields["target_identity_sha256"])
    assert not scope["payload"]["deployment_authorized"]
    assert request(app,owner,"/protected-replay-coverage",method="POST",
                   form=fields)["status"]=="403 Forbidden"


def test_browser_owner_visibility_and_withdrawal_exact_binding(native):
    root,actors,plan=native
    result,package,_,_=attach(native)
    ident=result["association_sha256"]
    acknowledged=ack(native,ident,package)
    app=native_web.InstitutionApp(root,ORIGIN)
    tokens={name:login(root,name) for name in ("owner","other","admin","observer")}
    url="/protected-replay-coverage?plan_id="+plan
    assert ident.encode() in request(app,tokens["owner"],url)["body"]
    assert ident.encode() not in request(app,tokens["other"],url)["body"]
    assert request(app,tokens["observer"],url)["status"]=="403 Forbidden"
    admin=access.session(root,tokens["admin"])
    fields={"csrf":admin["csrf"],"plan_id":plan,"association":ident,
            "expected_head":acknowledged["event_head_sha256"],
            "reason":"institutional_withdrawal","basis_sha256":d("withdrawal"),"confirm":"yes"}
    admin_view=request(app,tokens["admin"],url)
    assert b"Withdraw association" in admin_view["body"]
    assert b"Withdraw association" not in request(app,tokens["owner"],url)["body"]
    assert b"unit-00" not in admin_view["body"]
    assert b"duration_seconds" not in admin_view["body"]
    wrong_plan=create_native(root,"wrong-browser-withdrawal")["plan_id"]
    assert request(app,tokens["admin"],"/protected-replay-withdraw",method="POST",
                   form=dict(fields,plan_id=wrong_plan))["status"]=="403 Forbidden"
    assert request(app,tokens["admin"],"/protected-replay-withdraw",method="POST",
                   form=dict(fields,expected_head=store.ZERO))["status"]=="403 Forbidden"
    assert request(app,tokens["owner"],"/protected-replay-withdraw",method="POST",
                   form=dict(fields,csrf=access.session(root,tokens["owner"])["csrf"]))["status"]=="403 Forbidden"
    response=request(app,tokens["admin"],"/protected-replay-withdraw",method="POST",form=fields)
    assert response["status"]=="303 See Other"
    assert response["headers"]["Location"]==url
    assert b"Withdrawn association" in request(app,tokens["owner"],url)["body"]
    assert request(app,tokens["admin"],"/protected-replay-withdraw",method="POST",
                   form=fields)["status"]=="403 Forbidden"


def _grant(root,owner,*,calls=3,scopes=None):
    return grants.issue(root,owner,scopes or [TOOL],60,calls,"a"*64,confirmed=True)


def test_protected_live_grants_are_explicit_and_redacted(native):
    root,actors,plan=native
    # The fixture workspace is module-shared. Compare before/after rather
    # than assuming this test is the only association in the workspace.
    owner_before=metadata.aggregate(root,"owner")
    other_before=metadata.aggregate(root,"other")
    result,package,_,_=attach(native)
    ack(native,result["association_sha256"],package)
    owner=_grant(root,"owner",calls=2)
    other=_grant(root,"other")
    admin=_grant(root,"admin")
    assert grants.permitted(root,owner["token"],"a"*64)==[TOOL]
    for uid in ("reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            _grant(root,uid)
    with pytest.raises(access.AccessDenied):
        grants.query(root,owner["token"],"a"*64,"clinical_eval_procurement_inventory")
    own=grants.query(root,owner["token"],"a"*64,TOOL)
    theirs=grants.query(root,other["token"],"a"*64,TOOL)
    whole=grants.query(root,admin["token"],"a"*64,TOOL)
    assert own["data"]["visibility"]=="own_associations"
    assert whole["data"]["visibility"]=="workspace_associations"
    assert own["data"]["visible_associations"]==owner_before["visible_associations"]+1
    assert own["data"]["current_acknowledged_jobs"]==owner_before["current_acknowledged_jobs"]+4
    assert theirs["data"]==other_before
    assert whole["data"]["visible_associations"]>=own["data"]["visible_associations"]
    for raw in (own,theirs,whole):
        assert raw["decision_grade"] is False
        serialized=json.dumps(raw)
        for private in (plan,result["association_sha256"],package["sha256"],
                        "unit-00","duration_seconds","Synthetic candidate"):
            assert private not in serialized
    grants.revoke(root,owner["grant_id"])
    with pytest.raises(access.AccessDenied):
        grants.query(root,owner["token"],"a"*64,TOOL)


def test_live_only_scope_not_exposed_in_old_snapshot(native):
    root,actors,plan=native
    envelope=agent_snapshot.build(root)
    session=mcp.Session(envelope)
    session.handle({"jsonrpc":"2.0","id":1,"method":"initialize",
                    "params":{"protocolVersion":"2025-03-26"}})
    session.handle({"jsonrpc":"2.0","method":"notifications/initialized"})
    result=session.handle({"jsonrpc":"2.0","id":2,"method":"tools/list"})
    assert len(result["result"]["tools"])==4
    assert TOOL not in [r["name"] for r in result["result"]["tools"]]
    result=session.handle({"jsonrpc":"2.0","id":3,"method":"tools/call",
                           "params":{"name":TOOL,"arguments":{}}})
    assert "error" in result


def test_grant_role_change_and_revocation_during_aggregate(native,monkeypatch):
    root,actors,plan=native
    g=_grant(root,"admin")
    actual=metadata.aggregate
    def revoked(directory,owner):
        data=actual(directory,owner)
        grants.revoke(directory,g["grant_id"])
        return data
    monkeypatch.setattr(metadata,"aggregate",revoked)
    with pytest.raises(access.AccessDenied):
        grants.query(root,g["token"],"a"*64,TOOL)
    monkeypatch.setattr(metadata,"aggregate",actual)
    # Use separate dedicated account, preserving shared fixture roles.
    access.provision(root,"role-change-fixture","admin",PASSWORD)
    g=_grant(root,"role-change-fixture")
    def demoted(directory,owner):
        data=actual(directory,owner)
        with access.db(directory) as conn:
            conn.execute("UPDATE users SET role='operator' WHERE id=?",(owner,))
        return data
    monkeypatch.setattr(metadata,"aggregate",demoted)
    with pytest.raises(access.AccessDenied):
        grants.query(root,g["token"],"a"*64,TOOL)


@pytest.mark.parametrize("mutate",[
    lambda d:d.update(raw_text="private"),
    lambda d:d.update(deployment_authorized=True),
    lambda d:d.update(visible_associations=99),
    lambda d:d["association_counts"].update(unknown=0),
    lambda d:d["current_acknowledged_job_counts"].update(recomputed=True),
    lambda d:d.update(visibility="all"),
])
def test_aggregate_allowlist_rejects_bad_metadata(mutate):
    raw=metadata._empty("own_associations")
    mutate(raw)
    with pytest.raises(audit.AuditError):
        metadata.validate(raw)


def test_inventory_retention_and_backup_roundtrip(native,tmp_path):
    root,actors,plan=native
    # This test uses a separate fresh native workspace, because other
    # adversarial tests intentionally corrupt their own metadata.
    fresh=tmp_path/"workspace"
    buyer.init(fresh,"Synthetic inventory","Decision support","ED","SE")
    buyer.add_vendor(fresh,"fixture","Synthetic candidate")
    for user,role in (("owner","operator"),("admin","admin")):
        access.provision(fresh,user,role,PASSWORD)
    fresh_actors={u:access.session(fresh,access.login(fresh,u,PASSWORD)) for u in ("owner","admin")}
    plan=create_native(fresh,"backup-fixture")["plan_id"]
    item=(fresh,fresh_actors,plan)
    result,package,_,_=attach(item)
    ack(item,result["association_sha256"],package)
    with access.db(fresh) as conn:
        pinned=inventory.inspect_connection(conn)
    assert pinned["payload"]["association_count"]==1
    assert pinned["payload"]["event_count"]==1
    admin=fresh_actors["admin"]
    current=retention.view(fresh,admin)
    assert current["protected_replay_metadata"]["eligible_for_automated_deletion"]==0
    assert current["protected_replay_metadata"]["association_count"]==1
    retention.approve(fresh,admin,{"expired_session_grace_days":0,
        "failure_retention_days":1,"synthetic_fhir_retention_days":None,
        "hold_all":False,"synthetic_holds":[],"rationale":"Synthetic retention"},None,confirmed=True)
    preview=retention.preview(fresh,services_stopped=True)
    assert preview["protected_replay_inventory_sha256"]==pinned["sha256"]
    assert preview["protected_replay_associations_retained"]==1
    retention.apply(fresh,preview["as_of"],preview["digest"],services_stopped=True,confirmed=True)
    with access.db(fresh) as conn:
        assert inventory.check_checkpoint(conn,pinned,pinned["sha256"])==pinned
    checkpoint=tmp_path/"checkpoint"
    restored=tmp_path/"restored"
    out=backup.create(fresh,checkpoint,services_stopped=True)
    assert out==backup.check(checkpoint)
    backup.restore(checkpoint,restored,services_stopped=True)
    with access.db(restored) as conn:
        assert inventory.check_checkpoint(conn,pinned,pinned["sha256"])==pinned
    # Source package not present in the workspace backup.
    assert not any(p.name=="protected-package.json" for p in (checkpoint/"workspace").rglob("*"))
    with access.db(restored) as conn:
        conn.execute("DELETE FROM protected_replay_association_events")
    with pytest.raises(buyer.BuyerError,match="protected research metadata"):
        backup.create(restored,tmp_path/"bad-checkpoint",services_stopped=True)


def test_readonly_inventory_detects_missing_association_and_partial_schema(tmp_path):
    db=tmp_path/"test.sqlite3"
    conn=sqlite3.connect(db)
    try:
        conn.execute("CREATE TABLE audit(seq INTEGER,actor TEXT,action TEXT,object_id TEXT,outcome TEXT)")
        conn.execute("CREATE TABLE users(id TEXT PRIMARY KEY)")
        conn.commit()
        assert inventory.inspect_connection(conn)["payload"]["association_count"]==0
        store._schema(conn)
        conn.execute("INSERT INTO audit VALUES(1,'owner','protected-replay-associated',?,'ok')",(d("missing"),))
        conn.commit()
        with pytest.raises(audit.AuditError,match="inventory differs"):
            inventory.inspect_connection(conn)
        conn.execute("DELETE FROM audit")
        conn.execute("DROP TABLE protected_replay_association_events")
        conn.commit()
        with pytest.raises(audit.AuditError,match="partial"):
            inventory.inspect_connection(conn)
    finally:
        conn.close()
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as conn:
        with pytest.raises(audit.AuditError,match="partial"):
            inventory.inspect_connection(conn)


def private_directory(path):
    path.mkdir(mode=0o700)
    if os.name=="posix":
        path.chmod(0o700)
    return path


def test_local_cli_full_attach_ack_recovery_and_private_files(native,tmp_path,monkeypatch,capsys):
    root,actors,plan=native
    identity,package,mappings,scope=bundle(root,plan)
    custody=private_directory(tmp_path/"custody")
    p,m=custody/"protected-package.json",custody/"mappings.json"
    replay_io.write(p,package)
    replay_io.write(m,mappings)
    monkeypatch.setattr(cli,"_password",lambda:PASSWORD)
    def run(user,command,*args,output):
        return cli.main(["--workspace",str(root),"--user",user,command,
                         *map(str,args),"--output",str(output)])
    receipt=custody/"attached.json"
    assert run("owner","attach","--plan-id",plan,"--target-identity-sha256",identity,
               "--package",p,"--package-sha256",package["sha256"],"--mappings",m,
               "--custody-basis-sha256",d("custody"),"--confirm",output=receipt)==0
    attached=replay_io.read(receipt)["payload"]["native_result"]
    ident=attached["association_sha256"]
    assert run("owner","recover","--plan-id",plan,"--package-sha256",package["sha256"],
               output=custody/"recovered.json")==0
    recovered=replay_io.read(custody/"recovered.json")["payload"]
    assert recovered["association_sha256"]==ident
    assert run("other","recover","--plan-id",plan,"--package-sha256",package["sha256"],
               output=custody/"denied.json")==2
    assert not (custody/"denied.json").exists()
    assert run("admin","acknowledge","--association",ident,"--expected-head",store.ZERO,
               "--package",p,"--package-sha256",package["sha256"],"--basis-sha256",d("basis"),
               "--confirm",output=custody/"ack.json")==0
    acked=replay_io.read(custody/"ack.json")["payload"]["native_result"]
    assert run("owner","history","--association",ident,"--expected-head",acked["event_head_sha256"],
               output=custody/"history.json")==0
    assert run("owner","overview","--plan-id",plan,output=receipt)==2
    assert run("owner","overview","--plan-id",plan,output=root/"forbidden.json")==2
    captured=capsys.readouterr()
    assert PASSWORD not in captured.out+captured.err


def test_cli_receipt_write_failure_recovers_committed_mutation(native,tmp_path,monkeypatch,capsys):
    root,actors,plan=native
    identity,package,mappings,_=bundle(root,plan)
    custody=private_directory(tmp_path/"custody")
    p,m=custody/"package.json",custody/"mapping.json"
    replay_io.write(p,package)
    replay_io.write(m,mappings)
    monkeypatch.setattr(cli,"_password",lambda:PASSWORD)
    def fail(*args):
        raise OSError("synthetic output failure")
    monkeypatch.setattr(cli.io,"write",fail)
    code=cli.main(["--workspace",str(root),"--user","owner","attach",
                   "--plan-id",plan,"--target-identity-sha256",identity,
                   "--package",str(p),"--package-sha256",package["sha256"],
                   "--mappings",str(m),"--custody-basis-sha256",d("custody"),
                   "--confirm","--output",str(custody/"lost.json")])
    assert code==3
    assert "Use recover or history" in capsys.readouterr().err
    result=store.recover(root,actors["owner"],plan,package["sha256"])
    assert result["payload"]["recorded_association_status"]=="awaiting_independent_acknowledgement"
