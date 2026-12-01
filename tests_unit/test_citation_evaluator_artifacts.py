"""Strict retained output parser and artifact-roster tests."""
import copy
import hashlib
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_artifacts as artifacts
from tests_unit.test_citation_applicability import plan,d,all_submissions
from tests_unit.test_citation_evaluator_comparison import design


def fixture():
    p=plan()
    z=design(p)
    packet=ev.evaluator_packet(p,p["sha256"],z,z["sha256"],"one")
    rows=[]
    for task in packet["payload"]["tasks"]:
        raw=json.dumps({"schema":artifacts.OUTPUT_SCHEMA,"packet_sha256":packet["sha256"],
                        "task":task,"prediction":"clear"},sort_keys=True)
        rows.append({"task":task,"attempt_status":"returned","raw_response":raw,
                     "failure_reason":None,"execution_basis_sha256":d(str(task))})
    return p,z,packet,rows


def replay(p,z,packet,rows):
    result=artifacts.replay(p,p["sha256"],z,z["sha256"],"one",packet["sha256"],rows)
    output,receipt=result["output"],result["receipt"]
    assert artifacts.verify(p,p["sha256"],z,z["sha256"],"one",packet["sha256"],rows,
                            output,output["sha256"],receipt,receipt["sha256"])==result
    return result


def test_exact_bytes_and_canonical_screening_output():
    p,z,packet,rows=fixture()
    result=replay(p,z,packet,rows)
    q=result["receipt"]["payload"]
    assert q["planned_task_count"]==5
    assert q["parse_state_counts"]["decoded"]==5
    assert q["retained_returned_artifact_count"]==5
    expected={ev._task_key(row["task"]):hashlib.sha256(row["raw_response"].encode()).hexdigest()
              for row in rows}
    for row in result["output"]["payload"]["rows"]:
        assert row["prediction"]=="clear"
        assert row["output_sha256"]==expected[ev._task_key(row["task"])]
    for key in ("provider_execution_independently_verified","model_identity_independently_verified",
                "clinical_validation","decision_grade","deployment_authorized"):
        assert not q[key]
    assert b'"raw_response":' not in qual.canonical(result["receipt"])


@pytest.mark.parametrize("raw,state",[
    ("","invalid_encoding_or_size"),
    ("not JSON","invalid_json"),
    ('{"prediction":"flag","prediction":"clear"}',"invalid_json"),
    ('{"value":NaN}',"invalid_json"),
    ("[]","invalid_schema"),
    ("{}","invalid_schema"),
])
def test_bad_text_is_unavailable_not_clear(raw,state):
    p,z,packet,rows=fixture()
    rows[0]["raw_response"]=raw
    result=replay(p,z,packet,rows)
    diagnostic=next(r for r in result["receipt"]["payload"]["diagnostics"]
                    if r["task"]==rows[0]["task"])
    assert diagnostic["parse_state"]==state
    assert diagnostic["raw_response_sha256"]==hashlib.sha256(raw.encode()).hexdigest()
    assert diagnostic["screening_prediction"]=="unavailable"
    output=next(r for r in result["output"]["payload"]["rows"] if r["task"]==rows[0]["task"])
    assert output["output_sha256"] is None
    assert output["unavailable_reason"]=="execution_error"


@pytest.mark.parametrize("mutate,state",[
    (lambda x:x.update(schema="wrong"),"invalid_schema"),
    (lambda x:x.update(packet_sha256="0"*64),"wrong_packet"),
    (lambda x:x["task"].update(segment_id="not-planned"),"wrong_task"),
    (lambda x:x.update(prediction="safe"),"invalid_disposition"),
    (lambda x:x.update(prediction=["clear"]),"invalid_disposition"),
    (lambda x:x.update(extra="ignore"),"invalid_schema"),
])
def test_wrong_packet_task_or_schema_is_not_screening_output(mutate,state):
    p,z,packet,rows=fixture()
    doc=json.loads(rows[0]["raw_response"])
    mutate(doc)
    rows[0]["raw_response"]=json.dumps(doc)
    result=replay(p,z,packet,rows)
    assert result["receipt"]["payload"]["parse_state_counts"][state]==1
    assert result["receipt"]["payload"]["parse_state_counts"]["decoded"]==4


def test_unavailable_transport_and_abstention_remain_distinct():
    p,z,packet,rows=fixture()
    rows[0].update(attempt_status="unavailable",raw_response=None,failure_reason="timeout")
    raw=json.loads(rows[1]["raw_response"])
    raw["prediction"]="abstain"
    rows[1]["raw_response"]=json.dumps(raw)
    result=replay(p,z,packet,rows)
    q=result["receipt"]["payload"]
    assert q["parse_state_counts"]["unavailable"]==1
    assert q["retained_returned_artifact_count"]==4
    reference=qual.report(p,p["sha256"],all_submissions(p))
    output=result["output"]
    comparison=ev.compare(p,p["sha256"],z,z["sha256"],
                          [{"output":output,"output_sha256":output["sha256"]}],
                          all_submissions(p),reference,reference["sha256"])
    view=comparison["payload"]["evaluator_results"][0]["domains"]["coverage"]
    assert view["prediction_counts"]["unavailable"]==1
    assert view["prediction_counts"]["abstain"]==1
    assert view["prediction_counts"]["clear"]==1


@pytest.mark.parametrize("mutate",[
    lambda rows:rows.pop(),
    lambda rows:rows.append(copy.deepcopy(rows[0])),
    lambda rows:rows[0].update(execution_basis_sha256="bad"),
    lambda rows:rows[0].update(attempt_status="unavailable"),
    lambda rows:rows[0].update(raw_response=None),
    lambda rows:rows[0].update(raw_response="x"*(artifacts.MAX_RAW_TEXT+1)),
    lambda rows:rows[0].update(raw_response="\ud800"),
    lambda rows:rows[0].update(failure_reason="timeout"),
])
def test_incomplete_or_invalid_outer_inventory_refused(mutate):
    p,z,packet,rows=fixture()
    mutate(rows)
    with pytest.raises(ValueError):
        replay(p,z,packet,rows)


def test_same_parsed_json_different_raw_bytes_changes_pins():
    p,z,packet,rows=fixture()
    original=replay(p,z,packet,rows)
    rows[0]["raw_response"]+=" "
    updated=replay(p,z,packet,rows)
    assert original["receipt"]["sha256"]!=updated["receipt"]["sha256"]
    assert original["output"]["sha256"]!=updated["output"]["sha256"]
    with pytest.raises(ValueError,match="do not replay"):
        artifacts.verify(p,p["sha256"],z,z["sha256"],"one",packet["sha256"],rows,
                         original["output"],original["output"]["sha256"],
                         original["receipt"],original["receipt"]["sha256"])


def test_resealed_execution_authority_refused():
    p,z,packet,rows=fixture()
    result=replay(p,z,packet,rows)
    payload=copy.deepcopy(result["receipt"]["payload"])
    payload["provider_execution_independently_verified"]=True
    forged=qual.seal(artifacts.SCHEMA,payload)
    output=result["output"]
    with pytest.raises(ValueError):
        artifacts.verify(p,p["sha256"],z,z["sha256"],"one",packet["sha256"],rows,
                         output,output["sha256"],forged,forged["sha256"])


@pytest.mark.parametrize("reason",[[],{},None,True,0,"unknown"])
def test_malformed_failure_reason_uses_canonical_validation_error(reason):
    p,z,packet,rows=fixture()
    rows[0].update(attempt_status="unavailable",raw_response=None,failure_reason=reason)
    with pytest.raises(qual.QualificationError,match="unavailable attempt requires reason"):
        replay(p,z,packet,rows)
