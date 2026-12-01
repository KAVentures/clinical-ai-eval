"""Integrated private detached metadata dossier commands.

The operator supplies one independently pinned plan. Input and output
role names are generated exclusively from that plan. No external
provider, patient input or original study transport is opened.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_workflow as workflow
from . import citation_retained_detached_workflow_plan as plan


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    freeze = sub.add_parser("freeze-plan")
    freeze.add_argument("--spec", required=True)
    freeze.add_argument("--out", required=True)
    for action in ("build", "verify"):
        command = sub.add_parser(action)
        command.add_argument("--plan", required=True)
        command.add_argument("--plan-pin", required=True)
        if action == "build":
            command.add_argument("--input-dir", required=True)
            command.add_argument("--out-dir", required=True)
        else:
            command.add_argument("--dossier-dir", required=True)
            command.add_argument("--index-pin", required=True)
            command.add_argument("--out", required=True)
    return p


def _read_inputs(path, p):
    check = plan.Preflight(p)
    values = private.read_directory(path, list(check.roles), workflow.LIMIT,
                                    order=check.order, validate=check.add)
    check.finish()
    return values


def _read_dossier(path, index_pin, plan_receipt, plan_pin):
    header = {}
    check = None

    def roles(index):
        nonlocal check
        p, payload, entries = workflow.index_header(index, index_pin, plan_receipt, plan_pin)
        header.update(entries=entries, order=workflow.member_order(p), scope=payload["scope"])
        check = plan.Preflight(p)
        return list(entries)

    def order(index):
        return header["order"]

    def validate(index, role, value):
        workflow.check_member(role, value, header["entries"])
        if role == "plan":
            workflow.structure._same(value, plan_receipt, "workflow packaged plan differs from independent plan")
        elif role in check.roles:
            check.add(role, value)
            if role == "history":
                qual.require(value["payload"]["scope"] == header["scope"],
                             "workflow history and index scopes differ")

    values = private.read_indexed_directory(path, roles, workflow.LIMIT,
                                            order_for_index=order, validate_member=validate)
    check.finish()
    index = values.pop("index")
    return index, values


def _execute(args):
    if args.action == "freeze-plan":
        return plan.freeze(private.read_private_file(args.spec))
    pin = qual.digest(args.plan_pin)
    if args.action == "verify":
        qual.digest(args.index_pin)
    plan_receipt = private.read_private_file(args.plan)
    p = plan.open_plan(plan_receipt, pin)
    if args.action == "build":
        inputs = _read_inputs(args.input_dir, p)
        index, files = workflow.build(plan_receipt, pin, inputs)
        return private.publish_indexed_directory(args.out_dir, files, index, workflow.LIMIT)
    index, files = _read_dossier(args.dossier_dir, args.index_pin, plan_receipt, pin)
    return workflow.verify(index, args.index_pin, plan_receipt, pin, files)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out_dir if args.action == "build" else args.out)
        result = _execute(args)
        if args.action != "build":
            private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached research dossier refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
