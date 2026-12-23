"""Private offline research controls for citation evaluation.

The commands do not execute clinical models or authorize deployment.
They reuse canonical frozen cohort, evaluator and reference artifacts.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_research_separation as separation
from . import citation_screening_policy as routing
from . import citation_evaluator_version_monitor as monitor


def _args(parser,names):
    for name in names:
        parser.add_argument("--"+name,required=True)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("split-freeze","split-report","split-verify"):
        cmd=subs.add_parser(name)
        _args(cmd,("cohort-design","cohort-pin","out"))
        if name=="split-freeze":
            _args(cmd,("spec",))
        else:
            _args(cmd,("design","design-pin","access","attestations","as-of"))
        if name=="split-verify":
            _args(cmd,("receipt","receipt-pin"))
    for name in ("policy-freeze","policy-report","policy-verify"):
        cmd=subs.add_parser(name)
        _args(cmd,("plan","plan-pin","comparison","comparison-pin","out"))
        if name=="policy-freeze":
            _args(cmd,("spec",))
        else:
            _args(cmd,("design","design-pin","outputs","submissions","reference","reference-pin"))
        if name=="policy-verify":
            _args(cmd,("receipt","receipt-pin"))
    cmd=subs.add_parser("monitor-freeze")
    _args(cmd,("spec","out"))
    for name in ("monitor-observe","monitor-report","monitor-verify"):
        cmd=subs.add_parser(name)
        _args(cmd,("baseline","baseline-pin","out"))
        if name=="monitor-observe":
            _args(cmd,("observation",))
        else:
            _args(cmd,("observations","as-of"))
        if name=="monitor-verify":
            _args(cmd,("receipt","receipt-pin"))
    return p


def _execute(a):
    if a.action.startswith("split-"):
        common=(io.read(a.cohort_design),a.cohort_pin)
        if a.action=="split-freeze":
            return separation.freeze(*common,io.read(a.spec))
        args=(*common,io.read(a.design),a.design_pin,io.read(a.access),
              io.read(a.attestations),a.as_of)
        if a.action=="split-report":
            return separation.report(*args)
        return separation.verify(*args,io.read(a.receipt),a.receipt_pin)
    if a.action.startswith("policy-"):
        common=(io.read(a.plan),a.plan_pin,io.read(a.comparison),a.comparison_pin)
        if a.action=="policy-freeze":
            return routing.freeze(*common,io.read(a.spec))
        args=(*common,io.read(a.design),a.design_pin,io.read(a.outputs),
              io.read(a.submissions),io.read(a.reference),a.reference_pin)
        if a.action=="policy-report":
            return routing.report(*args)
        return routing.verify(*args,io.read(a.receipt),a.receipt_pin)
    if a.action=="monitor-freeze":
        return monitor.freeze(io.read(a.spec))
    common=(io.read(a.baseline),a.baseline_pin)
    if a.action=="monitor-observe":
        return monitor.observe(*common,io.read(a.observation))
    args=(*common,io.read(a.observations),a.as_of)
    if a.action=="monitor-report":
        return monitor.report(*args)
    if a.action=="monitor-verify":
        return monitor.verify(*args,io.read(a.receipt),a.receipt_pin)
    raise qual.QualificationError("unknown research control command")


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=_execute(a)
        io.write(a.out,result)
        print(json.dumps({"schema":result["schema"],"sha256":result["sha256"],
                          "research_only":True},sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Citation research control refused; inspect private inputs.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
