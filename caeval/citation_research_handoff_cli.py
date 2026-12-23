"""Private offline supplemental citation evidence handoff commands."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_research_handoff as handoff


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    freeze=subs.add_parser("freeze")
    freeze.add_argument("--plan",required=True)
    freeze.add_argument("--plan-pin",required=True)
    freeze.add_argument("--spec",required=True)
    freeze.add_argument("--out",required=True)
    for name in ("report","verify"):
        cmd=subs.add_parser(name)
        for key in ("design","design-pin","dossier","dossier-pin","plan-pin",
                    "reference-pin","head","supplements","out"):
            cmd.add_argument("--"+key,required=True)
        if name=="verify":
            cmd.add_argument("--receipt",required=True)
            cmd.add_argument("--receipt-pin",required=True)
    return p


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        if a.action=="freeze":
            result=handoff.freeze(io.read(a.plan),a.plan_pin,io.read(a.spec))
        else:
            args=(io.read(a.design),a.design_pin,io.read(a.dossier),a.dossier_pin)
            kwargs={"plan_pin":a.plan_pin,"reference_pin":a.reference_pin,"head":a.head,
                    "supplements":io.read(a.supplements)}
            if a.action=="report":
                result=handoff.report(*args,**kwargs)
            else:
                result=handoff.verify(*args,io.read(a.receipt),a.receipt_pin,**kwargs)
        io.write(a.out,result)
        print(json.dumps({"schema":result["schema"],"sha256":result["sha256"],
                          "research_only":True},sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Citation handoff operation refused; inspect private inputs.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
