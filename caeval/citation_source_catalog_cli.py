"""Offline retained source catalog interface. No network retrieval is performed."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_source_catalog as catalog


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    freeze=subs.add_parser("freeze")
    freeze.add_argument("--spec",required=True)
    for name in ("extract","match","verify"):
        cmd=subs.add_parser(name)
        cmd.add_argument("--catalog",required=True)
        cmd.add_argument("--catalog-pin",required=True)
        cmd.add_argument("--documents",required=True)
        if name=="extract":
            cmd.add_argument("--source-id",action="append",default=[])
        else:
            cmd.add_argument("--plan",required=True)
            cmd.add_argument("--plan-pin",required=True)
            cmd.add_argument("--source-policy-pin",required=True)
        if name=="verify":
            cmd.add_argument("--receipt",required=True)
            cmd.add_argument("--receipt-pin",required=True)
    for cmd in subs.choices.values():
        cmd.add_argument("--out",required=True)
    return p


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        if a.action=="freeze":
            result=catalog.freeze(io.read(a.spec))
        else:
            snapshot=io.read(a.catalog)
            retained=io.read(a.documents)
            if a.action=="extract":
                result=catalog.extract(snapshot,a.catalog_pin,retained,a.source_id)
            else:
                args=(io.read(a.plan),a.plan_pin,snapshot,a.catalog_pin,retained,a.source_policy_pin)
                if a.action=="match":
                    result=catalog.match(*args)
                else:
                    result=catalog.verify(*args,io.read(a.receipt),a.receipt_pin)
        io.write(a.out,result)
        status={"research_only":True}
        if "sha256" in result:
            status.update(schema=result["schema"],sha256=result["sha256"])
        else:
            status["extracted_source_count"]=len(result["sources"])
        print(json.dumps(status,sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Source catalog operation refused; inspect private inputs.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
