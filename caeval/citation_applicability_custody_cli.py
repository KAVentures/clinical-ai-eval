"""Offline custody, requalification and dossier commands.

Mutations require an externally retained current event head and an explicitly
declared actor/time. Local actor strings are not authentication. Raw packet
and dossier files must remain within approved private custody.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_applicability_custody as custody
from . import citation_applicability_change as change
from . import citation_applicability_dossier as dossier


def _plan_args(p):
    p.add_argument("--plan",required=True)
    p.add_argument("--plan-pin",required=True)


def _db_args(p,head=True):
    _plan_args(p)
    p.add_argument("--db",required=True)
    if head:
        p.add_argument("--head",required=True)


def _mutation(p):
    _db_args(p)
    p.add_argument("--actor",required=True)
    p.add_argument("--at",required=True)
    p.add_argument("--confirm",action="store_true",required=True)


def _review_args(p):
    p.add_argument("--submission",action="append",default=[])


def _dossier_pins(p):
    p.add_argument("--plan-pin",required=True)
    p.add_argument("--report-pin",required=True)
    p.add_argument("--head",required=True)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    create=subs.add_parser("create")
    _db_args(create,False)
    create.add_argument("--confirm",action="store_true",required=True)
    export=subs.add_parser("export")
    _db_args(export)
    restore=subs.add_parser("restore")
    _db_args(restore)
    restore.add_argument("--events",required=True)
    restore.add_argument("--confirm",action="store_true",required=True)
    for name in ("issue","register","withdraw","finalize","invalidate"):
        cmd=subs.add_parser(name)
        _mutation(cmd)
        if name in ("issue","withdraw"):
            cmd.add_argument("--reviewer",required=True)
        if name=="register":
            cmd.add_argument("--submission",required=True)
        if name=="finalize":
            _review_args(cmd)
        if name in ("withdraw","invalidate"):
            cmd.add_argument("--reason",choices=sorted(custody.REASONS),required=True)
            cmd.add_argument("--basis-pin",required=True)
    for name in ("compare","verify-change"):
        cmd=subs.add_parser(name)
        cmd.add_argument("--previous",required=True)
        cmd.add_argument("--previous-pin",required=True)
        cmd.add_argument("--candidate",required=True)
        cmd.add_argument("--candidate-pin",required=True)
        if name=="verify-change":
            cmd.add_argument("--receipt",required=True)
            cmd.add_argument("--receipt-pin",required=True)
    build=subs.add_parser("dossier")
    _plan_args(build)
    build.add_argument("--report",required=True)
    build.add_argument("--report-pin",required=True)
    build.add_argument("--events",required=True)
    build.add_argument("--head",required=True)
    _review_args(build)
    for name in ("verify-dossier","project","verify-projection"):
        cmd=subs.add_parser(name)
        _dossier_pins(cmd)
        cmd.add_argument("--dossier",required=True)
        cmd.add_argument("--dossier-pin",required=True)
        if name=="verify-projection":
            cmd.add_argument("--projection",required=True)
            cmd.add_argument("--projection-pin",required=True)
    inspect=subs.add_parser("inspect-projection")
    inspect.add_argument("--projection",required=True)
    inspect.add_argument("--projection-pin",required=True)
    for name,cmd in subs.choices.items():
        cmd.add_argument("--out",required=True)
    return p


def _events(path):
    value=io.read(path)
    # Accept either a literal event array or an exact export wrapper.
    if isinstance(value,dict):
        qual.fields(value,("events","checkpoint"))
        return value["events"]
    return value


def _reviews(paths):
    qual.require(len(paths)<=4,"too many review artifacts")
    return [io.read(path) for path in paths]


def _execute(a):
    action=a.action
    if action in ("compare","verify-change"):
        args=(io.read(a.previous),a.previous_pin,io.read(a.candidate),a.candidate_pin)
        if action=="compare":
            return change.compare(*args)
        return change.verify(*args,io.read(a.receipt),a.receipt_pin)
    if action=="inspect-projection":
        return dossier.inspect_projection(io.read(a.projection),a.projection_pin)
    if action in ("verify-dossier","project","verify-projection"):
        package=io.read(a.dossier)
        pins={"plan_pin":a.plan_pin,"report_pin":a.report_pin,"head":a.head}
        if action=="verify-dossier":
            return dossier.verify(package,a.dossier_pin,**pins)
        if action=="project":
            return dossier.project(package,a.dossier_pin,**pins)
        return dossier.verify_projection(io.read(a.projection),a.projection_pin,
                                         package,a.dossier_pin,**pins)
    plan=io.read(a.plan)
    pin=a.plan_pin
    if action=="dossier":
        return dossier.build(plan,pin,_reviews(a.submission),io.read(a.report),
                             a.report_pin,_events(a.events),a.head)
    if action=="create":
        return custody.create(a.db,plan,pin)
    if action=="restore":
        return custody.restore(a.db,plan,pin,_events(a.events),a.head)
    if action=="export":
        return custody.export(a.db,plan,pin,a.head)
    if action=="issue":
        return custody.issue(a.db,plan,pin,a.head,a.actor,a.reviewer,a.at)
    if action=="register":
        return custody.register(a.db,plan,pin,a.head,a.actor,a.at,io.read(a.submission))
    if action=="withdraw":
        return custody.withdraw(a.db,plan,pin,a.head,a.actor,a.reviewer,a.at,a.reason,a.basis_pin)
    if action=="finalize":
        return custody.finalize(a.db,plan,pin,a.head,a.actor,a.at,_reviews(a.submission))
    if action=="invalidate":
        return custody.invalidate(a.db,plan,pin,a.head,a.actor,a.at,a.reason,a.basis_pin)
    raise qual.QualificationError("unknown action")


def _metadata(result):
    if "checkpoint" in result:
        receipt=result["checkpoint"]
        return {"sha256":receipt["sha256"],
                "event_head_sha256":receipt["payload"]["event_head_sha256"]}
    if result.get("schema")==custody.CHECKPOINT:
        return {"sha256":result["sha256"],"event_head_sha256":result["payload"]["event_head_sha256"]}
    if "sha256" in result:
        return {"sha256":result["sha256"]}
    return {"projection_sha256":result["projection_sha256"]}


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        # Refuse known output conflicts before changing custody. This check is
        # only advisory; exclusive output publication remains authoritative.
        from pathlib import Path
        target=Path(a.out)
        qual.require(not target.exists() and not target.is_symlink(),
                     "output destination already exists")
        result=_execute(a)
    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error,RecursionError):
        print("Citation custody operation refused; inspect private inputs.",file=sys.stderr)
        return 2
    metadata=_metadata(result)
    try:
        io.write(a.out,result)
    except (ValueError,TypeError,OSError,RecursionError):
        # The DB mutation may already be committed. Print only independently
        # retainable recovery pins, never raw packets or clinical content.
        print(json.dumps(dict(metadata,output_written=False),sort_keys=True))
        print("Output failed; custody may be committed. Retain the reported head "
              "and export the committed ledger before another mutation.",file=sys.stderr)
        return 3
    print(json.dumps(dict(metadata,output_written=True),sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
