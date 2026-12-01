"""End-to-end private batch and retained execution CLI acceptance tests."""
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_applicability_custody as custody
from caeval import citation_review_batches as batch
from caeval import citation_review_batches_cli as batch_cli
from caeval import citation_retained_execution_cli as retained_cli
from tests_unit.test_citation_applicability import plan,d
from tests_unit.test_citation_applicability_custody import AT,head
from tests_unit.test_citation_review_batches import row_for
from tests_unit.test_citation_retained_execution import single,fixture as retained_fixture


def put(root,name,value):
    path=root/name
    io.write(path,value)
    return str(path)


def run(root,handler,action,args,name=None):
    path=root/(name or action+".json")
    assert handler([action,*map(str,args),"--out",str(path)])==0
    return str(path),io.read(path)


def test_batch_cli_with_canonical_custody(tmp_path,capsys):
    tmp_path.chmod(0o700)
    root=tmp_path
    p=plan()
    pin=p["sha256"]
    path=put(root,"plan.json",p)
    db=root/"custody.sqlite3"
    custody.create(db,p,pin)
    common=["--plan",path,"--plan-pin",pin]
    issue_args=[*common,"--db",db,"--head",custody.ZERO,"--actor","owner","--at",AT,
                "--reviewer","s-one","--max-tasks",1,"--max-bytes",4096,"--confirm"]
    _,issued=run(root,batch_cli.main,"issue-custody",issue_args)
    current=head(issued)
    m=issued["manifest"]
    manifest_path=put(root,"manifest.json",m)
    scoped=[*common,"--manifest",manifest_path,"--manifest-pin",m["sha256"]]
    items=[]
    for row in m["payload"]["batches"]:
        index=row["batch_index"]
        _,packet=run(root,batch_cli.main,"packet",[*scoped,"--index",index],
                     name="packet-"+str(index)+".json")
        rows=[row_for("source",t) for t in packet["payload"]["tasks"]]
        rows_path=put(root,"rows-"+str(index)+".json",rows)
        _,submission=run(root,batch_cli.main,"submit",[*scoped,"--index",index,
                         "--batch-pin",packet["sha256"],"--rows",rows_path],
                         name="batch-review-"+str(index)+".json")
        items.append({"submission":submission,"submission_sha256":submission["sha256"]})
    incomplete_path=put(root,"incomplete.json",items[:-1])
    partial_args=[*scoped,"--batch-submissions",incomplete_path]
    _,partial=run(root,batch_cli.main,"assemble",partial_args,name="partial.json")
    assert partial["submission"] is None
    blocked=root/"blocked.json"
    assert batch_cli.main(["register-custody",*map(str,partial_args),
                           "--db",str(db),"--head",current,"--actor","s-one",
                           "--at",AT,"--confirm","--out",str(blocked)])==2
    assert not blocked.exists()
    assert len(custody.export(db,p,pin,current)["events"])==1
    items_path=put(root,"items.json",items)
    args=[*scoped,"--batch-submissions",items_path]
    _,assembly=run(root,batch_cli.main,"assemble",args)
    r=assembly["receipt"]
    s=assembly["submission"]
    receipt=put(root,"assembly-receipt.json",r)
    submission=put(root,"assembled-submission.json",s)
    _,verified=run(root,batch_cli.main,"verify",[*args,"--receipt",receipt,
                   "--receipt-pin",r["sha256"],"--submission",submission,
                   "--submission-pin",s["sha256"]])
    assert verified==assembly
    _,registered=run(root,batch_cli.main,"register-custody",[*args,"--db",db,
                     "--head",current,"--actor","s-one","--at",AT,"--confirm"])
    assert registered["submission"]==s
    assert registered["assembly_receipt"]==r
    current=head(registered)
    events=put(root,"events.json",custody.export(db,p,pin,current))
    _,proof=run(root,batch_cli.main,"verify-custody",[*args,"--events",events,"--head",current])
    assert proof["payload"]["historical_registration_replayed"]
    assert proof["payload"]["submission_sha256"]==s["sha256"]
    final=custody.finalize(db,p,pin,current,"owner",AT,[s])
    assert final["report"]["payload"]["missing_reviewers"]==["c-one","c-two","s-two"]
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(root) not in captured.out+captured.err


def test_custody_issue_publication_failure_has_recovery_pins(tmp_path,monkeypatch,capsys):
    tmp_path.chmod(0o700)
    p=plan()
    pin=p["sha256"]
    path=put(tmp_path,"plan.json",p)
    db=tmp_path/"custody.sqlite3"
    custody.create(db,p,pin)
    def fail(*args):
        raise OSError("synthetic disk failure")
    monkeypatch.setattr(io,"write",fail)
    dest=tmp_path/"failed.json"
    status=batch_cli.main(["issue-custody","--plan",path,"--plan-pin",pin,
                          "--db",str(db),"--head",custody.ZERO,"--actor","owner",
                          "--reviewer","s-one","--at",AT,"--max-tasks","1",
                          "--max-bytes","4096","--confirm","--out",str(dest)])
    assert status==3
    assert not dest.exists()
    status=json.loads(capsys.readouterr().out)
    assert not status["output_written"]
    m=batch.freeze(p,pin,"s-one",1,4096)
    assert status["manifest_sha256"]==m["sha256"]
    exported=custody.export(db,p,pin,status["event_head_sha256"])
    assert exported["events"][0]["payload"]["data"]["packet_sha256"]==m["payload"]["canonical_packet_sha256"]


def test_retained_execution_cli_replays_exact_binding(tmp_path,capsys):
    tmp_path.chmod(0o700)
    p,i,z,e=single()
    root=tmp_path
    plan_path=put(root,"plan.json",p)
    paths={}
    for name,value in (("input",i),("policy",z),("execution",e)):
        spec=put(root,name+"-spec.json",value["payload"])
        paths[name],actual=run(root,retained_cli.main,"freeze-"+name,["--spec",spec])
        assert actual==value
    common=["--plan",plan_path,"--plan-pin",p["sha256"],
            "--input",paths["input"],"--input-pin",i["sha256"],
            "--policy",paths["policy"],"--policy-pin",z["sha256"],
            "--execution",paths["execution"],"--execution-pin",e["sha256"]]
    path,r=run(root,retained_cli.main,"bind",common)
    assert r["payload"]["retained_input_bytes_verified"]
    assert not r["payload"]["actual_provider_execution_verified"]
    _,verified=run(root,retained_cli.main,"verify-binding",[*common,"--receipt",path,
                   "--receipt-pin",r["sha256"]])
    assert verified==r
    assert "Synthetic" not in capsys.readouterr().out


def test_retained_cohort_cli_preserves_unavailable_roster(tmp_path):
    tmp_path.chmod(0o700)
    design,inventory,evidence,z,proofs=retained_fixture()
    root=tmp_path
    common=["--cohort-design",put(root,"design.json",design),"--cohort-pin",design["sha256"],
            "--inventory",put(root,"inventory.json",inventory),"--inventory-pin",inventory["sha256"],
            "--evidence",put(root,"evidence.json",evidence),
            "--policy",put(root,"policy.json",z),"--policy-pin",z["sha256"],
            "--proofs",put(root,"proofs.json",proofs)]
    path,r=run(root,retained_cli.main,"cohort-report",common)
    assert r["payload"]["proof_status_counts"]["response_unavailable"]==1
    _,verified=run(root,retained_cli.main,"cohort-verify",[*common,"--receipt",path,
                   "--receipt-pin",r["sha256"]])
    assert verified==r


def test_nonmutating_batch_cli_never_overwrites_artifact(tmp_path):
    tmp_path.chmod(0o700)
    p=plan()
    path=put(tmp_path,"plan.json",p)
    args=["--plan",path,"--plan-pin",p["sha256"],"--reviewer","c-one",
          "--max-tasks",1,"--max-bytes",4096]
    dest,m=run(tmp_path,batch_cli.main,"freeze",args)
    assert batch_cli.main(["freeze",*map(str,args),"--out",dest])==2
    assert io.read(dest)==m
