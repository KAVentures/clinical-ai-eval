"""Inspect installed detached citation research operator interfaces only."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_workflow_capabilities as capabilities


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("inspect", "verify"):
        command = sub.add_parser(action)
        command.add_argument("--out", required=True)
        if action == "verify":
            command.add_argument("--receipt", required=True)
            command.add_argument("--receipt-pin", required=True)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        if args.action == "inspect":
            value = capabilities.inspect()
        else:
            qual.digest(args.receipt_pin)
            value = capabilities.verify(private.read_private_file(args.receipt), args.receipt_pin)
        private.write_private_file(args.out, value)
    except (ValueError, KeyError, TypeError, OSError, ImportError, AttributeError, RecursionError):
        print("Detached interface inventory refused; inspect installed software.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": value["schema"], "sha256": value["sha256"],
                      "software_inventory_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
