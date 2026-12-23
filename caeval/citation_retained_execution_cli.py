"""Private offline retained execution binding and matched cohort replay."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_retained_execution as retained


def _args(p,names):
    for name in names:
        p.add_argument("--"+name,required=True)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("freeze-policy","freeze-input","freeze-execution"):
        cmd=subs.add_parser(name)
        _args(cmd,("spec","out"))
    for name in ("bind","verify-binding"):
        cmd=subs.add_parser(name)
        _args(cmd,("plan","plan-pin","input","input-pin","policy","policy-pin",
                   "execution","execution-pin","out"))
        if name=="verify-binding":
            _args(cmd,("receipt","receipt-pin"))
    for name in ("cohort-report","cohort-verify"):
        cmd=subs.add_parser(name)
        _args(cmd,("cohort-design","cohort-pin","inventory","inventory-pin",
                   "evidence","policy","policy-pin","proofs","out"))
        if name=="cohort-verify":
            _args(cmd,("receipt","receipt-pin"))
    return p


def _execute(a):
    action=a.action
    if action=="freeze-policy":
        return retained.freeze_policy(io.read(a.spec))
    if action=="freeze-input":
        return retained.freeze_input(io.read(a.spec))
    if action=="freeze-execution":
        return retained.freeze_execution(io.read(a.spec))
    if action in ("bind","verify-binding"):
        args=(io.read(a.plan),a.plan_pin,io.read(a.input),a.input_pin,
              io.read(a.policy),a.policy_pin,io.read(a.execution),a.execution_pin)
        if action=="bind":
            return retained.bind(*args)
        return retained.verify_binding(*args,io.read(a.receipt),a.receipt_pin)
    args=(io.read(a.cohort_design),a.cohort_pin,io.read(a.inventory),a.inventory_pin,
          io.read(a.evidence),io.read(a.policy),a.policy_pin,io.read(a.proofs))
    if action=="cohort-report":
        return retained.report(*args)
    if action=="cohort-verify":
        return retained.verify(*args,io.read(a.receipt),a.receipt_pin)
    raise qual.QualificationError("unknown retained execution command")


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=_execute(a)
        io.write(a.out,result)
        print(json.dumps({"schema":result["schema"],"sha256":result["sha256"],
                          "research_only":True},sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Retained execution binding refused; inspect private inputs.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
