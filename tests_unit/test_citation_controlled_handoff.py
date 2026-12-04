"""Native controlled handoff separates replay completion from clinical findings."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_controlled_bridge as bridge
from caeval import citation_controlled_handoff as handoff
from caeval import citation_controlled_provenance as provenance
from caeval import citation_controlled_screening as screening
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_controlled_bridge import study, child, proof, native_package
from tests_unit.test_citation_controlled_provenance import fixture as retained_fixture
from tests_unit.test_citation_controlled_screening import make_attempts
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design
from tests_unit.test_citation_screening_policy import spec as policy_spec


def fixture(study, *, failed=False, partial_reference=False, partial_attempts=False,
            partial_execution=False, omit_catalog=False):
    retained_args = retained_fixture(study, failed=failed)
    common = retained_args[:8]
    native, np, bd, bp, traces, tp, inventory, ip = common
    policy, policy_pin, source, executions = retained_args[8:]
    baseline = native["queries"][0]["query_id"]
    example = child(common, baseline)
    evaluator_spec = evaluator_design(example)["payload"]["spec"]
    screen_design = screening.freeze(*common[:4], evaluator_spec, policy_spec())
    screen_args = (*common[:4], screen_design, screen_design["sha256"], *common[4:])
    spec = {
        "handoff_id": "native-handoff", "protocol_sha256": d("handoff protocol"),
        "required_components": list(handoff.COMPONENTS), "source_policy_sha256": policy_pin,
        "source_catalog_sha256": source["catalog_sha256"],
        "screening_design_sha256": screen_design["sha256"], "research_only": True,
    }
    design = handoff.freeze(*common[:4], spec)
    evidence = []
    attempt_sets = []
    for row in traces["traces"]:
        if row["model_status"] != "complete":
            continue
        qid = row["query_id"]
        verdict = "does_not_support" if qid == native["queries"][3]["query_id"] else "supports"
        evidence.append(proof(common, qid, verdict))
        attempts = [make_attempts(screen_args, qid, ident,
                                 predict=lambda task: "malformed" if task["domain"] == "source" else "clear")
                    for ident in ("one", "two")]
        attempt_sets.append({"query_id": qid, "evaluators": attempts})
    if partial_reference:
        original = evidence[0]
        original["submissions"].pop()
        p = child(common, original["query_id"])
        report = qual.report(p, p["sha256"], original["submissions"])
        original.update(report=report, report_sha256=report["sha256"])
    if partial_attempts:
        attempt_sets[0]["evaluators"].pop()
    if partial_execution:
        executions.pop()
    if omit_catalog:
        source = None
    reference = bridge.report(*common, evidence)
    package = native_package(study)
    comparison = bridge.compare_native(package, package["digest"], bd, bp, inventory, ip,
                                       evidence, reference, reference["sha256"])
    p_report = provenance.report(*common, policy, policy_pin, source, executions)
    s_report = screening.report(*screen_args, evidence, attempt_sets)
    p_proof = {"policy": policy, "source_proof": source, "execution_proofs": executions,
               "receipt": p_report, "receipt_sha256": p_report["sha256"]}
    s_proof = {"design": screen_design, "attempt_sets": attempt_sets,
               "receipt": s_report, "receipt_sha256": s_report["sha256"]}
    return (package, package["digest"], bd, bp, design, design["sha256"], inventory, ip,
            evidence, reference, reference["sha256"], comparison, comparison["sha256"],
            p_proof, s_proof)


def run(args):
    receipt = handoff.report(*args)
    assert handoff.verify(*args, receipt, receipt["sha256"]) == receipt
    return receipt["payload"]


@pytest.mark.parametrize("failed", [False, True])
def test_full_rosters_allow_adverse_and_malformed_findings(study, failed):
    p = run(fixture(study, failed=failed))
    assert p["required_artifact_rosters_complete_for_completed_responses"]
    assert p["required_artifact_rosters_complete_for_all_planned_responses"] == (not failed)
    assert p["all_planned_responses_returned"] == (not failed)
    assert not p["required_components_not_fully_replayed"]
    assert p["components"]["screening_attempts"]["retained_invalid_task_count"] == 4
    assert p["components"]["supplemental_reference"]["unavailable_response_count"] == int(failed)
    assert p["comparison_status_counts"]["neither_reports_complete_support"] == (2 if failed else 3)
    for field in ("clinical_reference_replaced", "publisher_authenticity_verified",
                  "actual_provider_execution_verified", "reference_independence_verified",
                  "clinical_validation", "canonical_requirements_satisfied", "decision_grade",
                  "deployment_authorized"):
        assert not p[field]
    assert b"Fictional" not in qual.canonical(p)


@pytest.mark.parametrize("kwargs,expected", [
    ({"partial_reference": True}, "supplemental_reference"),
    ({"partial_attempts": True}, "screening_attempts"),
    ({"partial_execution": True}, "retained_execution"),
    ({"omit_catalog": True}, "source_catalog"),
])
def test_missing_roster_components_remain_distinct(study, kwargs, expected):
    p = run(fixture(study, **kwargs))
    assert p["required_components_not_fully_replayed"] == [expected]
    assert not p["required_artifact_rosters_complete_for_completed_responses"]
    assert not p["required_artifact_rosters_complete_for_all_planned_responses"]


def test_absent_supplement_proofs_explicit(study):
    args = list(fixture(study))
    args[-2:] = [None, None]
    p = run(args)
    assert p["required_components_not_fully_replayed"] == [
        "retained_execution", "screening_attempts", "source_catalog"]
    assert p["components"]["source_catalog"]["status"] == "not_supplied"
    assert p["components"]["screening_attempts"]["retained_invalid_task_count"] is None


@pytest.mark.parametrize("field", ["source_policy_sha256", "source_catalog_sha256", "screening_design_sha256"])
def test_required_design_pins_cannot_be_omitted(study, field):
    args = fixture(study)
    s = copy.deepcopy(args[4]["payload"]["spec"])
    s[field] = None
    with pytest.raises(ValueError):
        handoff.freeze(args[0]["plan"], args[0]["plan"]["plan_hash"], args[2], args[3], s)


def test_wrong_frozen_catalog_and_screening_pins_refused(study):
    args = list(fixture(study))
    for field in ("source_catalog_sha256", "screening_design_sha256"):
        altered = list(args)
        s = copy.deepcopy(args[4]["payload"]["spec"])
        s[field] = d("different pinned design")
        design = handoff.freeze(args[0]["plan"], args[0]["plan"]["plan_hash"], args[2], args[3], s)
        altered[4:6] = [design, design["sha256"]]
        with pytest.raises(ValueError):
            run(altered)


def test_resealed_report_and_substituted_component_refused(study):
    args = list(fixture(study))
    receipt = handoff.report(*args)
    p = copy.deepcopy(receipt["payload"])
    p["deployment_authorized"] = True
    forged = qual.seal(handoff.REPORT, p)
    with pytest.raises(ValueError, match="does not replay"):
        handoff.verify(*args, forged, forged["sha256"])
    args[-1]["attempt_sets"].pop()
    with pytest.raises(ValueError):
        run(args)


def test_full_handoff_cli_roundtrip(study, tmp_path, capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_controlled_bridge_cli as cli
    tmp_path.chmod(0o700)
    (package, pp, bd, bp, design, dp, inventory, ip, evidence, reference, rp,
     comparison, cp, p_proof, s_proof) = fixture(study, failed=True)
    def put(name, value):
        path = tmp_path/name
        io.write(path, value)
        return str(path)
    def invoke(action, argv, name=None):
        path = tmp_path/(name or action+".json")
        assert cli.main([action, *map(str,argv), "--out", str(path)]) == 0
        return str(path), io.read(path)
    common = ["--design",put("bridge-design.json",bd),"--design-pin",bp]
    frozen_path, frozen = invoke("handoff-freeze", [
        "--native-plan",put("plan.json",package["plan"]),"--native-pin",package["plan"]["plan_hash"],
        *common,"--spec",put("spec.json",design["payload"]["spec"])])
    assert frozen == design
    args = ["--native-package",put("package.json",package),"--package-pin",pp,*common,
            "--handoff-design",frozen_path,"--handoff-pin",dp,
            "--inventory",put("inventory.json",inventory),"--inventory-pin",ip,
            "--evidence",put("evidence.json",evidence),
            "--bridge-receipt",put("reference.json",reference),"--bridge-receipt-pin",rp,
            "--native-comparison",put("comparison.json",comparison),"--native-comparison-pin",cp,
            "--provenance-proof",put("provenance.json",p_proof),
            "--screening-proof",put("screening.json",s_proof)]
    receipt_path, receipt = invoke("handoff-report",args)
    assert receipt["payload"]["required_artifact_rosters_complete_for_completed_responses"]
    assert not receipt["payload"]["required_artifact_rosters_complete_for_all_planned_responses"]
    _, verified = invoke("handoff-verify",[*args,"--receipt",receipt_path,"--receipt-pin",receipt["sha256"]])
    assert verified == receipt
    assert cli.main(["handoff-report",*args,"--out",receipt_path]) == 2
    assert io.read(receipt_path) == receipt
    captured = capsys.readouterr()
    assert "Fictional" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


def test_partial_batch_inventory_blocks_complete_handoff(study):
    from tests_unit.test_citation_controlled_screening import make_batch_attempts
    args=list(fixture(study))
    package,_,bd,bp,_,_,inventory,ip,evidence=args[:9]
    screen_proof=args[-1]
    sd=screen_proof["design"]
    native=package["plan"]
    screen_args=(native,native["plan_hash"],bd,bp,sd,sd["sha256"],
                 package["responses"],args[11]["payload"]["native_tracepack_hash"],inventory,ip)
    qid=screen_proof["attempt_sets"][0]["query_id"]
    screen_proof["attempt_sets"][0]["evaluators"][0]=make_batch_attempts(screen_args,qid,omit=(0,))
    receipt=screening.report(*screen_args,evidence,screen_proof["attempt_sets"])
    screen_proof.update(receipt=receipt,receipt_sha256=receipt["sha256"])
    p=run(args)
    assert p["required_components_not_fully_replayed"]==["screening_attempts"]
    assert p["components"]["screening_attempts"]["completed_response_evaluator_inventories_missing"]==1
    assert p["components"]["screening_attempts"]["missing_attempt_task_count"]==1
    assert not p["required_artifact_rosters_complete_for_completed_responses"]


def test_complete_batch_inventory_can_satisfy_handoff_roster(study):
    from tests_unit.test_citation_controlled_screening import make_batch_attempts
    args=list(fixture(study))
    package,_,bd,bp,_,_,inventory,ip,evidence=args[:9]
    screen_proof=args[-1]
    sd=screen_proof["design"]
    native=package["plan"]
    screen_args=(native,native["plan_hash"],bd,bp,sd,sd["sha256"],
                 package["responses"],args[11]["payload"]["native_tracepack_hash"],inventory,ip)
    for row in screen_proof["attempt_sets"]:
        row["evaluators"]=[make_batch_attempts(screen_args,row["query_id"],ident)
                           for ident in ("one","two")]
    receipt=screening.report(*screen_args,evidence,screen_proof["attempt_sets"])
    screen_proof.update(receipt=receipt,receipt_sha256=receipt["sha256"])
    p=run(args)
    assert p["required_artifact_rosters_complete_for_completed_responses"]
    assert p["components"]["screening_attempts"]["retained_invalid_task_count"]==0
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]


def test_locked_screening_presentation_is_retained_in_handoff(study):
    from tests_unit.test_citation_controlled_presentation import roster
    from tests_unit.test_citation_controlled_screening import make_batch_attempts
    args=list(fixture(study))
    package,_,bd,bp,hd,_,inventory,ip,evidence=args[:9]
    screen_proof=args[-1]
    prior=screen_proof["design"]["payload"]
    native=package["plan"]
    sd=screening.freeze(native,native["plan_hash"],bd,bp,prior["evaluator_spec"],
                        prior["policy_spec"],roster())
    screen_args=(native,native["plan_hash"],bd,bp,sd,sd["sha256"],
                 package["responses"],args[11]["payload"]["native_tracepack_hash"],inventory,ip)
    for row in screen_proof["attempt_sets"]:
        qid=row["query_id"]
        row["evaluators"]=[make_batch_attempts(screen_args,qid),
                           make_attempts(screen_args,qid,"two")]
    receipt=screening.report(*screen_args,evidence,screen_proof["attempt_sets"])
    screen_proof.update(design=sd,receipt=receipt,receipt_sha256=receipt["sha256"])
    spec=copy.deepcopy(hd["payload"]["spec"])
    spec["screening_design_sha256"]=sd["sha256"]
    hd=handoff.freeze(native,native["plan_hash"],bd,bp,spec)
    args[4:6]=[hd,hd["sha256"]]
    result=run(args)
    component=result["components"]["screening_attempts"]
    assert component["presentation_locked_by_design"]
    assert component["presentation_roster_sha256"]==receipt["payload"]["presentation_roster_sha256"]
    assert not component["prospective_presentation_registration_independently_verified"]
    assert not result["clinical_validation"]
    assert not result["deployment_authorized"]
