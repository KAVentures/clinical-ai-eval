"""Offline matched citation evaluator cohort CLI."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_evaluator_cohort as study


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("freeze","child-design","report","verify"):
        cmd=subs.add_parser(name)
        cmd.add_argument("--cohort-design",required=True)
        cmd.add_argument("--cohort-pin",required=True)
        if name=="freeze":
            cmd.add_argument("--evaluator-spec",required=True)
        else:
            cmd.add_argument("--inventory",required=True)
            cmd.add_argument("--inventory-pin",required=True)
            cmd.add_argument("--design",required=True)
            cmd.add_argument("--design-pin",required=True)
        if name=="child-design":
            cmd.add_argument("--unit",required=True)
            cmd.add_argument("--arm",required=True)
            cmd.add_argument("--plan",required=True)
        if name in ("report","verify"):
            cmd.add_argument("--evidence",required=True)
            cmd.add_argument("--outputs-by-cell",required=True)
        if name=="verify":
            cmd.add_argument("--receipt",required=True)
            cmd.add_argument("--receipt-pin",required=True)
        cmd.add_argument("--out",required=True)
    return p


def _execute(a):
    original=io.read(a.cohort_design)
    pin=a.cohort_pin
    if a.action=="freeze":
        return study.freeze(original,pin,io.read(a.evaluator_spec))
    inventory=io.read(a.inventory)
    design=io.read(a.design)
    if a.action=="child-design":
        return study.child_design(original,pin,design,a.design_pin,inventory,a.inventory_pin,
                                  a.unit,a.arm,io.read(a.plan))
    args=(original,pin,inventory,a.inventory_pin,design,a.design_pin,
          io.read(a.evidence),io.read(a.outputs_by_cell))
    if a.action=="report":
        return study.report(*args)
    return study.verify(*args,io.read(a.receipt),a.receipt_pin)


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=_execute(a)
        io.write(a.out,result)
        print(json.dumps({"schema":result["schema"],"sha256":result["sha256"],
                          "research_only":True},sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Citation evaluator cohort operation refused; inspect private inputs.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
