"""Native two-candidate synthetic lifecycle regression for issue #160 §13.

Exercise actual buyer plans, programme locks, FHIR and imaging source
associations, role-protected browser/API actions, monitor separation,
version reassessment, committee snapshot invalidation and restricted
exports in one disposable workspace. No live patient data, real
clinical reference, clinical approval, or full §13 acceptance is claimed.
"""
import copy
import unittest

from caeval import diagnostic_imaging as d
from caeval import institution_access as access
from caeval import institution_committee as committee
from caeval import institution_lifecycle_monitor as monitor
from caeval import lifecycle_monitor as monitor_core
from caeval import unified_assessment as unified
from caeval import unified_successor as successor
from caeval import version_reassessment as version
from tests_unit.test_unified_assessment import UnifiedAssessmentTests
from tests_unit.test_lifecycle_monitor import spec as monitor_spec
from tests_unit.test_lifecycle_monitor import report, incident, action


class TwoCandidateLifecycleTests(unittest.TestCase):
    # Reuse the actual synthetic institutional service fixture, without
    # inheriting its test methods or repeating an existing test suite.
    setUp = UnifiedAssessmentTests.setUp
    request = UnifiedAssessmentTests.request
    post = UnifiedAssessmentTests.post
    plan = UnifiedAssessmentTests.plan
    freeze = UnifiedAssessmentTests.freeze
    fhir_source = UnifiedAssessmentTests.fhir_source
    imaging_source = UnifiedAssessmentTests.imaging_source
    lock = UnifiedAssessmentTests.lock

    def programme(self, *, imaging=False):
        a = self.plan(vid="a", version="v1")
        b = self.plan(vid="b", version="v1")
        requirements = [
            {"id": "fhir-a", "kind": "fhir", "plan_id": a, "family": None},
            {"id": "fhir-b", "kind": "fhir", "plan_id": b, "family": None},
        ]
        if imaging:
            requirements.append(
                {"id": "imaging-a", "kind": "imaging", "plan_id": a, "family": None})
        ident = self.freeze({
            "programme_id": "two-candidate-programme", "plans": [a, b],
            "requirements": requirements,
        })
        return ident, a, b

    def coverage(self, ident):
        value = unified.status(self.root, self.actors["observer"], ident)
        self.assertFalse(value["canonical_requirements_satisfied"])
        self.assertFalse(value["decision_grade"])
        self.assertFalse(value["deployment_authorized"])
        rows = {r["requirement"]["id"]: r for r in value["requirements"]}
        self.assertEqual(len(rows), len(value["requirements"]))
        self.assertTrue(all(r["decision_grade"] is False for r in rows.values()))
        return value, rows

    def export_coverage(self, ident):
        admin = self.actors["admin"]
        preview = unified.export_preview(self.root, admin, ident)
        result = unified.export(self.root, admin, ident, preview["digest"], confirmed=True)
        self.assertEqual(result, preview)
        verification = unified.verify_export(result, preview["digest"])
        self.assertTrue(verification["expected_digest_matched"])
        self.assertFalse(verification["source_records_reverified"])
        self.assertFalse(result["decision_grade"])
        return result

    def create_monitor(self, programme, vendor):
        admin = self.actors["admin"]
        scope = monitor_spec(programme)
        scope.update(monitor_id="two-candidate-monitor-" + vendor, vendor_id=vendor)
        plan = monitor.preview(self.root, admin, scope)
        ident = monitor.freeze(self.root, admin, scope, plan["digest"], confirmed=True)
        self.assertEqual(ident, scope["monitor_id"])
        self.assertEqual(plan["target"]["version"], "v1")
        return ident, plan

    def test_incomplete_candidate_and_partial_imaging_stay_unqualified(self):
        admin, observer = self.actors["admin"], self.actors["observer"]
        ident, a, b = self.programme(imaging=True)
        initial, rows = self.coverage(ident)
        self.assertFalse(initial["all_planned_sources_available"])
        self.assertEqual({row["state"] for row in rows.values()}, {"unlinked"})
        self.assertEqual(rows["fhir-a"]["vendor_id"], "a")
        self.assertEqual(rows["fhir-b"]["vendor_id"], "b")

        fhir_a = self.fhir_source(a)
        # Another vendor's exact report must not be used, even if its
        # version string and requested evidence kind are identical.
        with self.assertRaises(access.AccessDenied):
            unified.link_preview(self.root, admin, ident, "fhir-b", fhir_a)
        self.lock(ident, "fhir-a", fhir_a)
        self.lock(ident, "imaging-a", self.imaging_source())
        partial, rows = self.coverage(ident)
        self.assertEqual(rows["fhir-a"]["state"], "source_available")
        self.assertEqual(rows["fhir-b"]["state"], "unlinked")
        self.assertIsNone(rows["fhir-b"]["locked_source"])
        self.assertEqual(rows["imaging-a"]["state"], "source_available")
        self.assertFalse(rows["imaging-a"]["locked_source"]["complete_roster"])
        self.assertEqual(rows["imaging-a"]["locked_source"]["scope"], "vendor_id_and_version_only")
        self.assertFalse(partial["all_planned_sources_available"])
        gap_plans = {row["plan_id"] for row in partial["programme"]["unplanned_canonical_suites"]}
        self.assertEqual(gap_plans, {a, b})

        # Actual browser boundary: an observer can read, a reviewer
        # cannot open procurement coverage, and an operator cannot
        # export the restricted evidence package.
        url = "/unified-assessment-detail?id=" + ident
        self.assertEqual(self.request("observer", url)["status"], "200 OK")
        self.assertEqual(self.request("doctor-a", url)["status"], "403 Forbidden")
        before = self.export_coverage(ident)
        fields = {"id": ident, "approval": before["digest"], "confirm": "yes"}
        self.assertEqual(self.post("operator", "/unified-assessment-export", fields)["status"], "403 Forbidden")
        snapshot = committee.freeze(self.root, admin)["snapshot_id"]
        self.assertTrue(committee.snapshot(self.root, observer, snapshot)["current"])

        fhir_b = self.fhir_source(b)
        with self.assertRaises(access.AccessDenied):
            unified.link_preview(self.root, admin, ident, "fhir-a", fhir_b)
        self.lock(ident, "fhir-b", fhir_b)
        complete, rows = self.coverage(ident)
        self.assertTrue(complete["all_planned_sources_available"])
        self.assertEqual({row["state"] for row in rows.values()}, {"source_available"})
        # The complete roster is still only source availability. A
        # partially sealed imaging study remains incomplete.
        self.assertFalse(rows["imaging-a"]["locked_source"]["complete_roster"])
        self.assertFalse(committee.snapshot(self.root, observer, snapshot)["current"])
        with self.assertRaises(access.AccessDenied):
            unified.export(self.root, admin, ident, before["digest"], confirmed=True)
        after = self.export_coverage(ident)
        self.assertNotEqual(before["digest"], after["digest"])
        self.assertFalse(before["coverage"]["all_planned_sources_available"])
        self.assertTrue(after["coverage"]["all_planned_sources_available"])
        self.assertFalse(after["coverage"]["canonical_requirements_satisfied"])
        with self.assertRaises(ValueError):
            unified.verify_export(after, before["digest"])

        # A newly recomputed outer digest must not hide an authority
        # escalation or transplant a candidate's coverage identity.
        for change in (
            lambda c: c.update(canonical_requirements_satisfied=True),
            lambda c: c.update(deployment_authorized=True),
            lambda c: c["requirements"][0].update(vendor_id="b"),
            lambda c: c["requirements"][0]["target"].update(version="v2"),
        ):
            forged = copy.deepcopy(after)
            change(forged["coverage"])
            forged["digest"] = d._digest({k: v for k, v in forged.items() if k != "digest"})
            with self.assertRaises(ValueError):
                unified.verify_export(forged, forged["digest"])

    def test_monitor_version_incident_and_explicit_retest_are_candidate_scoped(self):
        admin, operator, observer = (self.actors[k] for k in ("admin", "operator", "observer"))
        ident, a, b = self.programme()
        fhir_a, fhir_b = self.fhir_source(a), self.fhir_source(b)
        self.lock(ident, "fhir-a", fhir_a)
        self.lock(ident, "fhir-b", fhir_b)
        ma, pa = self.create_monitor(ident, "a")
        mb, pb = self.create_monitor(ident, "b")
        ra, rb = report(pa, n=2), report(pb, n=0)
        first_a = monitor.submit_report(self.root, operator, ma, ra, confirmed=True)
        first_b = monitor.submit_report(self.root, operator, mb, rb, confirmed=True)
        self.assertEqual(monitor.submit_report(self.root, operator, ma, ra, confirmed=True), first_a)
        self.assertEqual(monitor.submit_report(self.root, operator, mb, rb, confirmed=True), first_b)
        self.assertNotEqual(first_a, first_b)
        for monitor_id, cross_report in ((ma, rb), (mb, ra)):
            with self.assertRaises((ValueError, access.AccessDenied)):
                monitor.submit_report(self.root, operator, monitor_id, cross_report, confirmed=True)
        with self.assertRaises(access.AccessDenied):
            monitor.submit_report(self.root, observer, ma, report(pa, 1), confirmed=True)
        before_b = monitor.detail(self.root, admin, mb)
        self.assertEqual(len(before_b["records"]["report"]), 1)
        snapshot = committee.freeze(self.root, admin)["snapshot_id"]
        self.assertTrue(committee.snapshot(self.root, observer, snapshot)["current"])

        # This is a synthetic incident of observed version change; the
        # workflow does not claim that a real patient was harmed.
        change = incident(pa, changed=True)
        monitor.submit_incident(self.root, operator, ma, change, confirmed=True)
        state_a = monitor.detail(self.root, admin, ma)
        self.assertTrue(state_a["status"]["version_reassessment_required"])
        self.assertTrue(state_a["status"]["attention_required"])
        self.assertFalse(state_a["coverage"]["deployment_authorized"])
        self.assertFalse(committee.snapshot(self.root, observer, snapshot)["current"])
        self.assertEqual(monitor.detail(self.root, admin, mb), before_b)
        ack = action(pa, "version_change:fictional-incident", "acknowledge")
        with self.assertRaises(access.AccessDenied):
            monitor.record_action(self.root, operator, ma, ack, confirmed=True)
        monitor.record_action(self.root, admin, ma, ack, confirmed=True)
        self.assertTrue(monitor.detail(self.root, admin, ma)["status"]["version_reassessment_required"])
        with self.assertRaises(access.AccessDenied):
            monitor.submit_report(self.root, operator, ma, report(pa, 1), confirmed=True)
        # Historical idempotent retry is not a new acceptance.
        self.assertEqual(monitor.submit_report(self.root, operator, ma, ra, confirmed=True), first_a)
        monitor.submit_report(self.root, operator, mb, report(pb, 1, n=0), confirmed=True)
        self.assertEqual(len(monitor.detail(self.root, admin, mb)["records"]["report"]), 2)
        self.assertFalse(monitor.detail(self.root, admin, mb)["status"]["version_reassessment_required"])
        for monitor_id in (ma, mb):
            package = monitor.export_preview(self.root, admin, monitor_id)
            value = monitor.export(self.root, admin, monitor_id, package["digest"], confirmed=True)
            self.assertTrue(monitor_core.verify(value, package["digest"])["expected_digest_matched"])
            self.assertFalse(monitor_core.verify(value)["source_records_verified"])

        # Approve only the actual native version successor for candidate
        # a, leaving candidate b's plan identity unchanged. No historical
        # source link may be silently carried to either successor row.
        prepared = version.preview(self.root, admin, a, "v2")
        a2 = version.freeze(self.root, admin, a, "v2", prepared["digest"], confirmed=True)["successor_id"]
        mapping = {a: a2, b: b}
        target = "two-candidate-successor"
        prepared = successor.preview(self.root, admin, ident, target, mapping)
        self.assertFalse(prepared["lineage"]["prior_evidence_transferred"])
        self.assertFalse(prepared["lineage"]["performance_comparison_authorized"])
        successor.freeze(self.root, admin, ident, target, mapping,
                         prepared["lineage"]["digest"], confirmed=True)
        new, rows = self.coverage(target)
        self.assertFalse(new["all_planned_sources_available"])
        self.assertEqual(rows["fhir-a"]["target"]["version"], "v2")
        self.assertEqual(rows["fhir-b"]["target"]["version"], "v1")
        self.assertTrue(all(row["state"] == "unlinked" for row in rows.values()))
        self.assertTrue(all(row["locked_source"] is None for row in rows.values()))
        with self.assertRaises(access.AccessDenied):
            unified.link_preview(self.root, admin, target, "fhir-a", fhir_a)
        with self.assertRaises(access.AccessDenied):
            unified.link_preview(self.root, admin, target, "fhir-a", fhir_b)
        # Candidate b's still exact source is eligible only through an
        # explicit new association, not as evidence transferred by lineage.
        self.lock(target, "fhir-b", fhir_b)
        partial, rows = self.coverage(target)
        self.assertFalse(partial["all_planned_sources_available"])
        self.assertEqual(rows["fhir-a"]["state"], "unlinked")
        self.assertEqual(rows["fhir-b"]["state"], "source_available")
        fresh_a = self.fhir_source(a2)
        self.assertNotEqual(fresh_a, fhir_a)
        self.lock(target, "fhir-a", fresh_a)
        final, rows = self.coverage(target)
        self.assertTrue(final["all_planned_sources_available"])
        comparison = successor.compare(self.root, observer, target)
        self.assertFalse(comparison["performance_comparison_authorized"])
        self.assertFalse(comparison["decision_grade"])
        by_id = {row["requirement_id"]: row for row in comparison["requirements"]}
        self.assertEqual(by_id["fhir-a"]["baseline_version"], "v1")
        self.assertEqual(by_id["fhir-a"]["successor_version"], "v2")
        self.assertEqual(by_id["fhir-b"]["baseline_version"], "v1")
        self.assertEqual(by_id["fhir-b"]["successor_version"], "v1")
        self.assertNotEqual(by_id["fhir-a"]["baseline_source_digest"], by_id["fhir-a"]["successor_source_digest"])
        self.assertEqual(by_id["fhir-b"]["baseline_source_digest"], by_id["fhir-b"]["successor_source_digest"])
        self.assertEqual(self.request("observer", "/unified-assessment-compare?id=" + target)["status"], "200 OK")
        self.assertEqual(self.request("doctor-a", "/unified-assessment-compare?id=" + target)["status"], "403 Forbidden")
        self.export_coverage(target)

    def test_tampered_source_does_not_make_other_candidate_or_prior_export_authoritative(self):
        admin = self.actors["admin"]
        ident, a, b = self.programme()
        sa, sb = self.fhir_source(a), self.fhir_source(b)
        self.lock(ident, "fhir-a", sa)
        self.lock(ident, "fhir-b", sb)
        before = self.export_coverage(ident)
        self.assertTrue(before["coverage"]["all_planned_sources_available"])
        with access.db(self.root) as conn:
            conn.execute("UPDATE synthetic_fhir_reports SET payload='{}' WHERE id=?", (sa,))
        coverage, rows = self.coverage(ident)
        self.assertEqual(rows["fhir-a"]["state"], "source_unavailable")
        self.assertEqual(rows["fhir-b"]["state"], "source_available")
        self.assertFalse(coverage["all_planned_sources_available"])
        # The prior export still matches its old exact digest, but the
        # verifier explicitly cannot re-read the changed private source.
        result = unified.verify_export(before, before["digest"])
        self.assertTrue(result["expected_digest_matched"])
        self.assertFalse(result["source_records_reverified"])
        with self.assertRaises(access.AccessDenied):
            unified.export(self.root, admin, ident, before["digest"], confirmed=True)
        after = self.export_coverage(ident)
        self.assertNotEqual(before["digest"], after["digest"])
        self.assertFalse(after["coverage"]["all_planned_sources_available"])
        with self.assertRaises(ValueError):
            unified.verify_export(after, before["digest"])


if __name__ == "__main__":
    unittest.main()
