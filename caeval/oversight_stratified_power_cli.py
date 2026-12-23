"""Offline protected audit finite-frame power planning."""
import argparse
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_audit_cli as io
from . import oversight_stratified_power as power


def evaluate_plan(plan, expected_plan, scenarios):
    """Use a locked audit's actual stratum population and sampling allocation."""
    spec = audit.verify_plan(plan, expected_plan)
    counts = Counter(row["stratum_id"] for row in spec["frame"])
    design = [{"stratum_id": row["stratum_id"],
               "population": counts[row["stratum_id"]],
               "sample_size": row["sample_size"]} for row in spec["strata"]]
    report = power.evaluate(
        design, scenarios, Fraction(spec["alpha_basis_points"], 10_000),
        Fraction(spec["ceiling_basis_points"], 10_000))
    return audit._seal("protected-audit-stratified-power-receipt/1", {
        "audit_plan_sha256": expected_plan,
        "scenarios": scenarios,
        "power": report,
        "decision_grade": False,
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("evaluate", "verify"):
        command = sub.add_parser(name)
        io._plan_options(command)
        command.add_argument("--scenarios", type=Path, required=True)
        if name == "evaluate":
            io._output(command)
        else:
            command.add_argument("--report", type=Path, required=True)
            command.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        result = evaluate_plan(io._read(args.plan), args.plan_sha256,
                               io._read(args.scenarios))
        if args.command == "evaluate":
            io._write(args.output, result)
            print(result["sha256"])
        else:
            report = io._read(args.report)
            audit._open(report, "protected-audit-stratified-power-receipt/1",
                        args.report_sha256)
            audit._require(audit._canonical(result) == audit._canonical(report),
                           "power receipt does not replay")
            print("verified")
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Stratified power calculation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
