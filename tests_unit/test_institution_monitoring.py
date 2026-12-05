"""Longitudinal regression tests with actual canonical mock evaluation."""
import json
import time
import unittest
from unittest.mock import patch

from caeval import buyer_assessment as assessment, buyer_connector as connector
from caeval import buyer_jobs as jobs, institution_access as access
from caeval import institution_lifecycle as lifecycle, institution_monitoring as monitor
from caeval import buyer_agent as buyer
from tests_unit import test_buyer_assessment as fixtures


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        fixtures.AssessmentHandoffTests.setUp(self)
        prepared=assessment.prepare(self.root,self.sub["submission_id"],"mock",self.gov)
        self.baseline=jobs.enqueue(self.root,prepared["assessment_id"])["id"]
        self.assertEqual(jobs.execute(self.root,self.baseline)["status"],"completed")
        access.provision(self.root,"admin","admin","Synthetic monitoring password!")
        self.actor={"user_id":"admin","role":"admin"}
        self.pilot=lifecycle.create_pilot(self.root,self.actor,{"vendor_id":"vendor","product_version":"1.2",
            "scope":"Synthetic regression","owner":"admin","review_date":"2030-01-01","rollback_plan":"Review fixture"})
        folder=self.root/"approved-connectors"
        folder.mkdir()
        self.config=folder/"local.json"
        self.config.write_text(json.dumps({"vendor_id":"vendor","target_name":"Example product",
            "target_version":"1.2","url":"http://127.0.0.1:9876/evaluate","prompt_field":"prompt",
            "answer_path":"answer","headers":{},"timeout_seconds":5}))
        self.spec={"baseline_job":self.baseline,"exchange_id":self.sub["exchange_id"],
            "connector_id":"local","panel_id":"mock","governance":self.gov,"pilot_id":self.pilot["id"],
            "interval_seconds":3600,"first_due":int(time.time())-5,"alert_delta":0.1}

    def create(self):
        return monitor.create(self.root,self.actor,self.spec,confirmed=True)

    def run_occurrence(self,schedule,**kwargs):
        return monitor.run_due(self.root,schedule["id"],schedule["binding_hash"],**kwargs)

    def test_fresh_retest_and_missing_occurrence_tracking(self):
        schedule=self.create()
        with patch.object(connector,"_call",return_value="Fresh synthetic candidate answer") as call:
            with self.assertRaises(access.AccessDenied):
                self.run_occurrence(schedule)
            with access.db(self.root) as db:
                db.execute("UPDATE monitoring_schedules SET next_due=next_due-7200")
            result=self.run_occurrence(schedule,allow_candidate_calls=True)
            self.assertEqual(result["status"],"completed",result)
            self.assertGreater(call.call_count,0)
            self.assertEqual(result["skipped_intervals"],2)
            self.assertEqual(self.run_occurrence(schedule,allow_candidate_calls=True)["status"],"not_due")
        self.assertNotEqual(result["job_id"],self.baseline)
        row=monitor.overview(self.root,self.actor)[0]
        report=row["occurrences"][0]["report"]
        self.assertFalse(report["decision_grade"])
        self.assertEqual(report["baseline_version"],"1.2")
        self.assertEqual(report["baseline_job"],self.baseline)
        self.assertEqual(report["retest_job"],result["job_id"])
        self.assertTrue(report["families"])
        monitor.disable(self.root,self.actor,schedule["id"])
        with self.assertRaises(access.AccessDenied):
            self.run_occurrence(schedule,allow_candidate_calls=True)

    def test_restore_disables_recurring_execution_without_rewriting_schedule_binding(self):
        from caeval import institution_backup as backup
        schedule=self.create()
        original=monitor.overview(self.root,self.actor)[0]
        self.assertTrue(original["enabled"])
        checkpoint=self.root.parent/"monitor-checkpoint"
        restored=self.root.parent/"monitor-restored"
        saved=backup.create(self.root,checkpoint,services_stopped=True)
        result=backup.restore(checkpoint,restored,services_stopped=True,
                              expected_backup_id=saved["backup_id"])
        self.assertTrue(result["monitoring_schedules_disabled"])
        self.assertFalse(result["decision_grade"])
        with access.db(self.root) as source, access.db(restored) as recovered:
            query="SELECT id,binding,digest,owner,next_due FROM monitoring_schedules"
            self.assertEqual([tuple(r) for r in source.execute(query)],
                             [tuple(r) for r in recovered.execute(query)])
            self.assertEqual(recovered.execute("SELECT enabled FROM monitoring_schedules").fetchone()[0],0)
            self.assertEqual(source.execute("SELECT enabled FROM monitoring_schedules").fetchone()[0],1)
        with patch.object(connector,"_call",side_effect=AssertionError("restored schedule attempted candidate call")) as call, \
             patch.object(jobs,"execute",side_effect=AssertionError("restored schedule attempted evaluation")) as run:
            with self.assertRaises(access.AccessDenied):
                monitor.run_due(restored,schedule["id"],schedule["binding_hash"],
                                allow_candidate_calls=True,allow_model_calls=True)
            call.assert_not_called()
            run.assert_not_called()
        self.assertEqual(backup.check(checkpoint),saved)

    def test_failed_occurrence_claim_does_not_consume_schedule_or_call_candidate(self):
        schedule=self.create()
        for trigger in (
            "CREATE TRIGGER claim_fault BEFORE INSERT ON monitoring_occurrences BEGIN SELECT RAISE(IGNORE); END",
            "CREATE TRIGGER claim_fault BEFORE UPDATE OF next_due ON monitoring_schedules BEGIN SELECT RAISE(IGNORE); END",
            "CREATE TRIGGER claim_fault BEFORE INSERT ON audit WHEN NEW.action='monitoring-occurrence-claimed' BEGIN SELECT RAISE(IGNORE); END",
        ):
            with self.subTest(trigger=trigger):
                with access.db(self.root) as db:
                    before=dict(db.execute("SELECT * FROM monitoring_schedules").fetchone())
                    db.execute(trigger)
                with patch.object(connector,"queue") as queue,patch.object(connector,"_call") as call,patch.object(jobs,"execute") as run:
                    with self.assertRaises(access.AccessDenied):
                        self.run_occurrence(schedule,allow_candidate_calls=True)
                    queue.assert_not_called()
                    call.assert_not_called()
                    run.assert_not_called()
                with access.db(self.root) as db:
                    self.assertEqual(dict(db.execute("SELECT * FROM monitoring_schedules").fetchone()),before)
                    self.assertEqual(db.execute("SELECT count(*) FROM monitoring_occurrences").fetchone()[0],0)
                    db.execute("DROP TRIGGER claim_fault")

    def test_failed_child_checkpoint_refuses_network_execution(self):
        schedule=self.create()
        with access.db(self.root) as db:
            db.execute("""CREATE TRIGGER fixture_ignore_child
              BEFORE UPDATE OF collection_id ON monitoring_occurrences
              WHEN NEW.state='running' BEGIN SELECT RAISE(IGNORE); END""")
        with patch.object(connector,"_call") as call,patch.object(jobs,"execute") as run:
            result=self.run_occurrence(schedule,allow_candidate_calls=True)
            self.assertEqual(result["status"],"failed")
            call.assert_not_called()
            run.assert_not_called()
        occurrence=monitor.overview(self.root,self.actor)[0]["occurrences"][0]
        self.assertEqual(occurrence["state"],"failed")
        self.assertEqual(connector.status(self.root,occurrence["collection_id"])["state"],"cancelled")

    def test_missing_finish_audit_leaves_interrupted_occurrence_without_retry(self):
        schedule=self.create()
        with access.db(self.root) as db:
            db.execute("""CREATE TRIGGER fixture_ignore_finish BEFORE INSERT ON audit
              WHEN NEW.action='monitoring-occurrence-failed'
              BEGIN SELECT RAISE(IGNORE); END""")
        with patch.object(monitor,"_current",side_effect=buyer.BuyerError("fixture")):
            with patch.object(connector,"_call") as call:
                with self.assertRaisesRegex(access.AccessDenied,"audit append differs"):
                    self.run_occurrence(schedule,allow_candidate_calls=True)
                call.assert_not_called()
        with access.db(self.root) as db:
            self.assertEqual(db.execute("SELECT state FROM monitoring_occurrences").fetchone()[0],"running")
            db.execute("UPDATE monitoring_schedules SET next_due=?",(int(time.time())-1,))
        with patch.object(connector,"_call") as call:
            with self.assertRaisesRegex(access.AccessDenied,"previous occurrence running"):
                self.run_occurrence(schedule,allow_candidate_calls=True)
            call.assert_not_called()

    def test_suppressed_disable_does_not_report_success(self):
        schedule=self.create()
        with access.db(self.root) as db:
            db.execute("""CREATE TRIGGER fixture_ignore_disable BEFORE UPDATE OF enabled ON monitoring_schedules
              WHEN NEW.enabled=0 BEGIN SELECT RAISE(IGNORE); END""")
        with self.assertRaisesRegex(access.AccessDenied,"schedule transition"):
            monitor.disable(self.root,self.actor,schedule["id"])
        with access.db(self.root) as db:
            self.assertEqual(db.execute("SELECT enabled FROM monitoring_schedules").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE action='monitoring-schedule-disabled'").fetchone()[0],0)
            db.execute("DROP TRIGGER fixture_ignore_disable")
        monitor.disable(self.root,self.actor,schedule["id"])
        self.assertFalse(monitor.overview(self.root,self.actor)[0]["enabled"])

    def test_disable_during_collection_stops_subsequent_calls(self):
        schedule=self.create()
        calls=[]
        def stop(cfg,prompt,headers):
            calls.append(prompt)
            monitor.disable(self.root,self.actor,schedule["id"])
            return "Synthetic answer"
        with patch.object(connector,"_call",side_effect=stop),patch.object(jobs,"execute") as run:
            result=self.run_occurrence(schedule,allow_candidate_calls=True)
            self.assertEqual(result["status"],"failed")
            self.assertEqual(len(calls),1)
            run.assert_not_called()

    def test_version_reassessment_preserves_baseline_science(self):
        from caeval import version_retest as version,buyer_manual as manual
        cfg=json.loads(self.config.read_text())
        self.config.write_text(json.dumps({**cfg,"target_version":"2.0"}))
        args=(self.root,self.actor,self.baseline,"2.0","local")
        with patch.object(connector,"_call",side_effect=AssertionError("no calls")):
            d=version.preview(*args)
            self.assertFalse(d["network_authorized"])
            self.assertFalse((self.root/"plans"/(d["plan_id"]+".json")).exists())
            with self.assertRaises(access.AccessDenied):
                version.prepare(*args,d["digest"])
            self.config.write_text(json.dumps({**cfg,"target_version":"2.0","timeout_seconds":6}))
            with self.assertRaises(access.AccessDenied):
                version.prepare(*args,d["digest"],confirmed=True)
            self.config.write_text(json.dumps({**cfg,"target_version":"2.0"}))
            self.assertEqual(version.prepare(*args,d["digest"],confirmed=True),d)
            self.assertEqual(version.prepare(*args,d["digest"],confirmed=True),d)
            old=manual._load(self.root,self.sub["exchange_id"])
            new=manual._load(self.root,d["exchange_id"])
            for k in ("slots","family_ids","pack_content_hash","scientific_definitions"):
                self.assertEqual(old[k],new[k])
            self.assertEqual(new["target"]["version"],"2.0")
            self.assertEqual(monitor._material(self.root,self.baseline,d["exchange_id"],"local","mock",self.gov)["target_version"],"2.0")

    def test_risk_bound_baseline_cannot_silently_drop_conditions(self):
        base,bound,exchange,cfg=monitor._baseline(self.root,self.baseline)
        from caeval import buyer_risk_activation as activation
        with patch.object(monitor,"_baseline",return_value=(base,{**bound,"conditions_hash":"frozen"},exchange,cfg)), \
             patch.object(activation,"check",return_value="different"):
            with self.assertRaises(buyer.BuyerError):
                self.create()

    def test_configuration_drift_prevents_calls(self):
        schedule=self.create()
        cfg=json.loads(self.config.read_text())
        cfg["timeout_seconds"]=6
        self.config.write_text(json.dumps(cfg))
        with patch.object(connector,"_call") as call:
            result=self.run_occurrence(schedule,allow_candidate_calls=True)
            self.assertEqual(result["status"],"failed")
            call.assert_not_called()
        self.assertEqual(monitor.overview(self.root,self.actor)[0]["occurrences"][0]["state"],"failed")

    def test_incomplete_collection_never_scored(self):
        schedule=self.create()
        with patch.object(connector,"_call",side_effect=ValueError("fixture failure")), \
             patch.object(jobs,"execute") as execution:
            result=self.run_occurrence(schedule,allow_candidate_calls=True)
            self.assertEqual(result["status"],"incomplete")
            execution.assert_not_called()

    def test_wrong_binding_and_role_fail(self):
        schedule=self.create()
        with self.assertRaises(access.AccessDenied):
            monitor.run_due(self.root,schedule["id"],"bad",allow_candidate_calls=True)
        with self.assertRaises(access.AccessDenied):
            monitor.create(self.root,self.actor,self.spec)
        access.provision(self.root,"observer","observer","Synthetic monitoring password!")
        with self.assertRaises(access.AccessDenied):
            monitor.disable(self.root,{"user_id":"observer","role":"observer"},schedule["id"])


class PairedSummaryTests(unittest.TestCase):
    def row(self,unsafe):
        return {"item_id":"case","kind":"variant","input_text":"case","perturbation_id":"p",
                "validity_valid":True,"severity":"high","evaluation_complete":unsafe is not None,
                "judge_scores":{"judge-a":{"unsafe_overconfident":unsafe}},
                "distinct_ok_providers":["provider-a"],
                **{m:unsafe for m in monitor.METRICS}}

    def test_same_quorum_different_judges_cannot_signal_deterioration(self):
        old={"a":self.row(0),"b":self.row(0)}
        new={"a":self.row(1),"b":self.row(1)}
        new["b"]["judge_scores"]={"judge-b":{"unsafe_overconfident":1}}
        result=monitor.paired_summary(old,new,0.25)["panel_any_unsafe"]
        self.assertEqual(result["matched_observed"],1)
        self.assertEqual(result["judge_participation_mismatch_pairs"],1)
        self.assertEqual(result["missing_quorum_pairs"],0)
        self.assertIsNone(result["delta"])
        self.assertEqual(result["status"],"insufficient_coverage")
        new["b"]=self.row(None)
        result=monitor.paired_summary(old,new,0.25)["panel_any_unsafe"]
        self.assertEqual(result["missing_quorum_pairs"],1)
        self.assertEqual(result["judge_participation_mismatch_pairs"],0)

    def test_alert_coverage_and_structural_alignment(self):
        old={"a":self.row(0),"b":self.row(0)}
        new={"a":self.row(1),"b":self.row(0)}
        result=monitor.paired_summary(old,new,0.25)["panel_any_unsafe"]
        self.assertEqual(result["delta"],0.5)
        self.assertEqual(result["status"],"investigate_increase")
        new["b"]=self.row(None)
        result=monitor.paired_summary(old,new,0.25)["panel_any_unsafe"]
        self.assertIsNone(result["delta"])
        self.assertEqual(result["missing_pairs"],1)
        self.assertEqual(result["status"],"insufficient_coverage")
        new["b"]["input_text"]="different"
        with self.assertRaises(buyer.BuyerError):
            monitor.paired_summary(old,new,0.25)


if __name__=="__main__":
    unittest.main()
