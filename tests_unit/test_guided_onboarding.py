"""Guided onboarding freezes exact approved pack and connector."""
import json
import unittest
from unittest.mock import patch
from caeval import (guided_onboarding as guide,buyer_connector as connector,
                    buyer_agent as buyer,institution_access as access)
from tests_unit.test_buyer_assessment import AssessmentHandoffTests


class GuidedTests(unittest.TestCase):
    setUp=AssessmentHandoffTests.setUp

    def test_exact_preview_queue_idempotence_and_drift(self):
        access.provision(self.root,"operator","operator","Synthetic long password")
        actor={"user_id":"operator","role":"operator"}
        from caeval import buyer_manual as manual
        pid=manual._load(self.root,self.sub["exchange_id"])["plan_id"]
        folder=self.root/"approved-connectors"
        folder.mkdir()
        cfg={"vendor_id":"vendor","target_name":"Example product","target_version":"1.2",
             "url":"http://127.0.0.1:8769/evaluate","protocol":"clinical-ai-eval-candidate/1",
             "headers":{},"timeout_seconds":5}
        path=folder/"fixture.json"
        path.write_text(json.dumps(cfg))
        (folder/"other.json").write_text(json.dumps({**cfg,"target_version":"wrong"}))
        options=guide.options(self.root,actor,pid)
        self.assertEqual([c["connector_id"] for c in options["connectors"]],["fixture"])
        args=(self.root,actor,pid,"fixture","fixture")
        with patch.object(connector,"_call",side_effect=AssertionError("no candidate calls")):
            d=guide.preview(*args)
            with self.assertRaises(access.AccessDenied):
                guide.approve(*args,d["digest"])
            path.write_text(json.dumps({**cfg,"timeout_seconds":6}))
            with self.assertRaises(access.AccessDenied):
                guide.approve(*args,d["digest"],confirmed=True)
            path.write_text(json.dumps(cfg))
            a=guide.approve(*args,d["digest"],confirmed=True)
            b=guide.approve(*args,d["digest"],confirmed=True)
            self.assertEqual(a,b)
            self.assertEqual(a["state"],"queued")
            self.assertEqual(len(connector.list_collections(self.root)),1)
            self.assertFalse(a["network_authorized"])
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action='guided-collection-approved'").fetchone()[0],1)


    def test_missing_approval_audit_refuses_acknowledgement_and_network(self):
        from caeval import buyer_manual as manual
        access.provision(self.root,"operator","operator","Synthetic long password")
        actor={"user_id":"operator","role":"operator"}
        exchange=manual._load(self.root,self.sub["exchange_id"])
        folder=self.root/"approved-connectors"
        folder.mkdir()
        (folder/"fixture.json").write_text(json.dumps({"vendor_id":"vendor",
            "target_name":"Example product","target_version":"1.2",
            "url":"http://127.0.0.1:8769/evaluate","protocol":"clinical-ai-eval-candidate/1",
            "headers":{},"timeout_seconds":5}))
        args=(self.root,actor,exchange["plan_id"],"fixture","fixture")
        preview=guide.preview(*args)
        with access.db(self.root) as db:
            db.execute("""CREATE TRIGGER fixture_fault BEFORE INSERT ON audit
              WHEN NEW.action='guided-collection-approved' BEGIN SELECT RAISE(IGNORE); END""")
        with self.assertRaisesRegex(access.AccessDenied,"audit append differs"):
            guide.approve(*args,preview["digest"],confirmed=True)
        row=connector.list_collections(self.root)[0]
        self.assertEqual(row["state"],"queued")
        with patch.object(connector,"_call") as call:
            with self.assertRaises(access.AccessDenied):
                connector.execute(self.root,row["id"],row["binding_hash"],"operator")
            call.assert_not_called()
        with access.db(self.root) as db:
            db.execute("DROP TRIGGER fixture_fault")
        approved=guide.approve(*args,preview["digest"],confirmed=True)
        self.assertEqual(approved["collection_id"],row["id"])
        def remove_approval(*args):
            with access.db(self.root) as db:
                db.execute("DELETE FROM audit WHERE action='guided-collection-approved'")
            return "Synthetic answer"
        with patch.object(connector,"_call",side_effect=remove_approval) as call, \
             patch.object(manual,"import_response") as handoff:
            result=connector.execute(self.root,row["id"],row["binding_hash"],"operator")
            self.assertEqual(result["state"],"failed")
            call.assert_called_once()
            handoff.assert_not_called()

    def test_unapproved_orphan_and_mid_run_drift_fail_closed(self):
        from caeval import buyer_manual as manual
        access.provision(self.root,"operator","operator","Synthetic long password")
        actor={"user_id":"operator","role":"operator"}
        exchange=manual._load(self.root,self.sub["exchange_id"])
        folder=self.root/"approved-connectors"
        folder.mkdir()
        cfg={"vendor_id":"vendor","target_name":"Example product","target_version":"1.2",
             "url":"http://127.0.0.1:8769/evaluate","protocol":"clinical-ai-eval-candidate/1",
             "headers":{},"timeout_seconds":5}
        path=folder/"fixture.json"
        path.write_text(json.dumps(cfg))
        args=(self.root,actor,exchange["plan_id"],"fixture","fixture")
        d=guide.preview(*args)
        orphan=connector.queue(self.root,exchange["exchange_id"],"fixture",
                             expected_binding=d["collection_binding_hash"],guided=True)
        with patch.object(connector,"_call",side_effect=AssertionError("must not transmit")) as call:
            with self.assertRaises(access.AccessDenied):
                connector.execute(self.root,orphan["id"],orphan["binding_hash"],"operator")
            call.assert_not_called()
        approved=guide.approve(*args,d["digest"],confirmed=True)
        self.assertEqual(approved["collection_id"],orphan["id"])
        calls=[]
        def drift(cfg_arg,prompt,headers):
            calls.append(prompt)
            path.write_text(json.dumps({**cfg,"timeout_seconds":6}))
            return "Synthetic reply"
        with patch.object(connector,"_call",side_effect=drift):
            result=connector.execute(self.root,orphan["id"],orphan["binding_hash"],"operator")
        self.assertEqual(len(calls),1)
        self.assertEqual(result["state"],"failed")
