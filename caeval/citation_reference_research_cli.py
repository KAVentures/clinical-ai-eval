"""Private offline reference replication and evaluator comparison commands.

No external model calls are performed. Source, response, reviewer and raw
execution artifacts must remain in approved private custody. The CLI
publishes research receipts exclusively and never authorizes deployment.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_paired as paired
from . import citation_evaluator_artifacts as artifacts
from . import citation_third_reader as third
from . import citation_reviewer_agreement as agreement


def _plan(p):
    p.add_argument("--plan",required=True)
    p.add_argument("--plan-pin",required=True)


def _design(p):
    p.add_argument("--design",required=True)
    p.add_argument("--design-pin",required=True)


def _reference(p):
    p.add_argument("--submissions",required=True,help="JSON array of primary submissions")
    p.add_argument("--reference",required=True)
    p.add_argument("--reference-pin",required=True)


def _verify(p):
    p.add_argument("--receipt",required=True)
    p.add_argument("--receipt-pin",required=True)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("evaluator-design","third-design"):
        cmd=subs.add_parser(name)
        _plan(cmd)
        cmd.add_argument("--spec",required=True)
    for name in ("evaluator-packet","evaluator-output","artifact-replay","verify-artifacts"):
        cmd=subs.add_parser(name)
        _plan(cmd)
        _design(cmd)
        cmd.add_argument("--evaluator",required=True)
        if name!="evaluator-packet":
            cmd.add_argument("--packet-pin",required=True)
        if name=="evaluator-output":
            cmd.add_argument("--rows",required=True)
        if name in ("artifact-replay","verify-artifacts"):
            cmd.add_argument("--attempts",required=True)
        if name=="verify-artifacts":
            cmd.add_argument("--output",required=True)
            cmd.add_argument("--output-pin",required=True)
            _verify(cmd)
    for name in ("third-packet","third-submit"):
        cmd=subs.add_parser(name)
        _plan(cmd)
        _design(cmd)
        cmd.add_argument("--role",choices=("coverage","source"),required=True)
        if name=="third-submit":
            cmd.add_argument("--reviewer",required=True)
            cmd.add_argument("--packet-pin",required=True)
            cmd.add_argument("--rows",required=True)
    for name in ("compare","verify-comparison","paired","verify-paired","third-report",
                 "verify-third"):
        cmd=subs.add_parser(name)
        _plan(cmd)
        _design(cmd)
        _reference(cmd)
        if name in ("third-report","verify-third"):
            cmd.add_argument("--third-submissions",required=True)
        else:
            cmd.add_argument("--outputs",required=True)
        if name.startswith("verify-"):
            _verify(cmd)
    for name in ("agreement","verify-agreement"):
        cmd=subs.add_parser(name)
        _plan(cmd)
        cmd.add_argument("--submissions",required=True)
        if name.startswith("verify-"):
            _verify(cmd)
    for cmd in subs.choices.values():
        cmd.add_argument("--out",required=True)
    return p


def _execute(a):
    action=a.action
    plan=io.read(a.plan)
    pin=a.plan_pin
    if action=="evaluator-design":
        return ev.freeze(plan,pin,io.read(a.spec))
    if action=="third-design":
        return third.freeze(plan,pin,io.read(a.spec))
    if action=="agreement":
        return agreement.report(plan,pin,io.read(a.submissions))
    if action=="verify-agreement":
        return agreement.verify(plan,pin,io.read(a.submissions),io.read(a.receipt),a.receipt_pin)
    design=io.read(a.design)
    common=(plan,pin,design,a.design_pin)
    if action=="evaluator-packet":
        return ev.evaluator_packet(*common,a.evaluator)
    if action=="evaluator-output":
        return ev.freeze_output(*common,a.evaluator,a.packet_pin,io.read(a.rows))
    if action=="artifact-replay":
        return artifacts.replay(*common,a.evaluator,a.packet_pin,io.read(a.attempts))
    if action=="verify-artifacts":
        return artifacts.verify(*common,a.evaluator,a.packet_pin,io.read(a.attempts),
                                io.read(a.output),a.output_pin,io.read(a.receipt),a.receipt_pin)
    if action=="third-packet":
        return third.packet(*common,a.role)
    if action=="third-submit":
        return third.submit(*common,a.role,a.reviewer,a.packet_pin,io.read(a.rows))
    reviews=io.read(a.submissions)
    reference=io.read(a.reference)
    reference_pin=a.reference_pin
    if action in ("third-report","verify-third"):
        args=(*common,reviews,reference,reference_pin,io.read(a.third_submissions))
        if action=="third-report":
            return third.report(*args)
        return third.verify(*args,io.read(a.receipt),a.receipt_pin)
    args=(*common,io.read(a.outputs),reviews,reference,reference_pin)
    if action=="compare":
        return ev.compare(*args)
    if action=="verify-comparison":
        return ev.verify(*args,io.read(a.receipt),a.receipt_pin)
    if action=="paired":
        return paired.report(*args)
    if action=="verify-paired":
        return paired.verify(*args,io.read(a.receipt),a.receipt_pin)
    raise qual.QualificationError("unknown research command")


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=_execute(a)
        io.write(a.out,result)
        if "sha256" in result:
            status={"schema":result["schema"],"sha256":result["sha256"]}
        else:
            status={"output_sha256":result["output"]["sha256"],
                    "receipt_sha256":result["receipt"]["sha256"]}
        print(json.dumps(dict(status,research_only=True),sort_keys=True))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print("Citation reference research operation refused; inspect private inputs.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
