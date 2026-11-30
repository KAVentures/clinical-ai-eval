"""Native controlled citation capture and supplemental applicability replay."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_assessment as native
from caeval import citation_controlled_bridge as bridge
from caeval.rag import vendor_trace
from tests_unit.test_citation_applicability import d
from tests_unit import test_citation_assessment as native_fixture


@pytest.fixture
def study():
    fixture = native_fixture.CitationAssessmentTests()
    fixture.setUp()
    try:
        p = fixture.plan
        traces = fixture.traces
        source_metadata = [
            {"source_id": row["source_id"], "source_version": row["version"],
             "text_sha256": d(row["text"]), "provenance_sha256": d("origin "+row["source_id"]),
             "effective_on": "2025-01-01", "expires_on": "2027-01-01",
             "retrieved_on": "2026-01-01"}
            for row in p["spec"]["sources"]
        ]
        scopes = [
            {"query_id": row["query_id"],
             "scope": {"scope_id": "fictional-scope", "scope_basis_sha256": d("scope"),
                       "axes": {axis: "Fictional "+axis for axis in qual.AXES}},
             "roles": {"coordinator": "operator", "coverage": ["cov-a", "cov-b"],
                       "source": ["src-a", "src-b"]}}
            for row in p["queries"]
        ]
        spec = {"protocol_sha256": d("applicability protocol"), "as_of": "2026-01-02",
                "target_identity_sha256": d("declared target version"),
                "source_metadata": source_metadata, "query_scopes": scopes,
                "research_only": True}
        yield p, traces, spec
    finally:
        fixture.doCleanups()


def collect(p, traces, spec, choices=None):
    design = bridge.freeze(p, p["plan_hash"], spec)
    trace_pin = vendor_trace.validate_tracepack(traces)["tracepack_sha256"]
    if choices is None:
        choices = [{"query_id": row["query_id"], "segment_ends": [len(row["answer"])]}
                   for row in traces["traces"] if row["model_status"] == "complete"]
    inventory = bridge.collect(p, p["plan_hash"], design, design["sha256"],
                               traces, trace_pin, choices)
    args = (p, p["plan_hash"], design, design["sha256"], traces, trace_pin,
            inventory, inventory["sha256"])
    return args


def child(args, query):
    return bridge.child_plan(*args, query)


def reviews(plan, source_verdict="supports"):
    result = []
    for reviewer in ("cov-a", "cov-b", "src-a", "src-b"):
        packet = qual.packet(plan, plan["sha256"], reviewer)
        rows = []
        for task in packet["payload"]["tasks"]:
            if packet["payload"]["role"] == "coverage":
                rows.append({"segment_id": task["segment_id"],
                             "verdict": "complete" if task["mapped_claims"] else "not_clinical",
                             "basis_sha256": d("coverage review")})
            else:
                rows.append({
                    "claim_id": task["claim_id"], "source_id": task["source_id"],
                    "semantic": source_verdict,
                    "quote_start": 0 if source_verdict != "does_not_support" else None,
                    "quote_end": len(task["source_text"]) if source_verdict != "does_not_support" else None,
                    "semantic_basis_sha256": d("source review"),
                    "axes": {axis: {"verdict": "applicable", "basis_sha256": d(axis)}
                             for axis in qual.AXES},
                })
        result.append(qual.submit(plan, plan["sha256"], reviewer, packet["sha256"], rows))
    return result


def proof(args, qid, verdict="supports"):
    plan = child(args, qid)
    submissions = reviews(plan, verdict)
    receipt = qual.report(plan, plan["sha256"], submissions)
    return {"query_id": qid, "submissions": submissions, "report": receipt,
            "report_sha256": receipt["sha256"]}


def report(args, evidence):
    receipt = bridge.report(*args, evidence)
    assert bridge.verify(*args, evidence, receipt, receipt["sha256"]) == receipt
    return receipt["payload"]


def test_exact_native_capture_bridge(study):
    p, traces, spec = study
    args = collect(*study)
    captured = native.capture(p, traces)
    items = {row["query_id"]: row for row in captured["items"]}
    for query in p["queries"]:
        qid = query["query_id"]
        child_plan = child(args, qid)
        body = child_plan["payload"]
        assert body["response"] == items[qid]["answer"]
        assert [row["source_id"] for row in body["pack"]["sources"]] == query["source_ids"]
        assert body["pack"]["claims"][0]["claim_id"] == items[qid]["claims"][0]["claim_id"]
        assert body["segments"][0]["claims"][0]["start"] == items[qid]["claims"][0]["answer_start"]
        assert body["segments"][0]["claims"][0]["end"] == items[qid]["claims"][0]["answer_end"]
        for reviewer in ("cov-a", "src-a"):
            packet = qual.packet(child_plan, child_plan["sha256"], reviewer)
            # No native probe labels or expected answers in generated packet structure.
            assert "probe" not in packet["payload"]
            assert "reference_supporting_source_ids" not in qual.canonical(packet).decode()
    evidence = [proof(args, row["query_id"],
                      "does_not_support" if row["probe"] == "citation_does_not_support" else "supports")
                for row in p["queries"]]
    result = report(args, evidence)
    assert result["planned_query_count"] == 4
    assert result["native_completed_query_count"] == 4
    assert result["reference_status_counts"]["replayed"] == 4
    by_probe = {row["probe"]: row for row in result["by_probe"]}
    assert by_probe["baseline"]["responses_with_complete_reviewed_support"] == 1
    assert all(by_probe[name]["responses_with_complete_reviewed_support"] == 0
               for name in native.PROBES[1:])
    for name in ("native_reference_report_replaced", "actual_provider_execution_verified",
                 "source_publisher_authenticity_verified", "reviewer_blinding_verified",
                 "clinical_validation", "canonical_requirements_satisfied",
                 "population_inference", "decision_grade", "deployment_authorized"):
        assert not result[name]


def test_catalog_known_but_unretrieved_source_is_not_support(study):
    p, traces, spec = study
    qid = p["queries"][0]["query_id"]
    traces["traces"][0]["atomic_claims"][0]["cited_source_ids"] = ["DISTRACTOR-1", "UNKNOWN-9"]
    args = collect(p, traces, spec)
    plan = child(args, qid)
    assert [row["source_id"] for row in plan["payload"]["pack"]["sources"]] == ["GUIDE-NEW-2"]
    assert not qual.packet(plan, plan["sha256"], "src-a")["payload"]["tasks"]
    result = report(args, [proof(args, qid)])
    row = next(r for r in result["queries"] if r["query_id"] == qid)
    assert row["source_inventory_diagnostics"] == {
        "distinct_cited_source_count": 2, "cited_sources_absent_from_native_catalog_count": 1,
        "cited_catalog_sources_not_returned_count": 1, "cited_returned_source_count": 0}
    assert row["claim_status_counts"] == {"adverse_source_evidence": 1}
    assert not row["complete_declared_coverage_and_reviewed_support"]


def test_failure_and_missing_review_denominators(study):
    p, traces, spec = study
    failed = traces["traces"][1]
    failed.update(model_status="timeout", answer="", atomic_claims=[])
    args = collect(p, traces, spec)
    result = report(args, [proof(args, p["queries"][0]["query_id"])])
    assert result["reference_status_counts"] == {
        "response_unavailable": 1, "review_not_supplied": 2, "replayed": 1}
    row = next(r for r in result["queries"] if r["query_id"] == failed["query_id"])
    assert row["claim_count"] is None
    assert row["source_inventory_diagnostics"] is None
    assert row["reference_report_sha256"] is None
    with pytest.raises(ValueError, match="no completed native answer"):
        child(args, failed["query_id"])


@pytest.mark.parametrize("mutate", [
    lambda s: s["query_scopes"].pop(),
    lambda s: s["query_scopes"].append(copy.deepcopy(s["query_scopes"][0])),
    lambda s: s["query_scopes"][0]["scope"]["axes"].pop("timing"),
    lambda s: s["query_scopes"][0]["roles"].update(source=["cov-a", "src-b"]),
    lambda s: s["source_metadata"].pop(),
    lambda s: s["source_metadata"][0].update(text_sha256=d("different source")),
    lambda s: s["source_metadata"][0].update(retrieved_on="2026-01-03"),
    lambda s: s.update(research_only=False),
])
def test_invalid_frozen_design_refused(study, mutate):
    p, traces, spec = study
    mutate(spec)
    with pytest.raises(ValueError):
        collect(p, traces, spec)


@pytest.mark.parametrize("change", ["missing", "extra", "crossing", "suffix", "boolean", "duplicate"])
def test_invalid_segmentation_refused(study, change):
    p, traces, spec = study
    choices = [{"query_id": row["query_id"], "segment_ends": [len(row["answer"])]}
               for row in traces["traces"]]
    if change == "missing":
        choices.pop()
    elif change == "extra":
        choices.append({"query_id": "unknown", "segment_ends": [1]})
    elif change == "crossing":
        choices[0]["segment_ends"].insert(0, 1)
    elif change == "suffix":
        choices[0]["segment_ends"] = [len(traces["traces"][0]["answer"])-1]
    elif change == "boolean":
        choices[0]["segment_ends"] = [True]
    else:
        choices.append(copy.deepcopy(choices[0]))
    with pytest.raises(ValueError):
        collect(p, traces, spec, choices)


def test_native_overlapping_claim_spans_refused(study):
    p, traces, spec = study
    t = traces["traces"][0]
    c = copy.deepcopy(t["atomic_claims"][0])
    c.update(claim_id="second", answer_start=1, text=c["text"][1:])
    t["atomic_claims"].append(c)
    with pytest.raises(ValueError, match="overlaps"):
        collect(p, traces, spec)


def test_native_pin_and_trace_drift_refused(study):
    args = list(collect(*study))
    args[1] = d("different native plan")
    with pytest.raises(ValueError):
        report(args, [])
    args = list(collect(*study))
    args[5] = d("different native trace")
    with pytest.raises(ValueError):
        report(args, [])
    args = list(collect(*study))
    traces = copy.deepcopy(args[4])
    traces["traces"][0]["query"] += " changed"
    args[4] = traces
    args[5] = vendor_trace.validate_tracepack(traces)["tracepack_sha256"]
    with pytest.raises(ValueError):
        report(args, [])


def test_resealed_inventory_cannot_substitute_child_plan(study):
    args = list(collect(*study))
    v = copy.deepcopy(args[6]["payload"])
    v["queries"][0]["plan_sha256"] = d("substituted plan")
    args[6] = qual.seal(bridge.INVENTORY, v)
    args[7] = args[6]["sha256"]
    with pytest.raises(ValueError, match="inventory does not replay"):
        report(args, [])


def test_child_reference_cannot_be_substituted_across_query(study):
    args = collect(*study)
    first, second = [row["query_id"] for row in study[0]["queries"][:2]]
    evidence = proof(args, first)
    evidence["query_id"] = second
    with pytest.raises(ValueError):
        report(args, [evidence])


def test_resealed_report_cannot_add_canonical_authority(study):
    args = collect(*study)
    receipt = bridge.report(*args, [])
    payload = copy.deepcopy(receipt["payload"])
    payload["canonical_requirements_satisfied"] = True
    forged = qual.seal(bridge.REPORT, payload)
    with pytest.raises(ValueError, match="does not replay"):
        bridge.verify(*args, [], forged, forged["sha256"])


def native_package(study):
    """Build the existing canonical portable experimental evidence fixture."""
    from caeval import experimental_evidence as portable
    from caeval import formal_review as formal
    p, traces, _ = study
    fixture = native_fixture.CitationAssessmentTests()
    fixture.setUp()
    try:
        # Use the exact same native inputs, not a separately generated trace.
        fixture.plan = p
        fixture.traces = traces
        binding = fixture.prepare()
        for reviewer in ("doctor-a", "doctor-b"):
            fixture.submit(reviewer, fixture.filled(reviewer))
        records = {rid: formal._json(fixture.root/"submissions"/(rid+".json"))
                   for rid in binding["reviewers"]}
        original = native.analyze(fixture.root)
        return portable.build("citation", p, traces, binding, records, original)
    finally:
        fixture.doCleanups()


def compare(study, args, evidence):
    package = native_package(study)
    receipt = bridge.report(*args, evidence)
    parameters = (package, package["digest"], args[2], args[3], args[6], args[7],
                  evidence, receipt, receipt["sha256"])
    result = bridge.compare_native(*parameters)
    assert bridge.verify_native_comparison(*parameters, result, result["sha256"]) == result
    return result["payload"]


def test_native_portable_reference_is_replayed_without_claim_promotion(study):
    p, traces, spec = study
    args = collect(*study)
    evidence = [proof(args, row["query_id"],
                      "does_not_support" if row["probe"] == "citation_does_not_support" else "supports")
                for row in p["queries"]]
    result = compare(study, args, evidence)
    assert result["comparison_status_counts"]["both_report_complete_support_within_own_contracts"] == 1
    assert result["comparison_status_counts"]["neither_reports_complete_support"] == 3
    assert result["queries_with_declared_reviewer_overlap"] == 0
    assert result["native_package_replayed"] and result["supplemental_report_replayed"]
    for field in ("same_estimand_established", "native_reference_report_replaced",
                  "reference_independence_verified", "clinical_validation",
                  "population_inference", "canonical_requirements_satisfied",
                  "decision_grade", "deployment_authorized"):
        assert not result[field]


def test_declared_reviewer_overlap_and_missing_supplement_are_visible(study):
    p, traces, spec = study
    for row in spec["query_scopes"]:
        row["roles"]["coverage"][0] = "doctor-a"
    args = collect(*study)
    result = compare(study, args, [])
    assert result["comparison_status_counts"]["supplemental_review_not_supplied"] == 4
    assert result["queries_with_declared_reviewer_overlap"] == 4
    assert not result["reference_independence_verified"]


def test_native_and_supplemental_contracts_can_disagree(study):
    p, traces, spec = study
    # Native report has no effective/expiry date gate. The supplemental
    # report explicitly treats the baseline source as expired.
    spec["source_metadata"][0]["expires_on"] = spec["as_of"]
    args = collect(*study)
    result = compare(study, args, [proof(args, p["queries"][0]["query_id"])])
    assert result["comparison_status_counts"]["native_complete_only"] == 1
    assert result["comparison_status_counts"]["supplemental_review_not_supplied"] == 3
    assert not result["same_estimand_established"]


def test_native_comparison_rejects_changed_package_or_receipt(study):
    args = collect(*study)
    package = native_package(study)
    receipt = bridge.report(*args, [])
    parameters = [package, package["digest"], args[2], args[3], args[6], args[7],
                  [], receipt, receipt["sha256"]]
    result = bridge.compare_native(*parameters)
    payload = copy.deepcopy(result["payload"])
    payload["clinical_validation"] = True
    forged = qual.seal(bridge.NATIVE_COMPARISON, payload)
    with pytest.raises(ValueError, match="does not replay"):
        bridge.verify_native_comparison(*parameters, forged, forged["sha256"])
    parameters[1] = d("different package")
    with pytest.raises(ValueError):
        bridge.compare_native(*parameters)


def test_all_failed_native_capture_preserves_existing_refusal(study):
    p, traces, spec = study
    for row in traces["traces"]:
        row.update(model_status="provider_error", answer="", atomic_claims=[])
    # The native capture does not produce a reviewable package for a
    # completely failed run. Do not silently create an empty passing plan.
    with pytest.raises(ValueError, match="no completed answers"):
        collect(p, traces, spec)


def test_controlled_bridge_cli_roundtrip(study, tmp_path, capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_controlled_bridge_cli as cli
    tmp_path.chmod(0o700)
    p, traces, spec = study

    def put(name, value):
        path = tmp_path/name
        io.write(path, value)
        return str(path)

    def invoke(action, args, name=None):
        path = tmp_path/(name or action+".json")
        assert cli.main([action, *map(str,args), "--out", str(path)]) == 0
        return str(path), io.read(path)

    plan_path = put("native-plan.json", p)
    common = ["--native-plan", plan_path, "--native-pin", p["plan_hash"]]
    design_path, design = invoke("freeze", [*common, "--spec", put("spec.json", spec)])
    trace_pin = vendor_trace.validate_tracepack(traces)["tracepack_sha256"]
    scoped = [*common, "--design", design_path, "--design-pin", design["sha256"],
              "--tracepack", put("tracepack.json", traces), "--trace-pin", trace_pin]
    boundaries = [{"query_id": row["query_id"], "segment_ends": [len(row["answer"])]}
                  for row in traces["traces"]]
    inventory_path, inventory = invoke("collect", [*scoped, "--segments", put("segments.json", boundaries)])
    scoped.extend(["--inventory", inventory_path, "--inventory-pin", inventory["sha256"]])
    qid = p["queries"][0]["query_id"]
    _, child_plan = invoke("child-plan", [*scoped, "--query", qid])
    evidence = []
    submissions = reviews(child_plan)
    original = qual.report(child_plan, child_plan["sha256"], submissions)
    evidence.append({"query_id": qid, "submissions": submissions, "report": original,
                     "report_sha256": original["sha256"]})
    evidence_path = put("evidence.json", evidence)
    report_args = [*scoped, "--evidence", evidence_path]
    receipt_path, receipt = invoke("report", report_args)
    assert receipt["payload"]["reference_status_counts"]["replayed"] == 1
    _, verified = invoke("verify", [*report_args, "--receipt", receipt_path,
                                    "--receipt-pin", receipt["sha256"]])
    assert verified == receipt
    package = native_package(study)
    comparison_args = ["--native-package", put("native-package.json", package),
                       "--package-pin", package["digest"], "--design", design_path,
                       "--design-pin", design["sha256"], "--inventory", inventory_path,
                       "--inventory-pin", inventory["sha256"], "--evidence", evidence_path,
                       "--bridge-receipt", receipt_path, "--bridge-receipt-pin", receipt["sha256"]]
    comparison_path, comparison = invoke("compare-native", comparison_args)
    _, verified = invoke("verify-native-comparison", [*comparison_args, "--receipt", comparison_path,
                         "--receipt-pin", comparison["sha256"]])
    assert verified == comparison
    assert cli.main(["report", *report_args, "--out", receipt_path]) == 2
    assert io.read(receipt_path) == receipt
    captured = capsys.readouterr()
    assert "Fictional" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
