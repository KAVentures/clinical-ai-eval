"""Private reviewer projection of an independently replayed detached dossier."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_workflow_cli as dossier
from . import citation_retained_detached_workflow_plan as plan
from . import citation_retained_detached_workflow_review as review


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("review", "verify"):
        command = sub.add_parser(action)
        command.add_argument("--plan", required=True)
        command.add_argument("--plan-pin", required=True)
        command.add_argument("--dossier-dir", required=True)
        command.add_argument("--index-pin", required=True)
        command.add_argument("--out", required=True)
        if action == "verify":
            command.add_argument("--receipt", required=True)
            command.add_argument("--receipt-pin", required=True)
    return p


def _execute(args):
    qual.digest(args.plan_pin)
    qual.digest(args.index_pin)
    prior = None
    if args.action == "verify":
        qual.digest(args.receipt_pin)
        prior = private.read_private_file(args.receipt)
        p = qual.open_envelope(prior, review.SCHEMA, args.receipt_pin)
        qual.require(p["workflow_index_sha256"] == args.index_pin and
                     p["workflow_plan_sha256"] == args.plan_pin,
                     "review receipt belongs to different dossier")
        for flag in review.FLAGS:
            qual.require(p[flag] is False, "review receipt claims unestablished authority")
    frozen = private.read_private_file(args.plan)
    plan.open_plan(frozen, args.plan_pin)
    index, files = dossier._read_dossier(args.dossier_dir, args.index_pin, frozen, args.plan_pin)
    values = (index, args.index_pin, frozen, args.plan_pin, files)
    if prior is None:
        return review.review(*values)
    return review.verify(*values, prior, args.receipt_pin)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        value = _execute(args)
        private.write_private_file(args.out, value)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached dossier review refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": value["schema"], "sha256": value["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
