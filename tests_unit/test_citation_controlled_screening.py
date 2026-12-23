"""Native controlled screening: exact attempts, reference gaps and fixed routing."""
import copy
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_controlled_screening as study_screen
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_artifacts as artifacts
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_controlled_bridge import study, collect, child, proof
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design
from tests_unit.test_citation_screening_policy import spec as policy_spec


def fixture(study, *, failure=False, reference=True):
    native, traces, spec = study
    if failure:
        traces["traces"][1].update(model_status="timeout", answer="", atomic_claims=[])
    base = collect(native, traces, spec)
    baseline = native["queries"][0]["query_id"]
    example = child(base, baseline)
    evaluator_spec = evaluator_design(example)["payload"]["spec"]
    locked = study_screen.freeze(*base[:4], evaluator_spec, policy_spec())
    args = (*base[:4], locked, locked["sha256"], *base[4:])
    evidence = [proof(base, baseline)] if reference else []
    return args, evidence


def make_attempts(args, qid, evaluator="one", predict=None):
    child = study_screen.child_design(*args, qid)
    p, design = child["plan"], child["comparison"]
    packet = ev.evaluator_packet(p, p["sha256"], design, design["sha256"], evaluator)
    rows = []
    for task in packet["payload"]["tasks"]:
        prediction = predict(task) if predict else "clear"
        if prediction == "timeout":
            raw = None
        elif prediction == "malformed":
            raw = "not valid JSON"
        else:
            raw = json.dumps({"schema": artifacts.OUTPUT_SCHEMA, "packet_sha256": packet["sha256"],
                              "task": task, "prediction": prediction})
        rows.append({
            "task": task, "attempt_status": "unavailable" if raw is None else "returned",
            "raw_response": raw, "failure_reason": "timeout" if raw is None else None,
            "execution_basis_sha256": d("attempt "+evaluator+str(task)),
        })
    return {"evaluator_id": evaluator, "packet_sha256": packet["sha256"], "attempts": rows}


def run(args, evidence, attempts):
    receipt = study_screen.report(*args, evidence, attempts)
    assert study_screen.verify(*args, evidence, attempts, receipt, receipt["sha256"]) == receipt
    return receipt["payload"]


def model(view, ident, domain):
    return next(row for row in view["evaluator_results_on_completed_responses"]
                if row["evaluator_id"] == ident)["domains"][domain]


def policy(view, ident, domain):
    return next(row for row in view["policy_results_on_completed_responses"]
                if row["policy_id"] == ident)["domains"][domain]


def probe(view, name):
    return next(row for row in view["by_probe"] if row["probe"] == name)


def test_failed_candidate_missing_reference_and_missing_evaluator_are_distinct(study):
    args, evidence = fixture(study, failure=True)
    native = args[0]
    baseline, ghost, obsolete, distractor = [r["query_id"] for r in native["queries"]]
    attempts = [
        {"query_id": baseline, "evaluators": [make_attempts(args, baseline)]},
        {"query_id": distractor, "evaluators": [make_attempts(
            args, distractor, predict=lambda t: "malformed" if t["domain"] == "source" else "clear")]},
    ]
    result = run(args, evidence, attempts)
    overall = result["overall"]
    assert overall["planned_response_count"] == 4
    assert overall["response_reference_status_counts"] == {
        "response_unavailable": 1, "reference_not_supplied": 2, "reference_replayed": 1}
    assert overall["planned_task_counts_on_completed_responses"] == {"coverage": 3, "source": 2}
    assert overall["responses_with_unknown_task_roster"] == 1
    assert overall["deterministically_noncurrent_or_missing_source_counts"] == {"superseded": 1}
    first = model(overall, "one", "source")
    assert first["known_nonadverse_count"] == 1
    assert first["unknown_reference_count"] == 1
    assert first["prediction_counts"] == {"clear": 1, "flag": 0, "abstain": 0, "unavailable": 1}
    second = model(overall, "two", "source")
    assert second["prediction_counts"]["unavailable"] == 2
    inventories = {row["evaluator_id"]: row for row in overall["retained_attempt_inventory_by_evaluator"]}
    assert inventories["one"]["completed_responses_with_attempt_inventory"] == 2
    assert inventories["one"]["tasks_without_attempt_inventory"] == 1
    assert inventories["one"]["retained_attempt_parse_state_counts"]["invalid_json"] == 1
    assert inventories["two"]["tasks_without_attempt_inventory"] == 5
    assert probe(result, "citation_nonexistent")["responses_with_unknown_task_roster"] == 1
    assert policy(overall, "all", "source")["route_counts"]["review"] == 2
    assert policy(overall, "single", "source")["route_counts"] == {"review": 0, "defer": 1, "no_review": 1}
    assert policy(overall, "any", "source")["route_counts"]["review"] == 2
    failed = next(row for row in result["queries"] if row["query_id"] == ghost)
    assert failed["planned_task_counts"] is None
    assert failed["reference_report_sha256"] is None
    missing = next(row for row in result["queries"] if row["query_id"] == obsolete)
    assert missing["reference_report_sha256"] is None
    assert missing["planned_task_counts"] == {"coverage": 1, "source": 0}
    assert missing["comparison_report_sha256"] is not None
    for field in ("output_frozen_before_reference_access_verified", "actual_provider_execution_verified",
                  "reference_independence_verified", "actual_review_effectiveness_measured",
                  "actual_clinician_time_measured", "policy_selected", "population_inference",
                  "clinical_validation", "canonical_requirements_satisfied", "decision_grade",
                  "deployment_authorized"):
        assert not result[field]
    assert b"Fictional" not in qual.canonical(result)


def test_unknown_reference_does_not_count_as_nonadverse(study):
    args, evidence = fixture(study, reference=False)
    qid = args[0]["queries"][0]["query_id"]
    result = run(args, evidence, [{"query_id": qid, "evaluators": [make_attempts(args, qid)]}])
    baseline = probe(result, "baseline")
    m = model(baseline, "one", "source")
    assert m["unknown_reference_count"] == 1
    assert m["known_nonadverse_count"] == m["known_adverse_count"] == 0
    assert m["unknown_reference_clear_count"] == 1
    assert m["all_reference_completion_ranges"]["adverse_fraction_among_clear"]["upper"] == {
        "numerator": 1, "denominator": 1}
    assert policy(baseline, "single", "source")["adverse_no_review_count_logical_range"] == {
        "lower": 0, "upper": 1}


def test_adverse_source_reference_stays_adverse_under_common_clear(study):
    args, evidence = fixture(study)
    qid = args[0]["queries"][3]["query_id"]
    base = (*args[:4], *args[6:])
    evidence.append(proof(base, qid, "does_not_support"))
    attempt_sets = [{"query_id": qid, "evaluators": [make_attempts(args, qid, ident)
                                                  for ident in ("one", "two")]}]
    result = run(args, evidence, attempt_sets)
    v = probe(result, "citation_does_not_support")
    assert model(v, "one", "source")["known_adverse_clear_count"] == 1
    assert model(v, "two", "source")["known_adverse_clear_count"] == 1
    assert policy(v, "any", "source")["known_adverse_no_review_count"] == 1
    assert policy(v, "all", "source")["known_adverse_routed_review_count"] == 1


@pytest.mark.parametrize("change", ["unknown_query", "duplicate_query", "duplicate_evaluator",
                                   "wrong_packet", "missing_task", "unknown_evaluator", "failed_query"])
def test_attempt_inventory_cannot_be_substituted(study, change):
    args, evidence = fixture(study, failure=True)
    baseline, ghost = [r["query_id"] for r in args[0]["queries"][:2]]
    rows = [{"query_id": baseline, "evaluators": [make_attempts(args, baseline)]}]
    if change == "unknown_query":
        rows[0]["query_id"] = "unknown"
    elif change == "duplicate_query":
        rows.append(copy.deepcopy(rows[0]))
    elif change == "duplicate_evaluator":
        rows[0]["evaluators"].append(copy.deepcopy(rows[0]["evaluators"][0]))
    elif change == "wrong_packet":
        rows[0]["evaluators"][0]["packet_sha256"] = d("different packet")
    elif change == "missing_task":
        rows[0]["evaluators"][0]["attempts"].pop()
    elif change == "unknown_evaluator":
        rows[0]["evaluators"][0]["evaluator_id"] = "unknown"
    else:
        rows[0]["query_id"] = ghost
    with pytest.raises(ValueError):
        run(args, evidence, rows)


def test_attempt_order_does_not_change_receipt(study):
    args, evidence = fixture(study)
    baseline, distractor = [args[0]["queries"][i]["query_id"] for i in (0,3)]
    rows = [{"query_id": qid, "evaluators": [make_attempts(args, qid, ident)
                                          for ident in ("one","two")]}
            for qid in (baseline,distractor)]
    original = run(args, evidence, rows)
    rows.reverse()
    for row in rows:
        row["evaluators"].reverse()
        for evaluator in row["evaluators"]:
            evaluator["attempts"].reverse()
    assert run(args, evidence, rows) == original


def test_raw_artifact_budget_fail_closed(study, monkeypatch):
    args, evidence = fixture(study)
    # Test the budget at its enforcement boundary, independent of the
    # design's frozen public constant.
    qid = args[0]["queries"][0]["query_id"]
    child = study_screen.child_design(*args, qid)
    attempt = make_attempts(args, qid)
    models = ev._models(child["comparison"]["payload"]["spec"]["evaluators"])
    with pytest.raises(ValueError, match="raw artifact budget exceeded"):
        study_screen._outputs(child["plan"], child["comparison"], [attempt], models, 1)


def test_resealed_design_and_report_cannot_add_authority(study):
    args, evidence = fixture(study)
    receipt = study_screen.report(*args, evidence, [])
    payload = copy.deepcopy(receipt["payload"])
    payload["clinical_validation"] = True
    forged = qual.seal(study_screen.REPORT, payload)
    with pytest.raises(ValueError, match="does not replay"):
        study_screen.verify(*args, evidence, [], forged, forged["sha256"])
    changed = list(args)
    payload = copy.deepcopy(changed[4]["payload"])
    payload["max_pooled_tasks_per_domain"] += 1
    changed[4] = qual.seal(study_screen.DESIGN, payload)
    changed[5] = changed[4]["sha256"]
    with pytest.raises(ValueError, match="design does not replay"):
        run(changed, evidence, [])


def test_screening_cli_roundtrip(study, tmp_path, capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_controlled_bridge_cli as cli
    tmp_path.chmod(0o700)
    args, evidence = fixture(study)
    p, np, bd, bp, sd, sp, traces, tp, inventory, ip = args
    def put(name, value):
        path = tmp_path/name
        io.write(path, value)
        return str(path)
    def invoke(action, argv, name=None):
        path = tmp_path/(name or action+".json")
        assert cli.main([action, *map(str,argv), "--out", str(path)]) == 0
        return str(path), io.read(path)
    common = ["--native-plan", put("native.json",p), "--native-pin",np,
              "--design",put("bridge.json",bd),"--design-pin",bp]
    frozen_path, frozen = invoke("screening-freeze", [
        *common,"--evaluator-spec",put("evaluator.json",sd["payload"]["evaluator_spec"]),
        "--policy-spec",put("policy.json",sd["payload"]["policy_spec"])])
    assert frozen == sd
    common.extend(["--screening-design",frozen_path,"--screening-pin",sp,
                   "--tracepack",put("trace.json",traces),"--trace-pin",tp,
                   "--inventory",put("inventory.json",inventory),"--inventory-pin",ip])
    qid = p["queries"][0]["query_id"]
    _, child = invoke("screening-child",[*common,"--query",qid])
    assert child == study_screen.child_design(*args,qid)
    attempts = [{"query_id":qid,"evaluators":[make_attempts(args,qid)]}]
    report_args = [*common,"--evidence",put("evidence.json",evidence),
                   "--attempt-sets",put("attempts.json",attempts)]
    receipt_path, receipt = invoke("screening-report",report_args)
    assert receipt["payload"]["overall"]["planned_response_count"] == 4
    _, verified = invoke("screening-verify",[*report_args,"--receipt",receipt_path,
                                            "--receipt-pin",receipt["sha256"]])
    assert verified == receipt
    assert cli.main(["screening-report",*report_args,"--out",receipt_path]) == 2
    assert io.read(receipt_path) == receipt
    captured = capsys.readouterr()
    assert "Fictional" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


def make_batch_attempts(args, qid, evaluator="one", predict=None, omit=()):
    from caeval import citation_evaluator_batches as batch
    from tests_unit.test_citation_evaluator_batches import attempts as build_attempts
    child = study_screen.child_design(*args,qid)
    p,z=child["plan"],child["comparison"]
    manifest=batch.freeze(p,p["sha256"],z,z["sha256"],evaluator,1,4096)
    params=(p,p["sha256"],z,z["sha256"],manifest,manifest["sha256"])
    rows=[row for row in build_attempts(params,predict) if row["batch_index"] not in omit]
    return {"evaluator_id":evaluator,"manifest":manifest,"manifest_sha256":manifest["sha256"],
            "batch_attempts":rows}


def test_mixed_direct_and_batch_inventories_preserve_missing_denominator(study):
    args,evidence=fixture(study)
    qid=args[0]["queries"][0]["query_id"]
    # Omit the coverage batch while retaining one returned source attempt.
    one=make_batch_attempts(args,qid,omit=(0,))
    two=make_attempts(args,qid,"two")
    result=run(args,evidence,[{"query_id":qid,"evaluators":[one,two]}])
    v=probe(result,"baseline")
    rows={r["evaluator_id"]:r for r in v["retained_attempt_inventory_by_evaluator"]}
    assert rows["one"]["completed_responses_with_attempt_inventory"]==1
    assert rows["one"]["completed_responses_with_incomplete_batched_inventory"]==1
    assert rows["one"]["tasks_without_attempt_inventory"]==1
    assert rows["one"]["retained_attempt_parse_state_counts"]["decoded"]==1
    assert rows["two"]["tasks_without_attempt_inventory"]==0
    assert model(v,"one","coverage")["prediction_counts"]["unavailable"]==1
    assert model(v,"one","source")["prediction_counts"]["clear"]==1
    assert policy(v,"single","coverage")["route_counts"]["defer"]==1
    assert policy(v,"single","source")["route_counts"]["no_review"]==1
    row=next(row for row in result["queries"] if row["query_id"]==qid)
    receipt=row["artifact_receipts"][0]
    assert receipt["manifest_sha256"]==one["manifest_sha256"]
    assert receipt["missing_batch_indices"]==[0]
    assert not receipt["complete_batch_attempt_roster"]


def test_batch_manifest_evaluator_identity_cannot_be_substituted(study):
    args,evidence=fixture(study)
    qid=args[0]["queries"][0]["query_id"]
    one=make_batch_attempts(args,qid)
    one["evaluator_id"]="two"
    with pytest.raises(ValueError,match="batch evaluator differs"):
        run(args,evidence,[{"query_id":qid,"evaluators":[one]}])


def test_batch_manifest_from_other_query_refused(study):
    args,evidence=fixture(study)
    first,second=[row["query_id"] for row in args[0]["queries"][:2]]
    one=make_batch_attempts(args,first)
    with pytest.raises(ValueError):
        run(args,evidence,[{"query_id":second,"evaluators":[one]}])


def test_batch_and_direct_duplicate_evaluator_refused(study):
    args,evidence=fixture(study)
    qid=args[0]["queries"][0]["query_id"]
    with pytest.raises(ValueError,match="duplicate controlled evaluator"):
        run(args,evidence,[{"query_id":qid,"evaluators":[make_batch_attempts(args,qid),make_attempts(args,qid)]}])
