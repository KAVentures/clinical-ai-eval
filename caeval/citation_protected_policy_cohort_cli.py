"""Private offline protected-partition policy study CLI."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_protected_policy_cohort as study


def _args(command,names):
    for name in names:
        command.add_argument("--"+name,required=True)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("freeze","child-design","report","verify"):
        command=subs.add_parser(name)
        _args(command,("cohort-design","cohort-pin","split","split-pin",
                       "evaluator-design","evaluator-pin","out"))
        if name=="freeze":
            _args(command,("policy-spec",))
        else:
            _args(command,("design","design-pin","inventory","inventory-pin"))
        if name=="child-design":
            _args(command,("unit","arm","plan"))
        if name in ("report","verify"):
            _args(command,("evidence","outputs-by-cell","access","attestations","as-of",
                           "separation-receipt","separation-receipt-pin"))
        if name=="verify":
            _args(command,("receipt","receipt-pin"))
    return p


def _execute(a):
    original=io.read(a.cohort_design)
    split=io.read(a.split)
    evaluator=io.read(a.evaluator_design)
    common=(original,a.cohort_pin,split,a.split_pin,evaluator,a.evaluator_pin)
    if a.action=="freeze":
        return study.freeze(*common,io.read(a.policy_spec))
    design=io.read(a.design)
    inventory=io.read(a.inventory)
    if a.action=="child-design":
        return study.child_design(*common,design,a.design_pin,inventory,a.inventory_pin,
                                  a.unit,a.arm,io.read(a.plan))
    args=(original,a.cohort_pin,inventory,a.inventory_pin,split,a.split_pin,
          evaluator,a.evaluator_pin,design,a.design_pin,io.read(a.evidence),
          io.read(a.outputs_by_cell),io.read(a.access),io.read(a.attestations),a.as_of,
          io.read(a.separation_receipt),a.separation_receipt_pin)
    if a.action=="report":
        return study.report(*args)
    if a.action=="verify":
        return study.verify(*args,io.read(a.receipt),a.receipt_pin)
    raise qual.QualificationError("unknown protected policy command")


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=_execute(a)
        io.write(a.out,result)
        if "sha256" in result:
            status={"schema":result["schema"],"sha256":result["sha256"]}
        else:
            status={"comparison_sha256":result["comparison"]["sha256"],
                    "policy_sha256":result["policy"]["sha256"]}
        print(json.dumps(dict(status,research_only=True),sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Protected policy study refused; inspect private inputs.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
