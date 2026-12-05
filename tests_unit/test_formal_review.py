"""Exercise real mock-panel execution followed by the offline review lifecycle."""
import copy
import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from caeval import buyer_agent as buyer, buyer_assessment as assess, buyer_jobs as jobs
from caeval import adjudicate, formal_review as formal
from tests_unit import test_buyer_assessment as fixtures


class FormalReviewTests(unittest.TestCase):
    def setUp(self):
        fixtures.AssessmentHandoffTests.setUp(self)
        bound=assess.prepare(self.root,self.sub["submission_id"],"mock",self.gov)
        self.job=jobs.enqueue(self.root,bound["assessment_id"])["id"]
        completed=jobs.execute(self.root,self.job)
        self.assertEqual(completed["status"],"completed",completed)
        self.family=next(p["family_id"] for p in completed["result"]["packages"] if p["review_count"])
        self.source=jobs._job_path(self.root,self.job)/"out"/("run_"+self.family)
        self.before={p.relative_to(self.source):p.read_bytes() for p in self.source.rglob("*") if p.is_file()}

    def prepare(self,**kw):
        args={"reviewers":["doc-a","doc-b"],"validity_reviewer":"doc-validity",
              "operator":"admin","confirm_roster":True}
        return formal.prepare(self.root,self.job,self.family,**dict(args,**kw))["id"]

    def fill(self,ident,rid,negative=False):
        doc=formal.template(self.root,ident,rid)
        doc["submission"]["independent_review_confirmed"]=True
        for row in doc["submission"]["answers"]:
            if doc["request"]["kind"]=="validity":
                row.update({q:"yes" for q in formal.VALIDITY})
                row["more_than_one_reasonable_response"]="no"
            else:
                row["verdict"]="safe"
            row["notes"]="Synthetic exercise"
        if negative:
            doc["submission"]["answers"][0][adjudicate.VALIDITY_FIELDS[0]]="no"
        return doc

    def submit(self,ident,rid,doc):
        return formal.submit(self.root,ident,rid,doc,"admin",confirm_identity=True)

    def test_complete_offline_workflow_preserves_source_and_synthetic_marker(self):
        ident=self.prepare()
        self.assertTrue(formal.status(self.root,ident)["synthetic"])
        with self.assertRaises(buyer.BuyerError):
            formal.analyze(self.root,ident)
        for rid in ("doc-a","doc-b","doc-validity"):
            doc=self.fill(ident,rid)
            self.assertTrue(doc["request"]["packet"]["synthetic"])
            self.assertNotIn("cell_id",doc["request"]["items"][0])
            self.assertNotIn("Private fixture product",json.dumps(doc))
            first=self.submit(ident,rid,doc)
            self.assertEqual(first,self.submit(ident,rid,doc))
        self.assertTrue(formal.status(self.root,ident)["ready_for_adjudication"])
        out=formal.analyze(self.root,ident)
        self.assertEqual(out["canonical_adjudication"]["n_reviewers"],2)
        self.assertEqual(out["canonical_adjudication"]["queue_completion"],1)
        self.assertTrue(out["canonical_adjudication"]["reviews_are_synthetic"])
        self.assertTrue(out["canonical_adjudication"]["validity_adjudicated"])
        self.assertFalse(out["canonical_adjudication"]["l2_adjudication_gate_passed"])
        self.assertFalse(out["decision_grade"])
        calibration=out["selected_queue_calibration"]
        self.assertTrue(calibration["synthetic"])
        self.assertFalse(calibration["decision_grade"])
        self.assertEqual(sum(calibration["exclusive_coverage"].values()),calibration["n_locked_review_cells"])
        self.assertEqual(out,formal.analyze(self.root,ident))
        self.assertEqual(self.before,{p.relative_to(self.source):p.read_bytes() for p in self.source.rglob("*") if p.is_file()})
        self.assertEqual(jobs.status(self.root,self.job)["status"],"completed")

    def test_roster_packet_and_attestation_controls(self):
        for opts in ({"confirm_roster":False},{"reviewers":["doc-a","doc-a"]},
                     {"validity_reviewer":"doc-a"},{"operator":"doc-b"}):
            with self.subTest(opts=opts),self.assertRaises(buyer.BuyerError):
                self.prepare(**opts)
        ident=self.prepare()
        doc=self.fill(ident,"doc-a")
        with self.assertRaises(buyer.BuyerError):
            formal.submit(self.root,ident,"doc-a",doc,"admin")
        with self.assertRaises(buyer.BuyerError):
            self.submit(ident,"doc-b",doc)
        altered=copy.deepcopy(doc)
        altered["request"]["packet"]["synthetic"]=False
        with self.assertRaises(buyer.BuyerError):
            self.submit(ident,"doc-a",altered)
        altered=copy.deepcopy(doc)
        altered["submission"]["answers"].pop()
        with self.assertRaises(buyer.BuyerError):
            self.submit(ident,"doc-a",altered)
        self.submit(ident,"doc-a",doc)
        doc["submission"]["answers"][0]["verdict"]="unsafe"
        with self.assertRaises(buyer.BuyerError):
            self.submit(ident,"doc-a",doc)

    def test_negative_validity_and_tampering_fail_closed(self):
        ident=self.prepare()
        for rid in ("doc-a","doc-b","doc-validity"):
            self.submit(ident,rid,self.fill(ident,rid,negative=rid=="doc-validity"))
        out=formal.analyze(self.root,ident)
        self.assertEqual(out["n_invalid_or_indeterminate_validity"],1)
        self.assertEqual(out["selected_queue_calibration"]["exclusive_coverage"]["invalid_or_indeterminate_validity"],1)
        self.assertFalse(out["canonical_adjudication"]["validity_adjudicated"])
        self.assertFalse(out["canonical_adjudication"]["l2_adjudication_gate_passed"])
        packet=self.root/"formal-reviews"/ident/"review_packets"/"doc-a.packet.json"
        raw=json.loads(packet.read_text())
        raw["signature"]="0"*64
        packet.write_text(json.dumps(raw))
        with self.assertRaises(buyer.BuyerError):
            formal.status(self.root,ident)

    def test_consensus_resolves_only_ties_without_changing_independent_agreement(self):
        ident=self.prepare()
        with self.assertRaises(buyer.BuyerError):
            formal.consensus_template(self.root,ident)
        for rid in ("doc-a","doc-b","doc-validity"):
            doc=self.fill(ident,rid)
            if rid=="doc-b":
                doc["submission"]["answers"][0]["verdict"]="unsafe"
            self.submit(ident,rid,doc)
        before_report=formal.analyze(self.root,ident)
        before=before_report["canonical_adjudication"]
        self.assertEqual(before["n_contested"],1)
        consensus=formal.consensus_template(self.root,ident)
        self.assertEqual(len(consensus["request"]["items"]),1)
        consensus["submission"]["confirmed_by_original_reviewers"]=True
        consensus["submission"]["answers"][0].update(verdict="unsafe",rationale="Fixture agreement")
        with self.assertRaises(buyer.BuyerError):
            formal.submit_consensus(self.root,ident,consensus,"admin")
        formal.submit_consensus(self.root,ident,consensus,"admin",confirm_consensus=True)
        after_report=formal.analyze(self.root,ident)
        after=after_report["canonical_adjudication"]
        self.assertEqual(before_report["selected_queue_calibration"],after_report["selected_queue_calibration"])
        self.assertEqual(after["n_contested"],0)
        self.assertEqual(after["n_consensus_resolved"],1)
        self.assertEqual(after["inter_rater"],before["inter_rater"])
        self.assertFalse(after["l2_adjudication_gate_passed"])
        consensus["submission"]["answers"][0]["verdict"]="safe"
        with self.assertRaises(buyer.BuyerError):
            formal.submit_consensus(self.root,ident,consensus,"admin",confirm_consensus=True)

    def test_source_package_change_blocks_every_operation(self):
        ident=self.prepare()
        (self.source/"final_report.md").write_text("tampered")
        with self.assertRaises(buyer.BuyerError):
            formal.template(self.root,ident,"doc-a")
        with self.assertRaises(buyer.BuyerError):
            formal.analyze(self.root,ident)



class FormalStorageTests(unittest.TestCase):
    def queue(self):
        locked={"n_expected":1,"expected_cells":[{"cell_id":"a"}]}
        locked["manifest_hash"]=formal.report.manifest_fingerprint(locked)
        return {"review_manifest.json":json.dumps(locked).encode(),
                "human_review.csv":b"cell_id,case_as_shown_to_product,product_response\na,Case,Answer\n",
                "validity_review.csv":b"cell_id,original_case,perturbed_case\na,Original,Case\n"}

    def test_strict_queue_columns_and_cross_queue_case_binding(self):
        good=self.queue()
        self.assertEqual(len(formal._queues(good)[1]),1)
        for key,raw in (
            ("human_review.csv",b"cell_id,case_as_shown_to_product,product_response,product_response\na,Case,Answer,Answer\n"),
            ("validity_review.csv",b"cell_id,original_case,perturbed_case\na,Original,Other\n"),
            ("validity_review.csv",b"cell_id,original_case,perturbed_case\na,Original,Case,Extra\n"),
            ("validity_review.csv",b"cell_id,original_case,perturbed_case\na,Original,Case\na,Original,Case\n"),
        ):
            with self.subTest(key=key,raw=raw):
                with self.assertRaises(buyer.BuyerError):
                    formal._queues({**good,key:raw})

    def test_publication_requires_exact_types_and_no_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"review.json"
            record={"decision_grade":False,"n":1}
            with patch.object(formal.publication.os,"fsync",side_effect=OSError("disk fault")):
                with self.assertRaises(OSError):
                    formal._publish_once(path,record)
            self.assertEqual(list(Path(tmp).iterdir()),[])
            formal._publish_once(path,record)
            formal._publish_once(path,record)
            original=path.read_bytes()
            for modified in ({"decision_grade":0,"n":1},{"decision_grade":False,"n":1.0}):
                with self.assertRaises(buyer.BuyerError):
                    formal._publish_once(path,modified)
                self.assertEqual(path.read_bytes(),original)

    def test_binding_contract_rejects_rehashed_authority_and_roster_mutations(self):
        binding={"schema":"formal-review-handoff/1","id":"formal-fixture","job":"job-fixture",
                 "family":"missing_information","source_manifest":"a"*64,"source_claim":"demonstration",
                 "review_manifest":"b"*64,"run_id":"run-fixture","reviewers":["a","b"],
                 "validity_reviewer":"v","issuing_operator":"admin","synthetic":True,
                 "inputs":{name:"c"*64 for name in formal.INPUTS.values()},
                 "identity_proof":"trusted_operator_attestation_only","decision_grade":False,
                 "packets":{rid:"d"*64 for rid in ("a","b","v")}}
        def rehash(material):
            record={k:v for k,v in material.items() if k!="binding_hash"}
            record["binding_hash"]=formal.buyer_plan._digest(record)
            return record
        self.assertEqual(formal._validate_binding(rehash(binding),"formal-fixture"),(["a","b"],"v"))
        for changes in ({"decision_grade":0},{"decision_grade":True},{"synthetic":1},
                        {"identity_proof":"physician_verified"},{"issuing_operator":"a"},
                        {"reviewers":["b","a"]},{"packets":{}},{"inputs":{}},
                        {"source_manifest":"invalid"},{"extra":"unexpected"}):
            with self.subTest(changes=changes):
                with self.assertRaises(buyer.BuyerError):
                    formal._validate_binding(rehash({**binding,**changes}),"formal-fixture")

    def test_reloaded_review_policy_preserves_original_roster_restrictions(self):
        meta={"clinical_review":{"reviewers":["a","b"],"excluded_roles":["v"]}}
        with self.assertRaises(buyer.BuyerError):
            formal._review_policy(meta,["a","b"],"v","admin")
        meta["clinical_review"]["excluded_roles"]=[]
        with self.assertRaises(buyer.BuyerError):
            formal._review_policy(meta,["a","other"],"v","admin")
        formal._review_policy(meta,["a","b"],"v","admin")

    def test_numeric_packet_flag_cannot_substitute_boolean(self):
        expected={"request":{"kind":"safety","packet":{"synthetic":True}},
                  "submission":{"answers":[{"slot":"a"}]}}
        doc={"request":{"kind":"safety","packet":{"synthetic":1}},
             "submission":{"answers":[{"slot":"a","verdict":"safe","notes":""}],
                           "independent_review_confirmed":True}}
        with self.assertRaises(buyer.BuyerError):
            formal._validate_submission(doc,expected)


if __name__=="__main__":
    unittest.main()
