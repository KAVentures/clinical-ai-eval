"""Local file CLI for fixed-roster citation cohort research."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_applicability_cohort as cohort


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    design = commands.add_parser("design")
    design.add_argument("--spec", required=True)
    design.add_argument("--out", required=True)
    for name in ("inventory", "report", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("--design", required=True)
        sub.add_argument("--design-pin", required=True)
        if name == "inventory":
            sub.add_argument("--cells", required=True)
        else:
            sub.add_argument("--inventory", required=True)
            sub.add_argument("--inventory-pin", required=True)
            sub.add_argument("--evidence", required=True)
        if name == "verify":
            sub.add_argument("--report", required=True)
            sub.add_argument("--report-pin", required=True)
        else:
            sub.add_argument("--out", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "design":
            result = cohort.freeze_design(io.read(a.spec))
        else:
            design = io.read(a.design)
            if a.action == "inventory":
                result = cohort.freeze_inventory(design, a.design_pin, io.read(a.cells))
            else:
                args = (design, a.design_pin, io.read(a.inventory), a.inventory_pin,
                        io.read(a.evidence))
                if a.action == "report":
                    result = cohort.report(*args)
                else:
                    result = cohort.verify(*args, io.read(a.report), a.report_pin)
        if a.action != "verify":
            io.write(a.out, result)
        print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                          "research_only": True}, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Citation cohort operation refused; inspect private inputs.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
