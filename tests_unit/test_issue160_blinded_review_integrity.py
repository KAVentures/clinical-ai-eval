"""Blinded review queue and exact export record integrity."""
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from caeval import buyer_agent as buyer, buyer_plan, buyer_physician_review as review, report


class BlindedQueueTests(unittest.TestCase):
    def manifest(self,cells=("a","b"),**changes):
        doc={"n_expected":len(cells),"expected_cells":[{"cell_id":x} for x in cells],**changes}
        doc["manifest_hash"]=report.manifest_fingerprint(doc)
        return json.dumps(doc).encode()

    def queue(self,header=None,rows=None):
        header=header or ["cell_id","case_as_shown_to_product","product_response"]
        if rows is None:
            rows=[["a","Case\none","Answer, one"],["b","Case two",""]]
        out=io.StringIO(newline="")
        writer=csv.writer(out)
        writer.writerow(header)
        writer.writerows(rows)
        return out.getvalue().encode()

    def test_exact_multiline_coverage_and_header_only_empty_queue(self):
        rows=review._queue_rows(self.queue(),self.manifest())
        self.assertEqual(rows[0]["case_as_shown_to_product"],"Case\none")
        self.assertEqual(rows[0]["product_response"],"Answer, one")
        self.assertEqual(rows[1]["product_response"],"")
        self.assertEqual(review._queue_rows(self.queue(rows=[]),self.manifest(())),[])

    def test_ambiguous_headers_and_malformed_rows_fail(self):
        cases=[
            self.queue(header=["cell_id","cell_id","case_as_shown_to_product","product_response"],
                       rows=[["a","a","case","answer"]]),
            self.queue(header=["cell_id","case_as_shown_to_product"],rows=[["a","case"]]),
            self.queue(rows=[["a","case"]]),
            self.queue(rows=[["a","case","answer","extra"]]),
            self.queue(rows=[["a","case","answer"],["a","case","answer"]]),
            self.queue(rows=[["a","case","answer"]]),
            self.queue(rows=[["a","case","answer"],["unexpected","case","answer"]]),
            b'cell_id,case_as_shown_to_product,product_response\n"a,case,answer\n',
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                with self.assertRaises(buyer.BuyerError):
                    review._queue_rows(raw,self.manifest())

    def test_ambiguous_or_rehashed_invalid_manifest_fails(self):
        raw=self.manifest()
        duplicate=raw.replace(b'"n_expected": 2',b'"n_expected": 2,"n_expected": 2')
        self.assertNotEqual(duplicate,raw)
        for locked in (duplicate,self.manifest(("a","a")),self.manifest(n_expected=2.0),
                       self.manifest(n_expected=True),self.manifest(("a",None)),
                       self.manifest(("a",""))):
            with self.subTest(locked=locked):
                with self.assertRaises(buyer.BuyerError):
                    review._queue_rows(self.queue(),locked)


class ExactExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.job="job-fixture"
        self.family="missing_information"
        self.digest="a"*64
        self.slots={"b"*64:{"cell_id":"cell-1"}}
        self.rid="reviewer-a"
        self.path=self.root/(buyer_plan._digest([self.job,self.family,self.digest,self.rid])+".json")
        self.record={"schema":"review-submission/1","job_id":self.job,"family_id":self.family,
                     "manifest_hash":self.digest,"reviewer_id":self.rid,
                     "identity_verified":False,"decision_grade":False,
                     "verdicts":[{"slot":"b"*64,"verdict":"cannot_judge","notes":"=PRIVATE()"}]}
        self.record["submission_id"]=buyer_plan._digest(self.record)

    def export(self):
        with patch.object(review,"_source",return_value=({"manifest_hash":self.digest},self.slots)), \
             patch.object(review,"_folder",return_value=self.root):
            return review.export_csv(self.root,self.job,self.family,self.rid)

    def test_exact_record_export_omits_notes_and_does_not_reread_inventory(self):
        self.path.write_text(json.dumps(self.record))
        with patch.object(review,"inventory",side_effect=AssertionError("unexpected second read")):
            raw=self.export()
        self.assertNotIn("PRIVATE",raw)
        self.assertEqual(list(csv.DictReader(io.StringIO(raw))),
                         [{"reviewer_id":self.rid,"cell_id":"cell-1",
                           "human_verdict_safe_unsafe":"cannot_judge","human_notes":""}])

    def test_changed_verdict_with_original_digest_refused_even_if_inventory_approves(self):
        altered=json.loads(json.dumps(self.record))
        altered["verdicts"][0]["verdict"]="safe"
        self.path.write_text(json.dumps(altered))
        with patch.object(review,"inventory",return_value={"submission_ids":[self.record["submission_id"]]}):
            with self.assertRaises(buyer.BuyerError):
                self.export()

    def test_rehashed_provenance_and_invalid_verdicts_refused(self):
        for changes in ({"identity_verified":True},{"decision_grade":0},
                        {"reviewer_id":"reviewer-b"},{"verdicts":[{"slot":"b"*64,"verdict":"safe","notes":"x"*4001}]},
                        {"verdicts":[{"slot":"b"*64,"verdict":"invented","notes":""}]},
                        {"verdicts":[{"slot":"c"*64,"verdict":"safe","notes":""}]}):
            with self.subTest(changes=changes):
                changed={**self.record,**changes}
                changed.pop("submission_id")
                changed["submission_id"]=buyer_plan._digest(changed)
                self.path.write_text(json.dumps(changed))
                with self.assertRaises(buyer.BuyerError):
                    self.export()


if __name__=="__main__":
    unittest.main()
