"""Exact retained input, response, policy and retrieval binding tests."""
import copy
import hashlib

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from caeval import citation_retained_execution as retained
from tests_unit.test_citation_applicability import d,plan,spec,all_submissions
from tests_unit.test_citation_applicability_cohort import fixture as original_fixture


def policy(text="Synthetic source-selection policy."):
    return retained.freeze_policy({
        "policy_id":"synthetic-policy","policy_text":text,"policy_text_sha256":d(text),
        "policy_basis_sha256":d("policy basis"),"research_only":True,
    })


def input_artifact(p,text="Synthetic request."):
    return retained.freeze_input({
        "input_text":text,"input_text_sha256":d(text),
        "scope_basis_sha256":p["payload"]["scope"]["scope_basis_sha256"],
        "input_basis_sha256":d("input basis"),"research_only":True,
    })


def execution(p,i,z,execution_id="execution"):
    value=p["payload"]
    return retained.freeze_execution({
        "execution_id":execution_id,"input_sha256":i["sha256"],
        "source_policy_sha256":z["sha256"],"target_identity_sha256":value["scope"]["target_identity_sha256"],
        "response_identity_sha256":value["scope"]["response_identity_sha256"],
        "execution_basis_sha256":d("execution basis"),"response_text":value["response"],
        "response_text_sha256":d(value["response"]),
        "retrievals":[{"source_id":r["source_id"],"state":"returned",
                      "source_text_sha256":d(r["text"]),"source_version":r["version"],
                      "retrieval_basis_sha256":d("retrieve"+r["source_id"])}
                     for r in value["pack"]["sources"]],
        "research_only":True,
    })


def binding(p,i,z,e):
    args=(p,p["sha256"],i,i["sha256"],z,z["sha256"],e,e["sha256"])
    receipt=retained.bind(*args)
    assert retained.verify_binding(*args,receipt,receipt["sha256"])==receipt
    return receipt


def single():
    p=plan()
    i=input_artifact(p)
    z=policy()
    e=execution(p,i,z)
    return p,i,z,e


def test_replay_exact_utf8_no_normalization():
    p=plan()
    i=input_artifact(p,"Synthetic request Å\r\n")
    z=policy("Exact synthetic policy 😀")
    e=execution(p,i,z)
    receipt=binding(p,i,z,e)
    q=receipt["payload"]
    assert q["input_text_sha256"]==hashlib.sha256("Synthetic request Å\r\n".encode()).hexdigest()
    assert q["declared_retrieval_counts"]["returned"]==2
    assert q["retained_input_bytes_verified"] and q["retained_response_bytes_verified"]
    assert q["retained_source_policy_bytes_verified"] and q["retained_retrieval_inventory_matches_plan"]
    for field in ("actual_provider_execution_verified","actual_input_delivery_verified",
                  "actual_retrieval_execution_verified","provider_identity_authenticated",
                  "clinical_validation","decision_grade","deployment_authorized"):
        assert not q[field]
    assert b"Synthetic request" not in qual.canonical(receipt)
    assert b"Synthetic action" not in qual.canonical(receipt)
    assert b"Synthetic evidence" not in qual.canonical(receipt)


def test_policy_and_input_byte_changes_do_not_replay():
    p,i,z,e=single()
    for artifact,freeze,text_key in ((i,retained.freeze_input,"input_text"),
                                      (z,retained.freeze_policy,"policy_text"),
                                      (e,retained.freeze_execution,"response_text")):
        v=copy.deepcopy(artifact["payload"])
        v[text_key]+=" "
        with pytest.raises(ValueError):
            freeze(v)


@pytest.mark.parametrize("mutate",[
    lambda r:r.update(input_sha256=d("different input")),
    lambda r:r.update(source_policy_sha256=d("different policy")),
    lambda r:r.update(target_identity_sha256=d("different target")),
    lambda r:r.update(response_identity_sha256=d("different response identity")),
    lambda r:r.update(response_text="Different",response_text_sha256=d("Different")),
    lambda r:r["retrievals"].pop(),
    lambda r:r["retrievals"][0].update(source_version="different"),
    lambda r:r["retrievals"][0].update(source_text_sha256=d("different source")),
    lambda r:r["retrievals"].append({"source_id":"unexpected","state":"returned",
                                     "source_text_sha256":d("unexpected"),"source_version":"1",
                                     "retrieval_basis_sha256":d("retrieval")}),
])
def test_resealed_execution_must_bind_to_original_plan(mutate):
    p,i,z,e=single()
    raw=copy.deepcopy(e["payload"])
    mutate(raw)
    changed=retained.freeze_execution(raw)
    with pytest.raises(ValueError):
        binding(p,i,z,changed)


@pytest.mark.parametrize("mutate",[
    lambda r:r["retrievals"].append(copy.deepcopy(r["retrievals"][0])),
    lambda r:r["retrievals"][0].update(state="unavailable"),
    lambda r:r["retrievals"][0].update(state="returned",source_text_sha256=None),
    lambda r:r["retrievals"][0].update(state="unknown"),
    lambda r:r.update(research_only=False),
])
def test_invalid_retrieval_roster_refused(mutate):
    _,_,_,e=single()
    raw=copy.deepcopy(e["payload"])
    mutate(raw)
    with pytest.raises(ValueError):
        retained.freeze_execution(raw)


def test_missing_cited_source_keeps_declared_inventory_gap():
    raw=spec()
    raw["pack"]["claims"][0]["cited_source_ids"].extend(["missing","not-returned"])
    p=qual.freeze(raw)
    i=input_artifact(p)
    z=policy()
    e=execution(p,i,z)
    value=copy.deepcopy(e["payload"])
    value["retrievals"].append({"source_id":"not-returned","state":"unavailable",
                                "source_text_sha256":None,"source_version":None,
                                "retrieval_basis_sha256":d("failure")})
    q=binding(p,i,z,retained.freeze_execution(value))["payload"]
    assert q["declared_retrieval_counts"]["returned"]==2
    assert q["declared_retrieval_counts"]["unavailable"]==1
    assert q["cited_sources_absent_from_retrieval_inventory_count"]==1
    assert q["cited_sources_not_returned_count"]==2


def fixture(shared_text=False):
    old,inventory,evidence=original_fixture()
    raw=copy.deepcopy(old["payload"])
    z=policy()
    raw["source_policy_sha256"]=z["sha256"]
    inputs={}
    for unit in raw["units"]:
        ident=unit["unit_id"]
        p=next(r["plan"] for r in evidence if r["unit_id"]==ident)
        text="Same synthetic input" if shared_text else "Synthetic input "+ident
        i=input_artifact(p,text)
        if shared_text:
            payload=copy.deepcopy(i["payload"])
            payload["input_basis_sha256"]=d(ident)
            i=retained.freeze_input(payload)
        inputs[ident]=i
        unit["input_sha256"]=i["sha256"]
    design=cohort.freeze_design(raw)
    inventory=cohort.freeze_inventory(design,design["sha256"],inventory["payload"]["cells"])
    proofs=[]
    for child in evidence:
        u,a=child["unit_id"],child["arm_id"]
        p=child["plan"]
        i=inputs[u]
        e=execution(p,i,z,u+"-"+a)
        receipt=binding(p,i,z,e)
        proofs.append({"unit_id":u,"arm_id":a,"input":i,"input_sha256":i["sha256"],
                       "execution":e,"execution_sha256":e["sha256"],
                       "binding":receipt,"binding_sha256":receipt["sha256"]})
    return design,inventory,evidence,z,proofs


def run(design,inventory,evidence,z,proofs):
    args=(design,design["sha256"],inventory,inventory["sha256"],evidence,z,z["sha256"],proofs)
    receipt=retained.report(*args)
    assert retained.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def test_matched_cohort_replays_retained_bytes_not_actual_delivery():
    q=run(*fixture())
    assert q["planned_response_cell_count"]==6
    assert q["proof_status_counts"]=={"replayed":5,"not_supplied":0,"response_unavailable":1}
    assert not q["all_planned_response_artifacts_replayed"]
    assert not q["actual_input_delivery_verified"]
    assert not q["actual_source_policy_execution_verified"]
    assert q["retained_text_bytes_replayed"]>0
    assert sum(r["cited_sources_not_returned_count"] or 0 for r in q["cells"])==1


def test_missing_retained_proof_does_not_remove_cell():
    design,inventory,evidence,z,proofs=fixture()
    proofs.pop()
    q=run(design,inventory,evidence,z,proofs)
    assert q["planned_response_cell_count"]==6
    assert q["proof_status_counts"]["not_supplied"]==1
    missing=[r for r in q["cells"] if r["proof_status"]=="not_supplied"]
    assert missing[0]["binding_sha256"] is None
    assert missing[0]["cited_sources_not_returned_count"] is None


def test_identical_input_text_cannot_evade_group_lock_via_different_envelope():
    with pytest.raises(ValueError,match="identical retained input bytes"):
        run(*fixture(shared_text=True))


def test_wrong_policy_and_wrong_cell_proof_rejected():
    design,inventory,evidence,z,proofs=fixture()
    with pytest.raises(ValueError,match="policy differs"):
        run(design,inventory,evidence,policy("Changed"),proofs)
    changed=copy.deepcopy(proofs)
    changed[0]["input"]=changed[2]["input"]
    changed[0]["input_sha256"]=changed[2]["input_sha256"]
    with pytest.raises(ValueError,match="input differs"):
        run(design,inventory,evidence,z,changed)


def test_proof_for_missing_child_cannot_be_accepted():
    design,inventory,evidence,z,proofs=fixture()
    evidence.pop()
    with pytest.raises(ValueError,match="no replayable child"):
        run(design,inventory,evidence,z,proofs)


def test_resealed_report_cannot_add_provider_authority():
    design,inventory,evidence,z,proofs=fixture()
    args=(design,design["sha256"],inventory,inventory["sha256"],evidence,z,z["sha256"],proofs)
    receipt=retained.report(*args)
    payload=copy.deepcopy(receipt["payload"])
    payload["actual_provider_execution_verified"]=True
    changed=qual.seal(retained.COHORT_REPORT,payload)
    with pytest.raises(ValueError,match="does not replay"):
        retained.verify(*args,changed,changed["sha256"])


@pytest.mark.parametrize("value",["", " ", "\ud800"])
def test_invalid_utf8_artifact_text(value):
    with pytest.raises(ValueError):
        retained.text_sha256(value)


def test_utf8_byte_limit_counts_bytes_not_codepoints():
    assert retained.text_sha256("Å",2)==d("Å")
    with pytest.raises(ValueError):
        retained.text_sha256("Å",1)
