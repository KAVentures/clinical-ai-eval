"""Third-reader batches preserve the original independent replication."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_third_reader as third
from caeval import citation_third_reader_batches as batch
from tests_unit.test_citation_applicability import plan, all_submissions, rows_for, d, spec
from tests_unit.test_citation_third_reader import design, third_review
from tests_unit.test_citation_review_batches import large_plan


def fixture(role="source", p=None, max_tasks=1, max_bytes=4096):
    p = plan() if p is None else p
    z = design(p)
    m = batch.freeze(p,p["sha256"],z,z["sha256"],role,max_tasks,max_bytes)
    return p,p["sha256"],z,z["sha256"],m,m["sha256"]


def submissions(args, mutate=None):
    p,_,_,_,m,_ = args
    role = m["payload"]["role"]
    _, rows = rows_for(p,"c-one" if role=="coverage" else "s-one")
    if mutate:
        mutate(rows)
    indexed = {third._key(role,row):row for row in rows}
    items = []
    for row in m["payload"]["batches"]:
        i = row["batch_index"]
        packet = batch.packet(*args,i)
        assert len(qual.canonical(packet)) == row["encoded_bytes"]
        selected = [indexed[third._key(role,t)] for t in packet["payload"]["tasks"]]
        receipt = batch.submit(*args,i,packet["sha256"],selected)
        items.append({"submission":receipt,"submission_sha256":receipt["sha256"]})
    return items


def assemble(args, items):
    out = batch.assemble(*args,items)
    r,s = out["receipt"],out["submission"]
    assert batch.verify(*args,items,r,r["sha256"],s,None if s is None else s["sha256"]) == out
    return out


@pytest.mark.parametrize("role",["coverage","source"])
@pytest.mark.parametrize("max_tasks",[1,2,64])
def test_exact_original_submission_and_role_context(role,max_tasks):
    args = fixture(role,max_tasks=max_tasks)
    p,pin,z,zpin,m,mpin = args
    original = third.packet(p,pin,z,zpin,role)
    assert m["payload"]["canonical_packet_sha256"] == original["sha256"]
    tasks = []
    for row in m["payload"]["batches"]:
        packet = batch.packet(*args,row["batch_index"])["payload"]
        tasks.extend(packet["tasks"])
        assert packet["response_context"] == original["payload"]["response_context"]
        assert packet["reviewer"] == original["payload"]["reviewer"]
        assert "primary_report" not in packet
        assert "primary_submissions" not in packet
    assert tasks == original["payload"]["tasks"]
    result = assemble(args,list(reversed(submissions(args))))
    assert result["submission"] == third_review(p,z,role)["submission"]
    assert result["receipt"]["payload"]["complete_batch_roster"]


@pytest.mark.parametrize("role",["coverage","source"])
def test_partial_is_absent_not_partial_reference(role):
    args = fixture(role)
    items = submissions(args)
    items.pop()
    result = assemble(args,items)
    assert result["submission"] is None
    assert not result["receipt"]["payload"]["complete_batch_roster"]
    p,pin,z,zpin,m,mpin = args
    primary = all_submissions(p)
    reference = qual.report(p,pin,primary)
    assembly = {"manifest":m,"manifest_sha256":mpin,"batch_submissions":items,
                "receipt":result["receipt"],"receipt_sha256":result["receipt"]["sha256"],
                "submission":None,"submission_sha256":None}
    rep = batch.replication(p,pin,z,zpin,primary,reference,reference["sha256"],[assembly])
    assert rep["submissions"] == []
    assert rep["report"] == third.report(p,pin,z,zpin,primary,reference,reference["sha256"],[])
    assert not rep["batch_details"][0]["complete_batch_roster"]


def test_challenge_preserved_without_majority_override():
    args = fixture()
    items = submissions(args,lambda rows:rows[0]["axes"]["timing"].update(verdict="inapplicable"))
    result = assemble(args,items)
    p,pin,z,zpin,m,mpin = args
    primary = all_submissions(p)
    reference = qual.report(p,pin,primary)
    s,r = result["submission"],result["receipt"]
    rep = batch.replication(p,pin,z,zpin,primary,reference,reference["sha256"],[
        {"manifest":m,"manifest_sha256":mpin,"batch_submissions":items,
         "receipt":r,"receipt_sha256":r["sha256"],"submission":s,"submission_sha256":s["sha256"]}])
    q = rep["report"]["payload"]
    assert q["source_pairs_with_challenged_primary_agreement"] == 1
    assert q["unchanged_primary_report_sha256"] == reference["sha256"]
    assert not q["majority_vote_promotes_reference"]


def test_empty_source_roster_explicit_completion():
    raw = spec()
    raw["pack"]["sources"] = []
    raw["source_metadata"] = []
    args = fixture(p=qual.freeze(raw))
    assert args[4]["payload"]["planned_task_count"] == 0
    assert assemble(args,[])["submission"] is None
    assert assemble(args,submissions(args))["submission"] is not None


def test_large_logical_packet_assembly(monkeypatch):
    p = large_plan()
    args = fixture(p=p,max_tasks=4,max_bytes=28000)
    items = submissions(args)
    expected = third_review(p,args[2],"source")["submission"]
    monkeypatch.setattr(qual,"MAX_JSON",48000)
    with pytest.raises(ValueError,match="exceeds limit"):
        third.packet(*args[:4],"source")
    assert assemble(args,items)["submission"] == expected


@pytest.mark.parametrize("field,value",[("packet_sha256","0"*64),("encoded_bytes",1),("task_stop",0)])
def test_manifest_substitution_refused(field,value):
    args = list(fixture())
    q = copy.deepcopy(args[4]["payload"])
    q["batches"][0][field] = value
    args[4] = qual.seal(batch.MANIFEST,q)
    args[5] = args[4]["sha256"]
    with pytest.raises(ValueError,match="manifest does not replay"):
        batch.packet(*args,0)


def test_wrong_batch_pin_and_duplicate_refused():
    args = fixture()
    items = submissions(args)
    with pytest.raises(ValueError,match="duplicate"):
        assemble(args,[items[0],items[0]])
    with pytest.raises(ValueError,match="pin differs"):
        batch.submit(*args,0,d("other"),items[0]["submission"]["payload"]["rows"])


def test_other_partition_cannot_substitute_same_logical_packet():
    args = fixture()
    other = fixture(p=args[0],max_tasks=2)
    assert args[4]["payload"]["canonical_packet_sha256"] == other[4]["payload"]["canonical_packet_sha256"]
    with pytest.raises(ValueError):
        assemble(other,submissions(args))


def test_resealed_partial_receipt_cannot_claim_completion():
    args = fixture()
    out = assemble(args,[])
    q = copy.deepcopy(out["receipt"]["payload"])
    q["complete_batch_roster"] = True
    forged = qual.seal(batch.RECEIPT,q)
    with pytest.raises(ValueError,match="does not replay"):
        batch.verify(*args,[],forged,forged["sha256"],None,None)


def test_offline_cli_roundtrip(tmp_path,capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_third_reader_batches_cli as cli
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
            "--design",put("design.json",z),"--design-pin",zpin]
    mp,actual=run("freeze",[*common,"--role","source","--max-tasks",1,"--max-bytes",4096])
    assert actual==m
    scoped=[*common,"--manifest",mp,"--manifest-pin",mpin]
    items=[]
    _,rows=rows_for(p,"s-one")
    for row in m["payload"]["batches"]:
        index=row["batch_index"]
        _,packet=run("packet",[*scoped,"--index",index],f"packet-{index}.json")
        keys={third._key("source",t) for t in packet["payload"]["tasks"]}
        selected=[r for r in rows if third._key("source",r) in keys]
        _,submission=run("submit",[*scoped,"--index",index,"--batch-pin",packet["sha256"],
                        "--rows",put(f"rows-{index}.json",selected)],f"submission-{index}.json")
        items.append({"submission":submission,"submission_sha256":submission["sha256"]})
    scoped.extend(["--batch-submissions",put("items.json",items)])
    dest,result=run("assemble",scoped)
    r,s=result["receipt"],result["submission"]
    _,verified=run("verify",[*scoped,"--receipt",put("receipt.json",r),"--receipt-pin",r["sha256"],
                            "--submission",put("canonical.json",s),"--submission-pin",s["sha256"]])
    assert verified==result
    primary=all_submissions(p)
    reference=qual.report(p,pin,primary)
    assembly={"manifest":m,"manifest_sha256":mpin,"batch_submissions":items,
              "receipt":r,"receipt_sha256":r["sha256"],"submission":s,"submission_sha256":s["sha256"]}
    _,rep=run("replicate",[*common,"--primary",put("primary.json",primary),
                           "--reference",put("reference.json",reference),
                           "--reference-pin",reference["sha256"],
                           "--assemblies",put("assemblies.json",[assembly])])
    assert rep["report"]==third.report(p,pin,z,zpin,primary,reference,reference["sha256"],
                                       [{"submission":s,"submission_sha256":s["sha256"]}])
    assert cli.main(["assemble",*map(str,scoped),"--out",dest])==2
    assert io.read(dest)==result
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
