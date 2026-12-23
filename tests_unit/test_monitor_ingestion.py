"""Synthetic scoped ingestion, transactional replay and minimal alert feed tests."""
import copy
import io
import json
import unittest
from unittest.mock import patch
from caeval import monitor_ingestion as api, institution_lifecycle_monitor as monitor
from caeval import institution_access as access
from tests_unit.test_lifecycle_monitor import spec, report, incident
from tests_unit.test_unified_assessment import UnifiedAssessmentTests


class IngestionTests(unittest.TestCase):
    setUp=UnifiedAssessmentTests.setUp
    request=UnifiedAssessmentTests.request
    post=UnifiedAssessmentTests.post
    plan=UnifiedAssessmentTests.plan
    freeze=UnifiedAssessmentTests.freeze

    def prepare(self,scopes=("report","incident","check"),max_uses=3):
        pid=self.plan()
        programme=self.freeze({"programme_id":"programme","plans":[pid],"requirements":[
            {"id":"fhir-a","kind":"fhir","plan_id":pid,"family":None}]})
        self.admin=self.actors["admin"]
        self.operator=self.actors["operator"]
        s=spec(programme)
        self.p=monitor.preview(self.root,self.admin,s)
        self.ident=monitor.freeze(self.root,self.admin,s,self.p["digest"],confirmed=True)
        self.grant=api.issue(self.root,self.admin,{"monitor_id":self.ident,
            "owner":self.operator["user_id"],"scopes":list(scopes),"ttl_seconds":600,
            "max_uses":max_uses},confirmed=True)
        self.token=self.grant["bearer_token"]

    def batch(self,*events,request_id="request-one"):
        return {"schema":"lifecycle-ingestion/1","request_id":request_id,"events":[
            {"kind":kind,"document":doc} for kind,doc in events],"confirmed":True}

    def call(self,method,path,doc=None,**changes):
        raw=json.dumps(doc).encode() if doc is not None else b""
        env={"HTTP_HOST":"127.0.0.1:8772","HTTP_AUTHORIZATION":"Bearer "+self.token,
             "PATH_INFO":path,"REQUEST_METHOD":method,"CONTENT_TYPE":"application/json",
             "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw),**changes}
        result={}
        def start(status,headers):
            result["status"]=status
            result["headers"]=dict(headers)
        result["body"]=json.loads(b"".join(api.App(self.root,8772)(env,start)))
        return result

    def test_atomic_batch_and_idempotency(self):
        self.prepare()
        r=report(self.p)
        bad=report(self.p,1)
        bad["metrics"][0]["numerator"]=100
        with self.assertRaises(ValueError):
            api.submit(self.root,self.token,self.batch(("report",r),("report",bad)))
        self.assertEqual(len(monitor.detail(self.root,self.admin,self.ident)["records"]["report"]),0)
        self.assertEqual(api.grants(self.root,self.admin)[0]["used"],0)
        doc=self.batch(("report",r),("incident",incident(self.p)))
        receipt=api.submit(self.root,self.token,doc)
        self.assertEqual(receipt,api.submit(self.root,self.token,doc))
        self.assertEqual(len(receipt["event_digests"]),2)
        self.assertEqual(api.grants(self.root,self.admin)[0]["used"],1)
        changed=self.batch(("report",report(self.p,1)))
        with self.assertRaises(access.AccessDenied):
            api.submit(self.root,self.token,changed)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_monitor_events").fetchone()[0],2)

    def test_suppressed_receipt_or_event_rolls_back_whole_batch(self):
        self.prepare()
        doc=self.batch(("report",report(self.p)),("incident",incident(self.p)))
        cases=(
            ("BEFORE INSERT ON lifecycle_ingestion_requests","monitoring ingestion receipt"),
            ("BEFORE INSERT ON lifecycle_monitor_events WHEN NEW.kind='incident'","lifecycle monitor event"),
            ("BEFORE INSERT ON audit WHEN NEW.action='"+api.USE+"'","audit append differs"),
        )
        for trigger,message in cases:
            with self.subTest(trigger=trigger):
                with access.db(self.root) as conn:
                    conn.execute("CREATE TRIGGER fixture_fault "+trigger+" BEGIN SELECT RAISE(IGNORE); END")
                    before=conn.execute("SELECT count(*) FROM audit").fetchone()[0]
                with self.assertRaisesRegex(access.AccessDenied,message):
                    api.submit(self.root,self.token,doc)
                with access.db(self.root) as conn:
                    self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_monitor_events").fetchone()[0],0)
                    self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_ingestion_requests").fetchone()[0],0)
                    self.assertEqual(conn.execute("SELECT count(*) FROM audit").fetchone()[0],before)
                    conn.execute("DROP TRIGGER fixture_fault")
        receipt=api.submit(self.root,self.token,doc)
        self.assertEqual(receipt,api.submit(self.root,self.token,doc))
        self.assertEqual(len(receipt["event_digests"]),2)

    def test_grant_issue_requires_persisted_authority_before_returning_secret(self):
        self.prepare()
        spec={"monitor_id":self.ident,"owner":self.operator["user_id"],"scopes":["check"],
              "ttl_seconds":600,"max_uses":1}
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_ignore_grant BEFORE INSERT ON lifecycle_ingestion_grants
              BEGIN SELECT RAISE(IGNORE); END""")
            before=conn.execute("SELECT count(*) FROM audit").fetchone()[0]
        with self.assertRaisesRegex(access.AccessDenied,"grant issuance"):
            api.issue(self.root,self.admin,spec,confirmed=True)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_ingestion_grants").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit").fetchone()[0],before)
            conn.execute("DROP TRIGGER fixture_ignore_grant")
        replacement=api.issue(self.root,self.admin,spec,confirmed=True)
        self.assertEqual(api.check(self.root,replacement["bearer_token"])["monitor_id"],self.ident)

    def test_revocation_is_not_acknowledged_if_state_update_is_suppressed(self):
        self.prepare()
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_ignore_revoke
              BEFORE UPDATE OF revoked_seq ON lifecycle_ingestion_grants
              BEGIN SELECT RAISE(IGNORE); END""")
            before=conn.execute("SELECT count(*) FROM audit").fetchone()[0]
        with self.assertRaisesRegex(access.AccessDenied,"grant revocation"):
            api.revoke(self.root,self.admin,self.grant["grant_id"])
        self.assertEqual(api.check(self.root,self.token)["monitor_id"],self.ident)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit").fetchone()[0],before)
            conn.execute("DROP TRIGGER fixture_ignore_revoke")
        api.revoke(self.root,self.admin,self.grant["grant_id"])
        with self.assertRaises(access.AccessDenied):
            api.check(self.root,self.token)

    def test_scope_usage_and_revocation(self):
        self.prepare(scopes=("report",),max_uses=1)
        with self.assertRaises(ValueError):
            api.submit(self.root,self.token,self.batch(("incident",incident(self.p))))
        with self.assertRaises(access.AccessDenied):
            api.check(self.root,self.token)
        doc=self.batch(("report",report(self.p)))
        receipt=api.submit(self.root,self.token,doc)
        self.assertEqual(receipt,api.submit(self.root,self.token,doc))
        with self.assertRaises(access.AccessDenied):
            api.submit(self.root,self.token,self.batch(("report",report(self.p,1)),request_id="two"))
        api.revoke(self.root,self.admin,self.grant["grant_id"])
        with self.assertRaises(access.AccessDenied):
            api.submit(self.root,self.token,doc)

    def test_restore_revokes_ingestion_grants_without_discarding_receipts(self):
        from caeval import institution_backup as backup
        self.prepare(scopes=("report","check"))
        original_receipt=api.submit(self.root,self.token,self.batch(("report",report(self.p))))
        original_grants=api.grants(self.root,self.admin)
        self.assertEqual(original_grants[0]["used"],1)
        self.assertFalse(original_grants[0]["revoked"])
        checkpoint=self.root.parent/"ingestion-checkpoint"
        restored=self.root.parent/"ingestion-restored"
        saved=backup.create(self.root,checkpoint,services_stopped=True)
        result=backup.restore(checkpoint,restored,services_stopped=True,
                              expected_backup_id=saved["backup_id"])
        self.assertTrue(result["monitoring_ingestion_grants_revoked"])
        self.assertFalse(result["decision_grade"])
        grants=api.grants(restored,self.admin)
        self.assertEqual(len(grants),1)
        self.assertEqual(grants[0]["id"],original_grants[0]["id"])
        self.assertEqual(grants[0]["used"],1)
        self.assertEqual(grants[0]["state"],"revoked")
        self.assertTrue(grants[0]["revoked"])
        with self.assertRaises(access.AccessDenied):
            api.check(restored,self.token)
        with self.assertRaises(access.AccessDenied):
            api.submit(restored,self.token,self.batch(("report",report(self.p))))
        with access.db(self.root) as source, access.db(restored) as recovered:
            query=("SELECT grant_id,request_id,request_digest,payload,digest,audit_seq"
                   " FROM lifecycle_ingestion_requests ORDER BY grant_id,request_id")
            self.assertEqual([tuple(r) for r in source.execute(query)],
                             [tuple(r) for r in recovered.execute(query)])
            event=recovered.execute("SELECT actor,object_id FROM audit WHERE action=?",
                                    (api.REVOKE,)).fetchall()
            self.assertEqual([tuple(r) for r in event],
                             [("local-admin",self.grant["grant_id"])])
        self.assertEqual(api.submit(self.root,self.token,self.batch(("report",report(self.p)))),
                         original_receipt)
        self.assertEqual(api.grants(self.root,self.admin),original_grants)
        # New local governance can explicitly issue a replacement credential.
        replacement=api.issue(restored,self.admin,{"monitor_id":self.ident,
            "owner":self.operator["user_id"],"scopes":["check"],"ttl_seconds":600,
            "max_uses":1},confirmed=True)
        self.assertNotEqual(replacement["bearer_token"],self.token)
        self.assertEqual(api.check(restored,replacement["bearer_token"])["monitor_id"],self.ident)
        self.assertEqual(backup.check(checkpoint),saved)

    def test_restore_refuses_corrupt_ingestion_history_before_publication(self):
        from caeval import institution_backup as backup
        self.prepare()
        api.submit(self.root,self.token,self.batch(("report",report(self.p))))
        with access.db(self.root) as conn:
            conn.execute("DELETE FROM lifecycle_ingestion_requests")
        checkpoint=self.root.parent/"corrupt-ingestion-checkpoint"
        restored=self.root.parent/"corrupt-ingestion-restored"
        saved=backup.create(self.root,checkpoint,services_stopped=True)
        with self.assertRaises(access.AccessDenied):
            backup.restore(checkpoint,restored,services_stopped=True,
                           expected_backup_id=saved["backup_id"])
        self.assertFalse(restored.exists())
        self.assertEqual(backup.check(checkpoint),saved)

    def test_expiration_and_disabled_operator(self):
        self.prepare()
        with patch.object(api.time,"time",return_value=self.grant["expires"]):
            with self.assertRaises(access.AccessDenied):
                api.check(self.root,self.token)
        access.disable(self.root,self.operator["user_id"])
        with self.assertRaises(access.AccessDenied):
            api.check(self.root,self.token)

    def test_minimal_feed_stability_and_http_boundary(self):
        self.prepare()
        path="/v1/monitor/check"
        out=self.call("GET",path)
        self.assertEqual(out["status"],"200 OK")
        feed=out["body"]
        self.assertEqual(feed,api.check(self.root,self.token))
        self.assertTrue(feed["attention_required"])
        self.assertTrue(all(set(a)=={"id","kind","severity"} for a in feed["alerts"]))
        self.assertNotIn("numerator",json.dumps(feed))
        for changes in ({"HTTP_HOST":"example.org"},{"HTTP_COOKIE":"sid=test"},
                        {"HTTP_ORIGIN":"https://example.org"},{"HTTP_AUTHORIZATION":"Bearer invalid"},
                        {"QUERY_STRING":"token=x"}):
            self.assertEqual(self.call("GET",path,**changes)["status"],"403 Forbidden")
        result=self.call("POST","/v1/monitor/ingest",self.batch(("report",report(self.p))))
        self.assertEqual(result["status"],"200 OK")
        self.assertEqual(result["headers"]["Cache-Control"],"no-store")
        self.assertIn("/v1/monitor/ingest",api.openapi()["paths"])

    def test_grant_browser_secret_only_once(self):
        self.prepare()
        self.assertEqual(self.request("operator","/lifecycle-ingestion-grants")["status"],"403 Forbidden")
        out=self.request("admin","/lifecycle-ingestion-grants")
        self.assertEqual(out["status"],"200 OK")
        self.assertNotIn(self.token,str(out["body"]))
        form={"monitor_id":self.ident,"owner":self.operator["user_id"],"ttl_seconds":"600",
              "max_uses":"2","check":"yes","confirm":"yes"}
        self.assertEqual(self.request("admin","/lifecycle-ingestion-issue","POST",form)["status"],"403 Forbidden")
        self.assertEqual(self.post("operator","/lifecycle-ingestion-issue",form)["status"],"403 Forbidden")
        self.assertEqual(self.post("admin","/lifecycle-ingestion-issue",form)["status"],"200 OK")
        with access.db(self.root) as conn:
            row=conn.execute("SELECT token_hash FROM lifecycle_ingestion_grants WHERE id=?",(self.grant["grant_id"],)).fetchone()
            self.assertEqual(row["token_hash"],api._hash(self.token))
            self.assertNotEqual(row["token_hash"],self.token)

    def test_receipt_event_must_match_historical_grant_scope(self):
        self.prepare(scopes=("report","check"))
        api.submit(self.root,self.token,self.batch(("report",report(self.p))))
        # Simulate inconsistent restored grant metadata, including its
        # issuance digest, to exercise the independent receipt/scope check.
        with access.db(self.root) as conn:
            gid=self.grant["grant_id"]
            conn.execute("UPDATE lifecycle_ingestion_grants SET scopes=? WHERE id=?",
                         (json.dumps(["check"]),gid))
            row=conn.execute("SELECT * FROM lifecycle_ingestion_grants WHERE id=?",(gid,)).fetchone()
            conn.execute("UPDATE audit SET object_id=? WHERE seq=?",
                         (gid+":"+api._binding(row),row["audit_seq"]))
        with self.assertRaises(access.AccessDenied):
            api.grants(self.root,self.admin)

    def test_deleted_receipt_refuses_grant_replay(self):
        self.prepare()
        api.submit(self.root,self.token,self.batch(("report",report(self.p))))
        with access.db(self.root) as conn:
            conn.execute("DELETE FROM lifecycle_ingestion_requests")
        with self.assertRaises(access.AccessDenied):
            api.check(self.root,self.token)


    def test_commissioning_check_only_credential(self):
        self.prepare(scopes=("check",))
        def check(**changes):
            return api.check_polling_credential(self.root,self.token,changes.get("monitor",self.ident),
                changes.get("digest",self.p["digest"]),minimum_remaining=changes.get("remaining",60))
        result=check()
        self.assertEqual(result["scope"],"check")
        self.assertFalse(result["live_http_checked"])
        self.assertNotIn(self.token,json.dumps(result))
        for change in ({"monitor":"other"},{"digest":"0"*64},{"remaining":601}):
            with self.subTest(change=change),self.assertRaises(ValueError): check(**change)
        api.revoke(self.root,self.admin,self.grant["grant_id"])
        with self.assertRaises(ValueError): check()

    def test_commissioning_refuses_overbroad_credential(self):
        self.prepare()
        with self.assertRaises(ValueError):
            api.check_polling_credential(self.root,self.token,self.ident,self.p["digest"],minimum_remaining=60)
        self.assertEqual(api.check(self.root,self.token)["monitor_id"],self.ident)

    def test_expiry_at_receipt_audit_rolls_back(self):
        self.prepare()
        real_audit=api.u._audit
        def audit(conn,actor,action,obj):
            if action==api.USE:
                with patch.object(api.time,"time",return_value=self.grant["expires"]):
                    return real_audit(conn,actor,action,obj)
            return real_audit(conn,actor,action,obj)
        with patch.object(api.u,"_audit",side_effect=audit):
            with self.assertRaises(ValueError):
                api.submit(self.root,self.token,self.batch(("report",report(self.p))))
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_ingestion_requests").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_monitor_events").fetchone()[0],0)
        self.assertEqual(api.grants(self.root,self.admin)[0]["used"],0)


    def test_native_polling_grant_rotation_preserves_old_grant(self):
        import os
        import tempfile
        from pathlib import Path
        from caeval import monitor_credential_rotation as rotation, monitor_alert_worker as worker
        if os.name!="posix":
            self.skipTest("POSIX credential replacement")
        self.prepare(scopes=("check",))
        replacement=api.issue(self.root,self.admin,{"monitor_id":self.ident,"owner":self.operator["user_id"],
            "scopes":["check"],"ttl_seconds":600,"max_uses":1},confirmed=True)
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp).resolve()
            for name,token in (("check-token",self.token),("next-check-token",replacement["bearer_token"]),("relay-token","f"*64)):
                fd=os.open(directory/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w") as handle:handle.write(token+"\n")
            def validate(token):
                return api.check_polling_credential(self.root,token,self.ident,self.p["digest"],minimum_remaining=60)
            approved=rotation.preview(directory,"a"*64,validate)
            result=rotation.rotate(directory,"a"*64,approved["approval_digest"],validate,confirmed=True)
            self.assertTrue(result["credential_replaced"])
            self.assertEqual(api.check(self.root,worker._secret(directory/"check-token")),api.check(self.root,self.token))
            api.revoke(self.root,self.admin,self.grant["grant_id"])
            self.assertEqual(api.check(self.root,worker._secret(directory/"check-token"))["monitor_id"],self.ident)
            with self.assertRaises(ValueError):
                api.check(self.root,self.token)


    def test_expired_grant_frees_live_capacity_without_deleting_history(self):
        self.prepare(scopes=("check",))
        spec={"monitor_id":self.ident,"owner":self.operator["user_id"],"scopes":["check"],"ttl_seconds":600,"max_uses":1}
        with patch.object(api.grant_capacity,"MAX_ACTIVE",1):
            with self.assertRaises(ValueError):
                api.issue(self.root,self.admin,spec,confirmed=True)
            with patch.object(api.time,"time",return_value=self.grant["expires"]):
                replacement=api.issue(self.root,self.admin,spec,confirmed=True)
                inventory=api.grant_inventory(self.root,self.admin)
                self.assertEqual(inventory["capacity"]["active"],1)
                self.assertEqual(inventory["capacity"]["total"],2)
                self.assertEqual(inventory["capacity"]["expired"],1)
                self.assertEqual(api.check(self.root,replacement["bearer_token"])["monitor_id"],self.ident)
                with self.assertRaises(ValueError):
                    api.check(self.root,self.token)
            with access.db(self.root) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM lifecycle_ingestion_grants").fetchone()[0],2)
                api._inventory(conn)


if __name__=="__main__":
    unittest.main()
