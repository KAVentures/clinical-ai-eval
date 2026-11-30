"""Private offline bounded reviewer batches and custody integration.

No remote dispatch or authentication is performed. Keep packet material,
review rows and original assembly receipts in an approved restricted vault.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_applicability_custody as custody
from . import citation_review_batches as batch


def _required(p,names):
    for name in names:
        p.add_argument("--"+name,required=True)


def _limits(p):
    p.add_argument("--max-tasks",type=int,default=64)
    p.add_argument("--max-bytes",type=int,default=8*1024*1024)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("freeze","packet","submit","assemble","verify","issue-custody","register-custody","verify-custody"):
        cmd=subs.add_parser(name)
        _required(cmd,("plan","plan-pin","out"))
        if name in ("freeze","issue-custody"):
            _required(cmd,("reviewer",))
            _limits(cmd)
        else:
            _required(cmd,("manifest","manifest-pin"))
        if name in ("packet","submit"):
            cmd.add_argument("--index",required=True,type=int)
        if name=="submit":
            _required(cmd,("batch-pin","rows"))
        if name in ("assemble","verify","register-custody","verify-custody"):
            _required(cmd,("batch-submissions",))
        if name=="verify":
            _required(cmd,("receipt","receipt-pin"))
            cmd.add_argument("--submission")
            cmd.add_argument("--submission-pin")
        if name=="verify-custody":
            _required(cmd,("events","head"))
        if name in ("issue-custody","register-custody"):
            _required(cmd,("db","head","actor","at"))
            cmd.add_argument("--confirm",required=True,action="store_true")
    return p


def _execute(a):
    plan=io.read(a.plan)
    pin=a.plan_pin
    if a.action=="freeze":
        return batch.freeze(plan,pin,a.reviewer,a.max_tasks,a.max_bytes)
    if a.action=="issue-custody":
        return custody.issue_batches(a.db,plan,pin,a.head,a.actor,a.reviewer,a.at,
                                     a.max_tasks,a.max_bytes)
    manifest=io.read(a.manifest)
    common=(plan,pin,manifest,a.manifest_pin)
    if a.action=="packet":
        return batch.packet(*common,a.index)
    if a.action=="submit":
        return batch.submit(*common,a.index,a.batch_pin,io.read(a.rows))
    items=io.read(a.batch_submissions)
    if a.action=="assemble":
        return batch.assemble(*common,items)
    if a.action=="verify":
        qual.require((a.submission is None)==(a.submission_pin is None),
                     "submission and pin must be supplied together")
        return batch.verify(*common,items,io.read(a.receipt),a.receipt_pin,
                            None if a.submission is None else io.read(a.submission),
                            a.submission_pin)
    if a.action=="verify-custody":
        events=io.read(a.events)
        if isinstance(events,dict):
            qual.fields(events,("events","checkpoint"))
            events=events["events"]
        return custody.verify_batch_registration(plan,pin,events,a.head,manifest,a.manifest_pin,items)
    if a.action=="register-custody":
        return custody.register_batches(a.db,plan,pin,a.head,a.actor,a.at,
                                        manifest,a.manifest_pin,items)
    raise qual.QualificationError("unknown batch command")


def _metadata(result):
    if "checkpoint" in result:
        checkpoint=result["checkpoint"]
        out={"checkpoint_sha256":checkpoint["sha256"],
             "event_head_sha256":checkpoint["payload"]["event_head_sha256"]}
        for field in ("manifest","assembly_receipt","submission"):
            if field in result:
                out[field+"_sha256"]=result[field]["sha256"]
        return out
    if "receipt" in result:
        submission=result["submission"]
        return {"receipt_sha256":result["receipt"]["sha256"],
                "submission_sha256":None if submission is None else submission["sha256"]}
    return {"schema":result["schema"],"sha256":result["sha256"]}


def main(argv=None):
    a=parser().parse_args(argv)
    mutating=a.action in ("issue-custody","register-custody")
    try:
        # Preflight a known publication conflict before a ledger mutation.
        # Exclusive publication is still necessary to handle races.
        dest=Path(a.out)
        qual.require(not dest.exists() and not dest.is_symlink(),
                     "output destination already exists")
        result=_execute(a)
    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error,RecursionError):
        print("Citation review batch operation refused; inspect private inputs.",file=sys.stderr)
        return 2
    metadata=_metadata(result)
    try:
        io.write(a.out,result)
    except (ValueError,TypeError,OSError,RecursionError):
        if mutating:
            print(json.dumps(dict(metadata,output_written=False),sort_keys=True))
            print("Output failed; custody may be committed. Retain the reported head "
                  "and replay the batch artifacts before another mutation.",file=sys.stderr)
            return 3
        print("Batch output publication failed.",file=sys.stderr)
        return 2
    print(json.dumps(dict(metadata,output_written=True),sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
