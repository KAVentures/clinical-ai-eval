"""Offline custody command integration with synthetic inputs only."""
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_applicability_custody as custody
from caeval import citation_applicability_custody_cli as cli
from caeval import citation_applicability_dossier as dossier
from tests_unit.test_citation_applicability import plan, submit, d
from tests_unit.test_citation_applicability_custody import AT


def put(root,name,value):
    path=root/name
    io.write(path,value)
    return path


@pytest.fixture
def local(tmp_path):
    tmp_path.chmod(0o700)
    p=plan()
    source=put(tmp_path,"plan.json",p)
    db=tmp_path/"metadata.sqlite3"
    args=["--plan",str(source),"--plan-pin",p["sha256"],"--db",str(db)]
    return tmp_path,p,db,args


def run(local,action,*args,name=None):
    root,_,_,common=local
    dest=root/(name or action+".json")
    status=cli.main([action,*common,*map(str,args),"--out",str(dest)])
    return status,dest


def read_head(path):
    value=io.read(path)
    return value.get("checkpoint",value)["payload"]["event_head_sha256"]


def test_custody_cli_full_research_handoff(local,capsys):
    root,p,db,args=local
    code,created=run(local,"create","--confirm")
    assert code==0
    current=read_head(created)
    assert current==custody.ZERO
    review_files=[]
    for reviewer in ("c-one","c-two","s-one","s-two"):
        code,issued=run(local,"issue","--head",current,"--actor","owner","--at",AT,
                        "--reviewer",reviewer,"--confirm",name=reviewer+"-issued.json")
        assert code==0
        current=read_head(issued)
        review=put(root,reviewer+"-review.json",submit(p,reviewer))
        review_files.extend(["--submission",str(review)])
        code,registered=run(local,"register","--head",current,"--actor",reviewer,"--at",AT,
                            "--submission",review,"--confirm",name=reviewer+"-registered.json")
        assert code==0
        current=read_head(registered)
    code,final=run(local,"finalize","--head",current,"--actor","owner","--at",AT,
                   "--confirm",*review_files)
    assert code==0
    current=read_head(final)
    report=io.read(final)["report"]
    report_file=put(root,"report.json",report)
    code,events=run(local,"export","--head",current)
    assert code==0
    package=root/"package.json"
    assert cli.main(["dossier","--plan",args[1],"--plan-pin",p["sha256"],
                     "--report",str(report_file),"--report-pin",report["sha256"],
                     "--events",str(events),"--head",current,*review_files,
                     "--out",str(package)])==0
    pack=io.read(package)
    base=["--dossier",str(package),"--dossier-pin",pack["sha256"],
          "--plan-pin",p["sha256"],"--report-pin",report["sha256"],"--head",current]
    projected=root/"projection.json"
    assert cli.main(["project",*base,"--out",str(projected)])==0
    projection=io.read(projected)
    assert projection["payload"]["current_complete_coverage_and_reviewed_support"]
    result=root/"verification.json"
    assert cli.main(["verify-projection",*base,"--projection",str(projected),
                     "--projection-pin",projection["sha256"],"--out",str(result)])==0
    assert io.read(result)["original_evidence_replayed"]
    restored=root/"restore.sqlite3"
    restore_receipt=root/"restored.json"
    assert cli.main(["restore","--plan",args[1],"--plan-pin",p["sha256"],"--db",str(restored),
                     "--head",current,"--events",str(events),"--confirm",
                     "--out",str(restore_receipt)])==0
    assert custody.export(restored,p,p["sha256"],current)==io.read(events)
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(root) not in captured.out+captured.err


def test_mutation_requires_confirmation(local):
    root,_,db,args=local
    with pytest.raises(SystemExit) as exc:
        cli.main(["create",*args,"--out",str(root/"not-created.json")])
    assert exc.value.code==2
    assert not db.exists()


def test_existing_output_refuses_before_mutation(local):
    root,p,db,args=local
    code,created=run(local,"create","--confirm")
    assert code==0
    result=cli.main(["issue",*args,"--head",custody.ZERO,"--actor","owner","--at",AT,
                     "--reviewer","s-one","--confirm","--out",str(created)])
    assert result==2
    assert custody.export(db,p,p["sha256"],custody.ZERO)["events"]==[]


def test_stale_head_refusal_does_not_publish(local):
    code,created=run(local,"create","--confirm")
    assert code==0
    first,dest=run(local,"issue","--head",custody.ZERO,"--actor","owner","--at",AT,
                   "--reviewer","s-one","--confirm")
    assert first==0
    code,stale=run(local,"issue","--head",custody.ZERO,"--actor","owner","--at",AT,
                   "--reviewer","s-two","--confirm",name="stale.json")
    assert code==2
    assert not stale.exists()


def test_output_failure_after_commit_preserves_recovery_pin(local,monkeypatch,capsys):
    root,p,db,args=local
    assert run(local,"create","--confirm")[0]==0
    capsys.readouterr()
    original=io.write
    def fail(*args):
        raise OSError("synthetic disk failure")
    monkeypatch.setattr(io,"write",fail)
    code,path=run(local,"issue","--head",custody.ZERO,"--actor","owner","--at",AT,
                  "--reviewer","s-one","--confirm")
    assert code==3
    assert not path.exists()
    output=json.loads(capsys.readouterr().out)
    assert output["output_written"] is False
    current=output["event_head_sha256"]
    assert current!=custody.ZERO
    monkeypatch.setattr(io,"write",original)
    code,exported=run(local,"export","--head",current)
    assert code==0
    assert len(io.read(exported)["events"])==1
    assert io.read(exported)["events"][0]["payload"]["data"]["reviewer"]=="s-one"


def test_change_cli_roundtrip(local):
    root,p,_,args=local
    previous=args[1]
    candidate=qual.seal(qual.PLAN,dict(p["payload"],scope=dict(
        p["payload"]["scope"],target_identity_sha256=d("different target"))))
    later=put(root,"candidate.json",candidate)
    common=["--previous",previous,"--previous-pin",p["sha256"],
            "--candidate",str(later),"--candidate-pin",candidate["sha256"]]
    result=root/"comparison.json"
    assert cli.main(["compare",*common,"--out",str(result)])==0
    receipt=io.read(result)
    verified=root/"verified-comparison.json"
    assert cli.main(["verify-change",*common,"--receipt",str(result),"--receipt-pin",
                     receipt["sha256"],"--out",str(verified)])==0
    assert io.read(verified)==receipt
