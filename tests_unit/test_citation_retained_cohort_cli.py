"""Private offline CLI acceptance for matched and protected retained evidence."""
import json

import pytest

from caeval import citation_applicability_cli as io
from caeval import citation_evaluator_cohort_retained_cli as cli
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set, spec
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


class PrivateFiles:
    def __init__(self, path):
        self.path = path
        path.chmod(0o700)

    def put(self, name, value):
        path = self.path / (name + ".json")
        io.write(path, value)
        return str(path)

    def run(self, action, args, name=None):
        path = self.path / ((name or action) + ".json")
        assert cli.main([action, *map(str, args), "--out", str(path)]) == 0
        return str(path), io.read(path)

    def fail(self, action, args, name):
        path = self.path / (name + ".json")
        assert cli.main([action, *map(str, args), "--out", str(path)]) == 2
        assert not path.exists()

    def pin(self, name, artifact, pin_flag=None):
        return ["--"+name, self.put(name, artifact),
                "--"+(pin_flag or name+"-pin"), artifact["sha256"]]


def test_reference_free_cli_roundtrip(tmp_path,capsys):
    fs = PrivateFiles(tmp_path)
    common, plans, evidence = setup()
    cd,cp,inv,ip,ed,ep,rd,rp = common
    base = [*fs.pin("cohort-design",cd,"cohort-pin"),
            *fs.pin("evaluator-design",ed,"evaluator-pin")]
    dp, frozen = fs.run("freeze",[*base,"--spec",fs.put("spec",spec())])
    assert frozen == rd
    scoped = [*base,*fs.pin("inventory",inv),"--design",dp,"--design-pin",rp]
    row = plans[0]
    _, child = fs.run("child-design",[*scoped,"--unit",row["unit_id"],"--arm",row["arm_id"],
                                      "--plan",fs.put("child-plan",row["plan"])])
    assert child == retained.child_design(*common,row["unit_id"],row["arm_id"],row["plan"])
    attempts = [attempt_set(common,row,omit=(0,))]
    inputs = [*scoped,"--plans",fs.put("plans",plans),"--attempt-sets",fs.put("attempts",attempts)]
    lp, lock = fs.run("lock",inputs)
    assert lock == retained.lock(*common,plans,attempts)
    locked = [*inputs,"--lock-receipt",lp,"--lock-pin",lock["sha256"]]
    _, checked = fs.run("verify-lock",locked)
    assert checked == lock
    args = [*locked,"--evidence",fs.put("evidence",evidence)]
    out, result = fs.run("report",args)
    assert result["payload"]["overall"]["reference_status_counts"]["reference_full_roster"] == 5
    _, verified = fs.run("verify",[*args,"--receipt",out,"--receipt-pin",result["sha256"]])
    assert verified == result
    assert cli.main(["report",*args,"--out",out]) == 2
    assert io.read(out) == result
    captured = capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
    for line in captured.out.splitlines():
        assert json.loads(line)["research_only"] is True


def test_reference_free_cli_rejects_modified_attempts(tmp_path):
    fs = PrivateFiles(tmp_path)
    common,plans,evidence=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    base=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
          *fs.pin("evaluator-design",ed,"evaluator-pin"),*fs.pin("design",rd)]
    attempts=[attempt_set(common,plans[0])]
    plans_path=fs.put("plans",plans)
    lp,lock=fs.run("lock",[*base,"--plans",plans_path,"--attempt-sets",fs.put("attempts",attempts)])
    attempts[0]["evaluators"][1]["attempts"][0]["raw_response"]+=" "
    changed=fs.put("changed-attempts",attempts)
    fs.fail("verify-lock",[*base,"--plans",plans_path,"--attempt-sets",changed,
                           "--lock-receipt",lp,"--lock-pin",lock["sha256"]],"refused")


def test_historical_lock_change_cli(tmp_path):
    fs=PrivateFiles(tmp_path)
    common,plans,evidence=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    base=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
          *fs.pin("evaluator-design",ed,"evaluator-pin"),*fs.pin("design",rd)]
    first=retained.lock(*common,plans,[])
    attempts=[attempt_set(common,plans[0])]
    second=retained.lock(*common,plans,attempts)
    previous={"plans":plans,"attempt_sets":[],"receipt":first,"receipt_sha256":first["sha256"]}
    current={"plans":plans,"attempt_sets":attempts,"receipt":second,"receipt_sha256":second["sha256"]}
    args=[*base,"--previous",fs.put("previous",previous),"--current",fs.put("current",current)]
    path,receipt=fs.run("compare-locks",args)
    assert not receipt["payload"]["same_lock"]
    assert not receipt["payload"]["previous_lock_superseded"]
    _,verified=fs.run("verify-change",[*args,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert receipt==verified


def test_protected_cli_roundtrip(tmp_path,capsys):
    fs=PrivateFiles(tmp_path)
    common,plans,attempts,evidence,audit=protected_setup()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=common
    access,attestations,as_of,separation,sep_pin=audit
    base=[*fs.pin("cohort-design",cd,"cohort-pin"),
          *fs.pin("split",split),*fs.pin("evaluator-design",ed,"evaluator-pin"),
          *fs.pin("policy-design",pd,"policy-pin"),*fs.pin("retained-design",rd,"retained-pin")]
    path,frozen=fs.run("protected-freeze",base)
    assert frozen==design
    scoped=[*base,*fs.pin("inventory",inv),"--design",path,"--design-pin",dp]
    p=plans[0]
    _,child=fs.run("protected-child-design",[*scoped,"--unit",p["unit_id"],"--arm",p["arm_id"],
                                            "--plan",fs.put("plan",p["plan"])])
    assert child==protected.child_design(*common,p["unit_id"],p["arm_id"],p["plan"])
    inputs=[*scoped,"--plans",fs.put("plans",plans),"--attempt-sets",fs.put("attempts",attempts)]
    lp,lock=fs.run("protected-lock",inputs)
    locked=[*inputs,"--lock-receipt",lp,"--lock-pin",lock["sha256"]]
    _,verified=fs.run("protected-verify-lock",locked)
    assert verified==lock
    args=[*locked,"--evidence",fs.put("evidence",evidence),"--access",fs.put("access",access),
          "--attestations",fs.put("attestations",attestations),"--as-of",as_of,
          "--separation-receipt",fs.put("separation",separation),"--separation-pin",sep_pin]
    path,result=fs.run("protected-report",args)
    assert result["payload"]["protected_planned_cell_count"]==2
    assert not result["payload"]["qualification_and_external_pooled"]
    _,checked=fs.run("protected-verify",[*args,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert checked==result
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


@pytest.mark.parametrize("name",["plans","attempt-sets"])
def test_protected_cli_rejects_development_cells(tmp_path,name):
    fs=PrivateFiles(tmp_path)
    common,plans,attempts,evidence,audit=protected_setup()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=common
    base=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
          *fs.pin("split",split),*fs.pin("evaluator-design",ed,"evaluator-pin"),
          *fs.pin("policy-design",pd,"policy-pin"),*fs.pin("retained-design",rd,"retained-pin"),
          *fs.pin("design",design)]
    (plans if name=="plans" else attempts).append({"unit_id":"one","arm_id":"a"})
    fs.fail("protected-lock",[*base,"--plans",fs.put("plans",plans),
                              "--attempt-sets",fs.put("attempts",attempts)],"refused")
