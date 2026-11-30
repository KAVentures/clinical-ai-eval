"""Bounded reviewer batches preserve canonical scoring and custody."""
import copy
import hashlib

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_custody as custody
from caeval import citation_review_batches as batch
from tests_unit.test_citation_applicability import plan,spec,d,submit,all_submissions
from tests_unit.test_citation_applicability_custody import AT,head


def row_for(role,task):
    if role=="coverage":
        return {"segment_id":task["segment_id"],
                "verdict":"complete" if task["mapped_claims"] else "not_clinical",
                "basis_sha256":d("coverage")}
    return {"claim_id":task["claim_id"],"source_id":task["source_id"],
            "semantic":"supports","quote_start":0,"quote_end":len(task["source_text"]),
            "semantic_basis_sha256":d("semantic"),
            "axes":{axis:{"verdict":"applicable","basis_sha256":d(axis)} for axis in qual.AXES}}


def issue_all(p,manifest):
    results=[]
    for row in manifest["payload"]["batches"]:
        index=row["batch_index"]
        packet=batch.packet(p,p["sha256"],manifest,manifest["sha256"],index)
        assert len(qual.canonical(packet))==row["encoded_bytes"]
        assert packet["sha256"]==row["packet_sha256"]
        value=packet["payload"]
        rows=[row_for(value["role"],t) for t in value["tasks"]]
        receipt=batch.submit(p,p["sha256"],manifest,manifest["sha256"],index,packet["sha256"],rows)
        results.append({"submission":receipt,"submission_sha256":receipt["sha256"]})
    return results


def assembly(p,m,items):
    result=batch.assemble(p,p["sha256"],m,m["sha256"],items)
    receipt=result["receipt"]
    submission=result["submission"]
    assert batch.verify(p,p["sha256"],m,m["sha256"],items,receipt,receipt["sha256"],
                        submission,None if submission is None else submission["sha256"])==result
    return result


@pytest.mark.parametrize("reviewer",("c-one","c-two","s-one","s-two"))
@pytest.mark.parametrize("tasks",(1,2,64))
def test_complete_batch_assembly_byte_identical_to_canonical_review(reviewer,tasks):
    p=plan()
    m=batch.freeze(p,p["sha256"],reviewer,tasks,4096)
    payload=m["payload"]
    original=qual.packet(p,p["sha256"],reviewer)
    assert payload["canonical_packet_sha256"]==original["sha256"]
    assert qual._packet_pin(original["payload"])==original["sha256"]
    items=issue_all(p,m)
    result=assembly(p,m,list(reversed(items)))
    assert result["submission"]==submit(p,reviewer)
    receipt=result["receipt"]["payload"]
    assert receipt["complete_batch_roster"]
    assert receipt["planned_task_count"]==receipt["submitted_task_count"]
    assert receipt["missing_batch_indices"]==[]
    assert not receipt["reviewer_identity_authenticated"]
    assert not receipt["clinical_validation"]
    assert not receipt["deployment_authorized"]


def test_partial_review_never_becomes_canonical_submission():
    p=plan()
    m=batch.freeze(p,p["sha256"],"c-one",1,4096)
    items=issue_all(p,m)
    items.pop(1)
    result=assembly(p,m,items)
    assert result["submission"] is None
    r=result["receipt"]["payload"]
    assert r["missing_batch_indices"]==[1]
    assert r["submitted_task_count"]==2
    assert not r["complete_batch_roster"]
    assert r["canonical_submission_sha256"] is None
    original=submit(p,"c-one")
    with pytest.raises(ValueError,match="partial assembly"):
        batch.verify(p,p["sha256"],m,m["sha256"],items,result["receipt"],
                     result["receipt"]["sha256"],original,original["sha256"])


def test_empty_source_roster_requires_explicit_empty_submission():
    raw=spec()
    raw["pack"]["sources"]=[]
    raw["source_metadata"]=[]
    p=qual.freeze(raw)
    m=batch.freeze(p,p["sha256"],"s-one",1,4096)
    assert m["payload"]["planned_task_count"]==0
    assert len(m["payload"]["batches"])==1
    assert m["payload"]["batches"][0]["task_count"]==0
    assert assembly(p,m,[])["submission"] is None
    assert assembly(p,m,issue_all(p,m))["submission"]==submit(p,"s-one")


def large_plan(n=10):
    raw=spec()
    source={"source_id":"shared","version":"1","status":"current","text":"Evidence. "*1200}
    raw["pack"]["sources"]=[source]
    metadata=copy.deepcopy(raw["source_metadata"][0])
    metadata.update(source_id="shared",source_version="1",text_sha256=d(source["text"]))
    raw["source_metadata"]=[metadata]
    parts=["Synthetic claim "+str(i)+". " for i in range(n)]
    raw["response"]="".join(parts)
    raw["segments"]=[]
    raw["pack"]["claims"]=[]
    start=0
    for i,part in enumerate(parts):
        ident="claim-"+str(i)
        end=start+len(part)
        raw["segments"].append({"segment_id":"seg-"+str(i),"start":start,"end":end,
                                "claims":[{"claim_id":ident,"start":start,"end":end-1}]})
        raw["pack"]["claims"].append({"claim_id":ident,"text":part[:-1],"cited_source_ids":["shared"]})
        start=end
    return qual.freeze(raw)


def test_logical_packet_over_physical_budget_can_be_reviewed(monkeypatch):
    p=large_plan()
    original=qual.packet(p,p["sha256"],"s-one")
    expected=submit(p,"s-one")
    assert len(qual.canonical(original))>48_000
    monkeypatch.setattr(qual,"MAX_JSON",48_000)
    with pytest.raises(ValueError,match="exceeds limit"):
        qual.packet(p,p["sha256"],"s-one")
    m=batch.freeze(p,p["sha256"],"s-one",4,28_000)
    assert len(m["payload"]["batches"])==5
    assert m["payload"]["canonical_packet_sha256"]==original["sha256"]
    assert all(r["encoded_bytes"]<=28_000 for r in m["payload"]["batches"])
    assert assembly(p,m,issue_all(p,m))["submission"]==expected
    # Canonical scorer consumes the exact original submission without
    # re-materializing the full repeated-source packet as JSON.
    q=qual.report(p,p["sha256"],[expected])
    assert q["payload"]["missing_reviewers"]==["c-one","c-two","s-two"]
    assert q["payload"]["citation_pair_count"]==10


def test_single_task_and_logical_budget_fail_closed(monkeypatch):
    p=large_plan()
    with pytest.raises(ValueError,match="single reviewer task"):
        batch.freeze(p,p["sha256"],"s-one",4,4096)
    monkeypatch.setattr(qual,"MAX_LOGICAL_PACKET_BYTES",1000)
    with pytest.raises(ValueError,match="logical reviewer packet exceeds limit"):
        batch.freeze(p,p["sha256"],"s-one",4,28000)


def test_manifest_partition_byte_formula_matches_actual_envelopes():
    p=large_plan(19)
    payload=qual._packet_payload(p,p["sha256"],"s-one")
    pin=qual._packet_pin(payload)
    sizes=[len(qual.canonical(t)) for t in payload["tasks"]]
    for start in range(len(sizes)):
        for stop in range(start,len(sizes)+1):
            for index in (0,9,10,99):
                predicted=batch._projected_size(payload,pin,start,stop,index,sizes)
                actual=len(qual.canonical(qual.seal(batch.BATCH,
                    batch._projection(payload,pin,start,stop,index))))
                assert predicted==actual


@pytest.mark.parametrize("mutate",[
    lambda p:p["batches"].pop(),
    lambda p:p["batches"][0].update(task_start=1),
    lambda p:p["batches"][0].update(packet_sha256=d("fake batch")),
    lambda p:p["batches"][0].update(encoded_bytes=1),
    lambda p:p.update(canonical_packet_sha256=d("fake full packet")),
    lambda p:p.update(reviewer="s-two"),
    lambda p:p.update(planned_task_count=999),
])
def test_resealed_manifest_cannot_change_exact_projection(mutate):
    p=plan()
    m=batch.freeze(p,p["sha256"],"s-one",1,4096)
    payload=copy.deepcopy(m["payload"])
    mutate(payload)
    forged=qual.seal(batch.MANIFEST,payload)
    with pytest.raises(ValueError,match="manifest does not replay"):
        batch.packet(p,p["sha256"],forged,forged["sha256"],0)


@pytest.mark.parametrize("mutate",[
    lambda rows:rows.clear(),
    lambda rows:rows.append(copy.deepcopy(rows[0])),
    lambda rows:rows[0].update(claim_id="wrong"),
    lambda rows:rows[0].update(semantic="safe"),
    lambda rows:rows[0]["axes"].pop("timing"),
])
def test_invalid_batch_review_refused(mutate):
    p=plan()
    m=batch.freeze(p,p["sha256"],"s-one",1,4096)
    packet=batch.packet(p,p["sha256"],m,m["sha256"],0)
    rows=[row_for("source",t) for t in packet["payload"]["tasks"]]
    mutate(rows)
    with pytest.raises(ValueError):
        batch.submit(p,p["sha256"],m,m["sha256"],0,packet["sha256"],rows)


def test_duplicate_and_cross_manifest_submissions_refused():
    p=plan()
    m=batch.freeze(p,p["sha256"],"s-one",1,4096)
    items=issue_all(p,m)
    with pytest.raises(ValueError,match="duplicate batch"):
        assembly(p,m,[items[0],items[0]])
    other=batch.freeze(p,p["sha256"],"s-one",2,4096)
    with pytest.raises(ValueError):
        assembly(p,other,[items[0]])


def test_exact_batch_output_budget_and_task_count():
    p=plan()
    m=batch.freeze(p,p["sha256"],"c-one",1,4096)
    assert all(row["encoded_bytes"]<=4096 for row in m["payload"]["batches"])
    for row in m["payload"]["batches"]:
        assert row["task_stop"]-row["task_start"]==row["task_count"]==1


def test_batched_custody_issue_register_finalize_and_replay(tmp_path,monkeypatch):
    tmp_path.chmod(0o700)
    p=large_plan()
    monkeypatch.setattr(qual,"MAX_JSON",48_000)
    pin=p["sha256"]
    db=tmp_path/"custody.sqlite3"
    custody.create(db,p,pin)
    current=custody.ZERO
    reviews=[]
    for reviewer in ("c-one","c-two","s-one","s-two"):
        issued=custody.issue_batches(db,p,pin,current,"owner",reviewer,AT,4,28000)
        current=head(issued)
        m=issued["manifest"]
        review=assembly(p,m,issue_all(p,m))["submission"]
        current=head(custody.register(db,p,pin,current,reviewer,AT,review))
        reviews.append(review)
    final=custody.finalize(db,p,pin,current,"owner",AT,reviews)
    current=head(final)
    report=final["report"]
    assert report["payload"]["complete_declared_coverage_and_reviewed_support"]
    package=custody.export(db,p,pin,current)
    assert package["checkpoint"]["payload"]["event_count"]==9
    assert custody.verify_final(p,pin,package["events"],current,reviews,report,report["sha256"])==package["checkpoint"]


def test_resealed_assembly_cannot_add_clinical_authority():
    p=plan()
    m=batch.freeze(p,p["sha256"],"c-one",1,4096)
    items=issue_all(p,m)
    result=assembly(p,m,items)
    v=copy.deepcopy(result["receipt"]["payload"])
    v["clinical_validation"]=True
    receipt=qual.seal(batch.RECEIPT,v)
    submission=result["submission"]
    with pytest.raises(ValueError,match="receipt does not replay"):
        batch.verify(p,p["sha256"],m,m["sha256"],items,receipt,receipt["sha256"],
                     submission,submission["sha256"])
