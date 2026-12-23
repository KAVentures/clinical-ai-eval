"""Cross-branch native acceptance using actual services and synthetic inputs.

These tests deliberately combine the two issue-160 development lanes.
A source-tree reconciliation by itself cannot establish these properties.
"""
import io
import json
from urllib.parse import urlencode, urlsplit

import pytest

from caeval import institution_access as access
from caeval import institution_backup as backup
from caeval import institution_committee as committee
from caeval import institution_committee_web as committee_web
from caeval import institution_lifecycle_monitor as monitor
from caeval import institution_lifecycle_preflight as preflight
from caeval import institution_web as web
from caeval import monitor_ingestion as ingestion
from caeval import oversight_native_custody_holds as holds
from caeval import oversight_native_custody_registry as custody
from caeval import oversight_committee_release as release
from caeval import oversight_institution_store as store
from caeval import unified_assessment as unified
from tests_unit.test_oversight_federation_custody_review import (
    attach, completed, locked, native, workspace, signed_study, study, d,
)
from tests_unit.test_oversight_institution_handoff import PASSWORD
from tests_unit.test_lifecycle_monitor import spec, report


def _request(app, token, url, method="GET", fields=None, origin="https://clinical.example"):
    location=urlsplit(url)
    raw=urlencode(fields or {}).encode("ascii")
    env={"REQUEST_METHOD":method,"PATH_INFO":location.path,
         "QUERY_STRING":location.query,"HTTP_HOST":"clinical.example",
         "HTTP_ORIGIN":origin,"CONTENT_TYPE":"application/x-www-form-urlencoded",
         "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
    if token is not None:
        env["HTTP_COOKIE"]=web.COOKIE+"="+token
    out={}
    def start(status,headers):
        out.update(status=status,headers=dict(headers))
    out["body"]=b"".join(app(env,start))
    return out


def _snapshot_row(payload,release_id):
    return next(row for row in payload["lifecycle_inventory"]["protected_research_publications"]
                if row["release_sha256"]==release_id)


def _monitor_row(payload,ident):
    return next(row for row in payload["lifecycle_inventory"]["lifecycle_monitors"]
                if row["id"]==ident)


def _monitor_setup(root,actors,plan_id):
    raw={"programme_id":"combined-issue160-programme","plans":[plan_id],
         "requirements":[{"id":"fhir-fixture","kind":"fhir","plan_id":plan_id,"family":None}]}
    preview=unified.preview(root,actors["admin"],raw)
    programme=unified.freeze(root,actors["admin"],raw,preview["digest"],confirmed=True)
    monitor_spec=spec(programme)
    monitor_spec.update(monitor_id="combined-issue160-monitor",vendor_id="fixture")
    p=monitor.preview(root,actors["admin"],monitor_spec)
    ident=monitor.freeze(root,actors["admin"],monitor_spec,p["digest"],confirmed=True)
    grant=ingestion.issue(root,actors["admin"],{"monitor_id":ident,"owner":"owner",
        "scopes":["report","check"],"ttl_seconds":3600,"max_uses":5},confirmed=True)
    event={"schema":"lifecycle-ingestion/1","request_id":"combined-report",
           "events":[{"kind":"report","document":report(p,n=2)}],"confirmed":True}
    receipt=ingestion.submit(root,grant["bearer_token"],event)
    return ident,grant,event,receipt


def test_combined_native_committee_and_recovery(completed,tmp_path):
    root,actors,plan_id,package,association=attach(completed)
    lock=completed[4][1]
    result=store.acknowledge(root,actors["admin"],association,store.ZERO,
        package,package["sha256"],d("combined-replay"),confirmed=True)
    head=result["event_head_sha256"]
    release_id=release.publish(root,actors["admin"],plan_id,association,head,
        d("combined-publication"),confirmed=True)["release_sha256"]
    ident,grant,event,receipt=_monitor_setup(root,actors,plan_id)
    token=grant["bearer_token"]
    # Preserve the actual monitoring feed before adding an unrelated
    # administrative hold. A hold is not a clinical monitoring control.
    original_feed=ingestion.check(root,token)
    assert original_feed["attention_required"]
    original_monitor=monitor.detail(root,actors["admin"],ident)
    assert len(original_monitor["records"]["report"])==1
    assert ingestion.submit(root,token,event)==receipt

    before=committee.overview(root,actors["admin"])
    assert _snapshot_row(before,release_id)["state"]=="current"
    assert _monitor_row(before,ident)["attention_required"]
    old=committee.freeze(root,actors["admin"])["snapshot_id"]
    assert committee.snapshot(root,actors["admin"],old)["current"]
    assert not before["decision_grade"]

    # Exercise the actual combined router with separate authenticated
    # operator, observer, reviewer and administrator credentials.
    tokens={name:access.login(root,name,PASSWORD)
            for name in ("owner","other","observer","reader","admin")}
    app=web.InstitutionApp(root,"https://clinical.example")
    try:
        for route in ("/protected-replay","/lifecycle-monitor",
                      "/protected-replay-coverage?plan_id="+plan_id):
            denied=_request(app,None,route)
            assert denied["status"]=="303 See Other"
            assert denied["headers"]["Location"]=="/login"
        for route in ("/protected-replay","/lifecycle-monitor","/lifecycle-cockpit"):
            out=_request(app,tokens["owner"],route)
            assert out["status"]=="200 OK"
            assert out["headers"]["Cache-Control"]=="no-store"
        assert _request(app,tokens["observer"],"/protected-replay")["status"]=="403 Forbidden"
        assert _request(app,tokens["observer"],"/lifecycle-monitor")["status"]=="200 OK"
        assert _request(app,tokens["reader"],"/my-independent-reviews")["status"]=="200 OK"
        assert _request(app,tokens["reader"],"/protected-replay")["status"]=="403 Forbidden"
        assert _request(app,tokens["owner"],"/lifecycle-ingestion-grants")["status"]=="403 Forbidden"
        assert _request(app,tokens["admin"],"/lifecycle-ingestion-grants")["status"]=="200 OK"
        assert _request(app,tokens["admin"],"/protected-replay-withdraw","POST")["status"]=="403 Forbidden"
        assert _request(app,tokens["admin"],"/lifecycle-ingestion-revoke","POST")["status"]=="403 Forbidden"
        page=_request(app,tokens["observer"],"/committee")
        assert page["status"]=="200 OK"
        assert b"Explicitly released protected research metadata" in page["body"]
        assert b"Lifecycle monitor combined-issue160-monitor" in page["body"]
        assert token.encode("ascii") not in page["body"]
        assert association.encode("ascii") not in page["body"]

        raised=holds.raise_hold(root,actors["owner"],association,head,holds.ZERO,
            lock,"source_integrity_concern",d("combined-concern"),confirmed=True)
        hold=raised["payload"]["hold_head_sha256"]
        after=committee.overview(root,actors["admin"])
        assert _snapshot_row(after,release_id)=={"release_sha256":release_id,
            "state":"unavailable","projection":None}
        assert _monitor_row(after,ident)==_monitor_row(before,ident)
        assert ingestion.check(root,token)==original_feed
        assert monitor.detail(root,actors["admin"],ident)==original_monitor
        previous=committee.snapshot(root,actors["admin"],old)
        assert not previous["current"]
        assert _snapshot_row(previous["payload"],release_id)["state"]=="current"
        new=committee.freeze(root,actors["admin"])["snapshot_id"]
        assert new!=old
        held=committee.snapshot(root,actors["admin"],new)
        assert _snapshot_row(held["payload"],release_id)["projection"] is None
        assert _monitor_row(held["payload"],ident)["attention_required"]

        with access.db(root) as conn:
            checkpoint=custody.inspect_connection(conn)
        initial=preflight.check(root,services_stopped=True)
        assert initial["ok"]
        assert initial["authorization_counts"]["unrevoked_monitor_ingestion_grants"]==1
        assert not initial["deployment_authorized"]
        backup_path=tmp_path/"combined-backup"
        backup.create(root,backup_path,services_stopped=True)
        restored=tmp_path/"combined-restored"
        result=backup.restore(backup_path,restored,services_stopped=True)
        assert result["monitoring_ingestion_grants_revoked"]
        assert result["sessions_revoked"]
        assert not result["decision_grade"]
        recovered=preflight.check(restored,services_stopped=True,expect_restored=True)
        assert recovered["ok"] and recovered["restored_authorization_cleared"]
        assert recovered["protected_metadata_checkpoint"]==initial["protected_metadata_checkpoint"]
        with pytest.raises(access.AccessDenied):
            ingestion.check(restored,token)
        with pytest.raises(access.AccessDenied):
            ingestion.submit(restored,token,event)
        with pytest.raises(access.AccessDenied):
            access.session(restored,tokens["owner"])
        with access.db(restored) as conn:
            assert custody.check_checkpoint(conn,checkpoint,checkpoint["sha256"])==checkpoint
            row=conn.execute("SELECT payload FROM lifecycle_ingestion_requests WHERE grant_id=?",
                             (grant["grant_id"],)).fetchone()
            assert json.loads(row["payload"])==receipt
        recovered_session=access.login(restored,"admin",PASSWORD)
        try:
            admin=access.session(restored,recovered_session)
            assert holds.history(restored,admin,association,head,hold)==raised
            restored_payload=committee.overview(restored,admin)
            assert _snapshot_row(restored_payload,release_id)==_snapshot_row(after,release_id)
            assert _monitor_row(restored_payload,ident)==_monitor_row(after,ident)
            historic=committee.snapshot(restored,admin,old)
            assert _snapshot_row(historic["payload"],release_id)["state"]=="current"
            assert _snapshot_row(committee.snapshot(restored,admin,new)["payload"],release_id)["projection"] is None
        finally:
            access.logout(restored,recovered_session)
        # A stopped-workspace copy never revokes the original grant or
        # original native session; the restored copy cannot use them.
        assert ingestion.check(root,token)==original_feed
        assert ingestion.submit(root,token,event)==receipt
        assert access.session(root,tokens["owner"])["user_id"]=="owner"
    finally:
        for credential in tokens.values():
            access.logout(root,credential)


def _empty_inventory():
    return {"interpretation":"Synthetic administrative evidence only",
            "assessments":[],"reviews":[],"pilots":[],"schedules":[]}


@pytest.mark.parametrize("kind",["empty","monitor","handoff","protected","combined"])
def test_committee_empty_state_with_both_lanes(kind):
    data=_empty_inventory()
    if kind in ("monitor","combined"):
        data["lifecycle_monitors"]=[{"id":"fixture-monitor","vendor_id":"fixture",
            "target":{"version":"v1"},"as_of":"2026-01-03","n_missing_windows":1,
            "n_alerts":1,"attention_required":True,"version_reassessment_required":False}]
    if kind in ("handoff","combined"):
        data["monitor_version_handoffs"]=[{"monitor_id":"fixture-monitor",
            "n_reported_changes":1,"n_linked":0,"n_current_successors":0}]
    if kind in ("protected","combined"):
        data["protected_research_publications"]=[{"release_sha256":d("release"),
            "state":"unavailable","projection":None}]
    html=committee_web._inventory(data)
    assert ("No lifecycle evidence recorded." in html)==(kind=="empty")
    assert ("Lifecycle monitor fixture-monitor" in html)==(kind in ("monitor","combined"))
    assert ("Operational version handoffs fixture-monitor" in html)==(kind in ("handoff","combined"))
    assert ("Explicitly released protected research metadata" in html)==(kind in ("protected","combined"))
