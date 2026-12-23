"""Presentation locks prevent post-freeze switching between evaluator interfaces."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_controlled_screening as screening
from caeval import citation_evaluator_batches as batch
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_controlled_bridge import study
from tests_unit.test_citation_controlled_screening import (
    fixture, make_attempts, make_batch_attempts, run,
)
from tests_unit.test_citation_evaluator_batches import attempts as batch_attempts


def roster():
    return [
        {"evaluator_id":"one","mode":"batched","max_tasks":1,"max_bytes":4096,
         "presentation_basis_sha256":d("batched predeclared format")},
        {"evaluator_id":"two","mode":"full","max_tasks":None,"max_bytes":None,
         "presentation_basis_sha256":d("full predeclared format")},
    ]


def locked(study, failure=False, rows=None):
    args,evidence=fixture(study,failure=failure)
    spec=args[4]["payload"]
    design=screening.freeze(*args[:4],spec["evaluator_spec"],spec["policy_spec"],
                            roster() if rows is None else rows)
    return (*args[:4],design,design["sha256"],*args[6:]),evidence


def baseline(args):
    return args[0]["queries"][0]["query_id"]


def test_locked_presentation_commitments_match_exact_attempts(study):
    args,evidence=locked(study)
    qid=baseline(args)
    child=screening.child_design(*args,qid)
    presentation=child["presentation"]
    expected={row["evaluator_id"]:row for row in presentation["payload"]["expected_presentations"]}
    one=make_batch_attempts(args,qid)
    two=make_attempts(args,qid,"two")
    assert expected["one"]["manifest_sha256"]==one["manifest_sha256"]
    assert expected["one"]["planned_batch_count"]==len(one["manifest"]["payload"]["batches"])
    assert expected["two"]["packet_sha256"]==two["packet_sha256"]
    assert expected["two"]["manifest_sha256"] is None
    result=run(args,evidence,[{"query_id":qid,"evaluators":[one,two]}])
    assert result["presentation_locked_by_design"]
    assert not result["prospective_presentation_registration_independently_verified"]
    row=next(row for row in result["queries"] if row["query_id"]==qid)
    assert row["presentation_sha256"]==presentation["sha256"]
    assert row["expected_presentations"]==presentation["payload"]["expected_presentations"]
    assert not result["actual_provider_execution_verified"]
    assert not result["clinical_validation"]
    assert not result["deployment_authorized"]


def test_missing_attempts_still_have_expected_presentation(study):
    args,evidence=locked(study,failure=True)
    result=run(args,evidence,[])
    for row in result["queries"]:
        if row["native_status"]=="complete":
            assert row["presentation_sha256"] is not None
            assert len(row["expected_presentations"])==2
            assert row["artifact_receipts"]==[]
        else:
            assert row["presentation_sha256"] is None
            assert row["expected_presentations"] is None
    for model in result["overall"]["retained_attempt_inventory_by_evaluator"]:
        assert model["completed_responses_without_attempt_inventory"]==3


@pytest.mark.parametrize("ident",["one","two"])
def test_mode_switching_after_freeze_refused(study,ident):
    args,evidence=locked(study)
    qid=baseline(args)
    alternative=(make_attempts(args,qid,ident) if ident=="one"
                 else make_batch_attempts(args,qid,ident))
    with pytest.raises(ValueError,match="presentation differs from locked"):
        run(args,evidence,[{"query_id":qid,"evaluators":[alternative]}])


def test_alternative_valid_partition_refused(study):
    args,evidence=locked(study)
    qid=baseline(args)
    child=screening.child_design(*args,qid)
    p,z=child["plan"],child["comparison"]
    other=batch.freeze(p,p["sha256"],z,z["sha256"],"one",2,4096)
    params=(p,p["sha256"],z,z["sha256"],other,other["sha256"])
    proof={"evaluator_id":"one","manifest":other,"manifest_sha256":other["sha256"],
           "batch_attempts":batch_attempts(params)}
    with pytest.raises(ValueError,match="manifest differs from locked"):
        run(args,evidence,[{"query_id":qid,"evaluators":[proof]}])


def test_partial_locked_batch_is_not_a_mode_change(study):
    args,evidence=locked(study)
    qid=baseline(args)
    one=make_batch_attempts(args,qid,omit=(0,))
    result=run(args,evidence,[{"query_id":qid,"evaluators":[one]}])
    row=next(r for r in result["queries"] if r["query_id"]==qid)
    assert row["artifact_receipts"][0]["missing_batch_indices"]==[0]
    assert not row["artifact_receipts"][0]["complete_batch_attempt_roster"]


@pytest.mark.parametrize("mutate",[
    lambda r:r.pop(),
    lambda r:r.append(copy.deepcopy(r[0])),
    lambda r:r[0].update(evaluator_id="unknown"),
    lambda r:r[0].update(mode="automatic"),
    lambda r:r[0].update(max_tasks=True),
    lambda r:r[0].update(max_tasks=0),
    lambda r:r[0].update(max_bytes=4095),
    lambda r:r[1].update(max_bytes=4096),
    lambda r:r[1].update(max_tasks=1),
    lambda r:r[0].update(presentation_basis_sha256="wrong"),
    lambda r:r[0].update(presentation_basis_sha256=None),
    lambda r:r[0].update(extra="not frozen"),
])
def test_invalid_presentation_rosters_refused(study,mutate):
    rows=roster()
    mutate(rows)
    with pytest.raises(ValueError):
        locked(study,rows=rows)


def test_legacy_design_and_report_shape_unchanged(study):
    args,evidence=fixture(study)
    qid=baseline(args)
    assert "presentation" not in args[4]["payload"]
    assert "presentation" not in screening.child_design(*args,qid)
    result=run(args,evidence,[])
    assert "presentation_locked_by_design" not in result
    assert all("expected_presentations" not in row for row in result["queries"])


def test_resealed_presentation_report_refused(study):
    args,evidence=locked(study)
    receipt=screening.report(*args,evidence,[])
    value=copy.deepcopy(receipt["payload"])
    value["prospective_presentation_registration_independently_verified"]=True
    changed=qual.seal(screening.REPORT,value)
    with pytest.raises(ValueError,match="does not replay"):
        screening.verify(*args,evidence,[],changed,changed["sha256"])


def test_screening_cli_presentation_lock_roundtrip(study,tmp_path,capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_controlled_bridge_cli as cli
    tmp_path.chmod(0o700)
    args,evidence=locked(study)
    p,np,bd,bp,sd,sp,traces,tp,inventory,ip=args
    def put(name,value):
        path=tmp_path/name
        io.write(path,value)
        return str(path)
    common=["--native-plan",put("native.json",p),"--native-pin",np,
            "--design",put("bridge.json",bd),"--design-pin",bp]
    frozen=str(tmp_path/"screen.json")
    assert cli.main(["screening-freeze",*common,"--evaluator-spec",
                     put("evaluators.json",sd["payload"]["evaluator_spec"]),
                     "--policy-spec",put("policy.json",sd["payload"]["policy_spec"]),
                     "--presentation",put("presentation.json",roster()),"--out",frozen])==0
    assert io.read(frozen)==sd
    scoped=[*common,"--screening-design",frozen,"--screening-pin",sp,
            "--tracepack",put("trace.json",traces),"--trace-pin",tp,
            "--inventory",put("inventory.json",inventory),"--inventory-pin",ip]
    child_path=str(tmp_path/"child.json")
    assert cli.main(["screening-child",*scoped,"--query",baseline(args),"--out",child_path])==0
    assert io.read(child_path)==screening.child_design(*args,baseline(args))
    assert "presentation_sha256" in capsys.readouterr().out
