"""Adversarial tests for bounded evaluator packets and raw attempt replay."""
import copy
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_artifacts as artifacts
from caeval import citation_evaluator_batches as batch
from caeval import citation_screening_policy as routing
from tests_unit.test_citation_applicability import plan, d, all_submissions
from tests_unit.test_citation_evaluator_comparison import design
from tests_unit.test_citation_screening_policy import spec as policy_spec
from tests_unit.test_citation_review_batches import large_plan


def fixture(p=None, max_tasks=1, max_bytes=4096):
    p = plan() if p is None else p
    z = design(p)
    m = batch.freeze(p,p["sha256"],z,z["sha256"],"one",max_tasks,max_bytes)
    return p,p["sha256"],z,z["sha256"],m,m["sha256"]


def attempts(args, predict=None):
    rows = []
    for entry in args[4]["payload"]["batches"]:
        index = entry["batch_index"]
        packet = batch.packet(*args,index)
        assert packet["sha256"] == entry["packet_sha256"]
        assert len(qual.canonical(packet)) == entry["encoded_bytes"]
        result = []
        for item in packet["payload"]["tasks"]:
            task = item["task"]
            prediction = predict(task) if predict else "clear"
            if prediction == "timeout":
                raw = None
            elif prediction == "malformed":
                raw = "invalid JSON"
            elif prediction == "wrong_packet":
                raw = json.dumps({"schema":artifacts.OUTPUT_SCHEMA,"packet_sha256":d("other"),
                                  "task":task,"prediction":"clear"})
            else:
                raw = json.dumps({"schema":artifacts.OUTPUT_SCHEMA,"packet_sha256":packet["sha256"],
                                  "task":task,"prediction":prediction})
            result.append({"task":task,"attempt_status":"unavailable" if raw is None else "returned",
                           "raw_response":raw,"failure_reason":"timeout" if raw is None else None,
                           "execution_basis_sha256":d(str(task))})
        rows.append({"batch_index":index,"batch_packet_sha256":packet["sha256"],"attempts":result})
    return rows


def replay(args, rows):
    result = batch.replay(*args,rows)
    output,receipt = result["output"],result["receipt"]
    assert batch.verify(*args,rows,output,output["sha256"],receipt,receipt["sha256"]) == result
    return result


@pytest.mark.parametrize("max_tasks",[1,2,64])
def test_exact_projection_and_logical_pin_compatibility(max_tasks):
    args = fixture(max_tasks=max_tasks)
    p,pin,z,zpin,m,mpin = args
    logical = ev.evaluator_packet(p,pin,z,zpin,"one")
    assert ev._packet_pin(logical["payload"]) == logical["sha256"]
    assert m["payload"]["canonical_packet_sha256"] == logical["sha256"]
    assert m["payload"]["planned_task_count"] == 5
    material = []
    for row in m["payload"]["batches"]:
        packet = batch.packet(*args,row["batch_index"])["payload"]
        assert packet["domain"] == row["domain"]
        for item in packet["tasks"]:
            assert item["task"]["domain"] == packet["domain"]
        if packet["domain"] == "coverage":
            assert packet["coverage_context"] == p["payload"]["response"]
        else:
            assert packet["coverage_context"] is None
            assert "source_text" in packet["tasks"][0]["material"]
        material.extend(packet["tasks"])
    assert [row["task"] for row in material] == logical["payload"]["tasks"]
    assert [row["material"] for row in material if row["task"]["domain"] == "coverage"] == logical["payload"]["coverage_tasks"]
    assert [row["material"] for row in material if row["task"]["domain"] == "source"] == logical["payload"]["source_tasks"]


def test_canonical_output_replays_in_existing_comparison_and_routing():
    args = fixture()
    p,pin,z,zpin,_,_ = args
    rows = attempts(args,lambda t:"flag" if t["domain"]=="source" else "clear")
    result = replay(args,rows)
    out = result["output"]
    q = result["receipt"]["payload"]
    assert q["complete_batch_attempt_roster"]
    assert q["parse_state_counts"]["decoded"] == 5
    assert out["payload"]["packet_sha256"] == args[4]["payload"]["canonical_packet_sha256"]
    assert not q["provider_execution_independently_verified"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]
    reference = qual.report(p,pin,all_submissions(p))
    outputs = [{"output":out,"output_sha256":out["sha256"]}]
    params = (outputs,all_submissions(p),reference,reference["sha256"])
    comparison = ev.compare(p,pin,z,zpin,*params)
    one = comparison["payload"]["evaluator_results"][0]
    assert one["domains"]["source"]["prediction_counts"]["flag"] == 2
    pd = routing.freeze(p,pin,z,zpin,policy_spec())
    report = routing.report(p,pin,z,zpin,pd,pd["sha256"],*params)
    policy = next(r for r in report["payload"]["policy_results"] if r["policy_id"]=="single")
    assert policy["domains"]["source"]["route_counts"]["review"] == 2


def test_partial_batch_never_fabricates_attempt_basis():
    args = fixture()
    rows = attempts(args)
    missing = rows.pop(0)["batch_index"]
    result = replay(args,rows)
    p = result["receipt"]["payload"]
    assert p["missing_batch_indices"] == [missing]
    assert not p["complete_batch_attempt_roster"]
    assert p["parse_state_counts"]["batch_not_supplied"] == 1
    row = next(r for r in p["diagnostics"] if r["batch_index"] == missing)
    assert row["attempt_status"] is None
    assert row["declared_execution_basis_sha256"] is None
    assert row["raw_response_sha256"] is None
    assert row["screening_prediction"] == "unavailable"
    assert row["unavailable_reason"] == "not_returned"


def test_no_batches_all_unavailable():
    args = fixture(max_tasks=64)
    result = replay(args,[])
    assert result["receipt"]["payload"]["missing_batch_indices"] == [0,1]
    assert all(r["prediction"]=="unavailable" for r in result["output"]["payload"]["rows"])


@pytest.mark.parametrize("prediction,state",[("timeout","unavailable"),("malformed","invalid_json"),
                                             ("wrong_packet","wrong_packet"),("abstain","decoded")])
def test_returned_invalid_and_explicit_failure_are_distinct(prediction,state):
    args = fixture()
    result = replay(args,attempts(args,lambda _:prediction))
    p = result["receipt"]["payload"]
    assert p["complete_batch_attempt_roster"]
    assert p["parse_state_counts"][state] == 5
    assert p["parse_state_counts"]["batch_not_supplied"] == 0
    assert all(r["prediction"] == ("abstain" if prediction=="abstain" else "unavailable")
               for r in result["output"]["payload"]["rows"])


def test_logical_or_other_batch_pin_is_not_physical_response_pin():
    args = fixture()
    rows = attempts(args)
    logical_pin = args[4]["payload"]["canonical_packet_sha256"]
    data = json.loads(rows[0]["attempts"][0]["raw_response"])
    data["packet_sha256"] = logical_pin
    rows[0]["attempts"][0]["raw_response"] = json.dumps(data)
    other = json.loads(rows[1]["attempts"][0]["raw_response"])
    other["packet_sha256"] = rows[0]["batch_packet_sha256"]
    rows[1]["attempts"][0]["raw_response"] = json.dumps(other)
    result = replay(args,rows)
    assert result["receipt"]["payload"]["parse_state_counts"]["wrong_packet"] == 2


@pytest.mark.parametrize("change",["duplicate","missing_task","wrong_pin","wrong_index","foreign_task","boolean_index"])
def test_malformed_attempt_inventory_refused(change):
    args = fixture()
    rows = attempts(args)
    if change == "duplicate":
        rows.append(copy.deepcopy(rows[0]))
    elif change == "missing_task":
        rows[0]["attempts"].pop()
    elif change == "wrong_pin":
        rows[0]["batch_packet_sha256"] = d("different")
    elif change == "wrong_index":
        rows[0]["batch_index"] = 9999
    elif change == "foreign_task":
        rows[0]["attempts"][0]["task"] = rows[1]["attempts"][0]["task"]
    else:
        rows[0]["batch_index"] = True
    with pytest.raises(ValueError):
        replay(args,rows)


def test_batch_partition_and_attempt_order_replay():
    args = fixture(max_tasks=2)
    rows = attempts(args)
    original = replay(args,rows)
    rows.reverse()
    for row in rows:
        row["attempts"].reverse()
    assert replay(args,rows) == original


@pytest.mark.parametrize("field,value",[("encoded_bytes",1),("task_stop",0),("domain","source"),
                                        ("packet_sha256","0"*64)])
def test_resealed_manifest_cannot_change_exact_projection(field,value):
    args = list(fixture())
    p = copy.deepcopy(args[4]["payload"])
    p["batches"][0][field] = value
    args[4] = qual.seal(batch.MANIFEST,p)
    args[5] = args[4]["sha256"]
    with pytest.raises(ValueError,match="manifest does not replay"):
        batch.packet(*args,0)


def test_oversized_logical_evaluator_packet_can_be_replayed(monkeypatch):
    p = large_plan()
    z = design(p)
    physical = ev.evaluator_packet(p,p["sha256"],z,z["sha256"],"one")
    assert len(qual.canonical(physical)) > 48_000
    monkeypatch.setattr(qual,"MAX_JSON",48_000)
    with pytest.raises(ValueError,match="exceeds limit"):
        ev.evaluator_packet(p,p["sha256"],z,z["sha256"],"one")
    args = fixture(p,max_tasks=4,max_bytes=28_000)
    assert args[4]["payload"]["canonical_packet_sha256"] == physical["sha256"]
    result = replay(args,attempts(args))
    assert result["receipt"]["payload"]["parse_state_counts"]["decoded"] == 20
    output = result["output"]
    assert ev._output(*args[:4],output,output["sha256"]) == output["payload"]


def test_batch_byte_boundary():
    args = fixture(max_tasks=64,max_bytes=4096)
    for row in args[4]["payload"]["batches"]:
        assert row["encoded_bytes"] <= 4096
    p = large_plan()
    z = design(p)
    with pytest.raises(ValueError,match="single evaluator task"):
        batch.freeze(p,p["sha256"],z,z["sha256"],"one",64,4096)


def test_total_retained_raw_budget(monkeypatch):
    args = fixture()
    rows = attempts(args)
    monkeypatch.setattr(artifacts,"MAX_TOTAL_TEXT",len(rows[0]["attempts"][0]["raw_response"])+1)
    with pytest.raises(ValueError,match="batched retained attempt byte budget"):
        replay(args,rows)


def test_resealed_receipt_cannot_claim_authority():
    args = fixture()
    rows = attempts(args)
    result = replay(args,rows)
    output,receipt = result["output"],result["receipt"]
    p = copy.deepcopy(receipt["payload"])
    p["deployment_authorized"] = True
    forged = qual.seal(batch.RECEIPT,p)
    with pytest.raises(ValueError,match="do not replay"):
        batch.verify(*args,rows,output,output["sha256"],forged,forged["sha256"])


def test_offline_cli_roundtrip(tmp_path,capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_evaluator_batches_cli as cli
    tmp_path.chmod(0o700)
    p,pin,z,zpin,m,mpin=fixture()
    def put(name,value):
        path=tmp_path/name
        io.write(path,value)
        return str(path)
    def run(action,args,name=None):
        path=tmp_path/(name or action+".json")
        assert cli.main([action,*map(str,args),"--out",str(path)])==0
        return str(path),io.read(path)
    common=["--plan",put("plan.json",p),"--plan-pin",pin,
            "--design",put("comparison.json",z),"--design-pin",zpin]
    mp,actual=run("freeze",[*common,"--evaluator","one","--max-tasks",1,"--max-bytes",4096])
    assert actual==m
    common.extend(["--manifest",mp,"--manifest-pin",mpin])
    _,packet=run("packet",[*common,"--index",0])
    assert packet==batch.packet(p,pin,z,zpin,m,mpin,0)
    rows=attempts((p,pin,z,zpin,m,mpin))
    rows.pop()
    common.extend(["--batch-attempts",put("attempts.json",rows)])
    dest,result=run("replay",common)
    receipt,output=result["receipt"],result["output"]
    assert not receipt["payload"]["complete_batch_attempt_roster"]
    _,verified=run("verify",[*common,"--receipt",put("receipt.json",receipt),
                            "--receipt-pin",receipt["sha256"],
                            "--output",put("output.json",output),"--output-pin",output["sha256"]])
    assert verified==result
    assert cli.main(["replay",*map(str,common),"--out",dest])==2
    assert io.read(dest)==result
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
