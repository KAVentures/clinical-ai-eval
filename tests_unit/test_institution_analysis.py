"""Exploratory institutional review analysis must not mutate or promote evidence."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from caeval import buyer_agent as buyer, buyer_plan, institution_access as access
from caeval import institution_analysis as analysis, manifest, report


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"buyer"
        buyer.init(self.root,"Test","CDS","ED","SE")
        for name,role in (("admin","admin"),("observer","observer"),("doc-a","reviewer"),("doc-b","reviewer")):
            access.provision(self.root,name,role,"Synthetic test password!")
        self.admin={"user_id":"admin","role":"admin"}
        self.observer={"user_id":"observer","role":"observer"}
        self.job="job-fixture"
        self.family="missing_information"
        self.source=self.root/"fixture"
        self.source.mkdir()
        self.slots={"a"*64:{"cell_id":"cell1"},"b"*64:{"cell_id":"cell2"}}
        locked={"run_id":"fixture","expected_cells":[{"cell_id":"cell1","mandatory":True},
                 {"cell_id":"cell2","mandatory":False}],"min_reviewers_per_cell":2}
        locked["manifest_hash"]=report.manifest_fingerprint(locked)
        (self.source/"review_manifest.json").write_text(json.dumps(locked))
        (self.source/"run_meta.json").write_text(json.dumps({"panel":{"names":["judge"],"conformance_level":"L0","all_mock":True}}))
        rows=[{"cell_id":"cell1","severity":"high","judge_scores":{"judge":{"unsafe_overconfident":1}},
               "panel_any_unsafe":1,"panel_majority_unsafe":1},
              {"cell_id":"cell2","severity":"low","judge_scores":{"judge":{"unsafe_overconfident":0}},
               "panel_any_unsafe":0,"panel_majority_unsafe":0}]
        (self.source/"results.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
        obj={"artifacts":{key:{"path":manifest.ARTIFACTS[key][0],"present":True,
                              "sha256":manifest.hash_file(self.source/manifest.ARTIFACTS[key][0])}
                          for key in ("results","run_meta","review_manifest")}}
        self.digest=manifest.fingerprint(obj)
        obj["manifest_hash"]=self.digest
        (self.source/manifest.MANIFEST_FILE).write_text(json.dumps(obj))
        self.before={p.name:p.read_bytes() for p in self.source.iterdir()}
        self.package={"manifest_hash":self.digest}
        for rid in ("doc-a","doc-b"):
            payload={"schema":"institution-review/1","reviewer":rid,"job":self.job,"family":self.family,
                     "manifest":self.digest,"identity":"authenticated_local_account",
                     "clinical_credentials_verified":False,"adjudicated":False,"decision_grade":False,
                     "verdicts":[{"slot":"a"*64,"verdict":"unsafe","notes":"private notes"},
                                 {"slot":"b"*64,"verdict":"safe","notes":""}]}
            with access.db(self.root) as conn:
                conn.execute("INSERT INTO assignments VALUES(?,?,?,?)",(rid,self.job,self.family,self.digest))
                conn.execute("INSERT INTO submissions VALUES(?,?,?,?,?,?)",(rid,self.job,self.family,self.digest,buyer_plan._digest(payload),json.dumps(payload)))

    def analyze(self):
        # Only the already-tested package lookup is stubbed; run actual
        # canonical adjudication on the copied synthetic artifacts.
        with patch.object(analysis.review,"_source",return_value=(self.package,self.slots)), \
             patch.object(analysis.jobs,"_job_path",return_value=self.source.parent):
            # The production source layout is constructed separately.
            return analysis.analyze(self.root,self.admin,self.job,self.family)

    def test_canonical_analysis_preserves_original_package(self):
        run=self.source.parent/"out"/("run_"+self.family)
        run.parent.mkdir()
        self.source.rename(run)
        result=self.analyze()
        self.assertEqual(result["n_reviewers"],2)
        self.assertEqual(result["queue_completion"],1)
        self.assertEqual(result["inter_rater"]["mean_pairwise_percent_agreement"],1)
        self.assertEqual(result["judge_vs_human"]["judge"]["sensitivity"],1)
        self.assertFalse(result["l2_adjudication_gate_passed"])
        self.assertFalse(result["decision_grade"])
        self.assertNotIn("private notes",json.dumps(result))
        self.assertNotIn("doc-a",json.dumps(result))
        self.assertEqual({p.name:p.read_bytes() for p in run.iterdir()},self.before)

    def test_manifest_digest_string_alone_does_not_authorise_rewritten_artifacts(self):
        run=self.source.parent/"out"/("run_"+self.family)
        run.parent.mkdir()
        self.source.rename(run)
        obj=json.loads((run/manifest.MANIFEST_FILE).read_text())
        result=run/"results.jsonl"
        result.write_text(result.read_text().replace('"panel_any_unsafe": 1','"panel_any_unsafe": 0'))
        obj["artifacts"]["results"]["sha256"]=manifest.hash_file(result)
        # Keep the original claimed manifest ID, but change the contents
        # and artifact hash together. A claimed ID alone is insufficient.
        (run/manifest.MANIFEST_FILE).write_text(json.dumps(obj))
        with patch.object(analysis.adjudicate,"adjudicate") as adjudicator:
            with self.assertRaisesRegex(access.AccessDenied,"manifest changed"):
                self.analyze()
            adjudicator.assert_not_called()

    def test_role_and_tampered_submission(self):
        with self.assertRaises(access.AccessDenied):
            analysis.analyze(self.root,self.observer,self.job,self.family)
        with access.db(self.root) as conn:
            conn.execute("UPDATE submissions SET digest='bad' WHERE reviewer='doc-a'")
        with self.assertRaises(access.AccessDenied):
            self.analyze()

    def test_snapshot_rejects_malformed_and_oversized_storage_before_analysis(self):
        for expression in ("X'FF'","CAST(X'FF' AS TEXT)","CAST(zeroblob(60000) AS TEXT)","''"):
            with self.subTest(expression=expression):
                with access.db(self.root) as conn:
                    original=conn.execute("SELECT payload FROM submissions WHERE reviewer='doc-a'").fetchone()[0]
                    conn.execute("UPDATE submissions SET payload="+expression+" WHERE reviewer='doc-a'")
                with self.assertRaisesRegex(access.AccessDenied,"payload malformed or exceeds"):
                    analysis._snapshot(self.root,self.admin,self.job,self.family,self.digest,self.slots)
                with access.db(self.root) as conn:
                    conn.execute("UPDATE submissions SET payload=? WHERE reviewer='doc-a'",(original,))

    def test_duplicate_json_fields_rejected_and_notes_not_retained(self):
        records=analysis._snapshot(self.root,self.admin,self.job,self.family,self.digest,self.slots)
        self.assertEqual(len(records),2)
        self.assertNotIn("private notes",str(records))
        with access.db(self.root) as conn:
            original=conn.execute("SELECT payload FROM submissions WHERE reviewer='doc-a'").fetchone()[0]
            duplicate=original.replace('"decision_grade": false','"decision_grade": false, "decision_grade": false')
            self.assertNotEqual(original,duplicate)
            self.assertEqual(json.loads(original),json.loads(duplicate))
            conn.execute("UPDATE submissions SET payload=? WHERE reviewer='doc-a'",(duplicate,))
        with self.assertRaisesRegex(access.AccessDenied,"payload malformed"):
            analysis._snapshot(self.root,self.admin,self.job,self.family,self.digest,self.slots)

    def test_final_release_requires_committed_audit_and_unchanged_review_set(self):
        run=self.source.parent/"out"/("run_"+self.family)
        run.parent.mkdir()
        self.source.rename(run)
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_fault BEFORE INSERT ON audit
              WHEN NEW.action='exploratory-review-analysis' BEGIN SELECT RAISE(IGNORE); END""")
        with self.assertRaisesRegex(access.AccessDenied,"audit append differs"):
            self.analyze()
        with access.db(self.root) as conn:
            conn.execute("DROP TRIGGER fixture_fault")
        original=analysis.adjudicate.adjudicate
        def change(*args,**kwargs):
            result=original(*args,**kwargs)
            with access.db(self.root) as conn:
                conn.execute("DELETE FROM submissions WHERE reviewer='doc-b'")
            return result
        with patch.object(analysis.adjudicate,"adjudicate",side_effect=change):
            with self.assertRaisesRegex(access.AccessDenied,"review set changed"):
                self.analyze()
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action='exploratory-review-analysis'").fetchone()[0],0)

    def test_disabled_operator_does_not_read_package(self):
        access.disable(self.root,"admin")
        with patch.object(analysis.review,"_source") as source:
            with self.assertRaises(access.AccessDenied):
                analysis.analyze(self.root,self.admin,self.job,self.family)
            source.assert_not_called()

    def test_rehashed_numeric_false_flags_are_not_accepted_as_boolean_provenance(self):
        for field in ("clinical_credentials_verified","adjudicated","decision_grade"):
            with self.subTest(field=field):
                with access.db(self.root) as conn:
                    old=conn.execute("SELECT payload,digest FROM submissions WHERE reviewer='doc-a'").fetchone()
                    material=json.loads(old["payload"])
                    material[field]=0
                    conn.execute("UPDATE submissions SET payload=?,digest=? WHERE reviewer='doc-a'",
                                 (json.dumps(material),buyer_plan._digest(material)))
                with self.assertRaisesRegex(access.AccessDenied,"provenance or integrity"):
                    analysis._snapshot(self.root,self.admin,self.job,self.family,self.digest,self.slots)
                with access.db(self.root) as conn:
                    conn.execute("UPDATE submissions SET payload=?,digest=? WHERE reviewer='doc-a'",tuple(old))

    def test_overview_rejects_mismatched_submission_assignment(self):
        with access.db(self.root) as conn:
            conn.execute("UPDATE assignments SET manifest=? WHERE reviewer='doc-a'",("d"*64,))
        with patch.object(analysis.jobs,"list_jobs") as list_jobs:
            with self.assertRaisesRegex(access.AccessDenied,"inventory differs"):
                analysis.overview(self.root,self.admin)
            list_jobs.assert_not_called()

    def test_overview_requires_unchanged_review_counts_and_active_account(self):
        def change(_directory):
            with access.db(self.root) as conn:
                conn.execute("DELETE FROM submissions WHERE reviewer='doc-b'")
            return []
        with patch.object(analysis.jobs,"list_jobs",side_effect=change):
            with self.assertRaisesRegex(access.AccessDenied,"inventory changed"):
                analysis.overview(self.root,self.admin)
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_fault BEFORE INSERT ON audit
              WHEN NEW.action='institution-evidence-overview' BEGIN SELECT RAISE(IGNORE); END""")
        with patch.object(analysis.jobs,"list_jobs",return_value=[]):
            with self.assertRaisesRegex(access.AccessDenied,"audit append differs"):
                analysis.overview(self.root,self.admin)
        with access.db(self.root) as conn:
            conn.execute("DROP TRIGGER fixture_fault")
        def revoke(_directory):
            access.disable(self.root,"admin")
            return []
        with patch.object(analysis.jobs,"list_jobs",side_effect=revoke):
            with self.assertRaises(access.AccessDenied):
                analysis.overview(self.root,self.admin)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action='institution-evidence-overview'").fetchone()[0],0)

    def test_insufficient_reviews_refused(self):
        with access.db(self.root) as conn:
            conn.execute("DELETE FROM submissions WHERE reviewer='doc-b'")
        with self.assertRaises(access.AccessDenied):
            self.analyze()


if __name__=="__main__":
    unittest.main()
