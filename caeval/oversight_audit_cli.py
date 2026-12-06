"""Standalone, offline trusted-operator CLI for protected physician audits."""
import argparse
import json
import math
import os
import stat
import sys
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_atomic_publish as publication

MAX_BYTES = 32 * 1024 * 1024


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise audit.AuditError("duplicate JSON key")
        result[key] = value
    return result


def _constant(_value):
    raise audit.AuditError("nonfinite JSON value")


def _finite_float(value):
    """Reject overflow from ordinary JSON exponent notation."""
    result = float(value)
    if not math.isfinite(result):
        raise audit.AuditError("nonfinite JSON value")
    return result


def _decode_json(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                      parse_constant=_constant, parse_float=_finite_float)


def _open_input(path, flags):
    """Transfer descriptor ownership only after fdopen succeeds."""
    fd = os.open(path, flags)
    try:
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _read(path):
    """Reject non-regular inputs and oversized files; trusted local directory."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with _open_input(path, flags) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise audit.AuditError("invalid input file")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise audit.AuditError("input file too large")
    return _decode_json(data)


def _write(path, value):
    """Publish complete private JSON without overwriting existing evidence.

    A directory-sync error after publication may leave a complete final
    file. Verify its independently expected digest before adoption; do
    not overwrite it. A hard interruption may leave an unpublished
    private temporary file, not a partial final destination.
    """
    data = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True,
                       allow_nan=False) + "\n").encode("ascii")
    if len(data) > MAX_BYTES:
        raise audit.AuditError("output exceeds limit")
    publication.publish_bytes(path, data, prefix=".audit-unpublished-")


def _seed_file(path):
    seed = _read(path)
    if not isinstance(seed, dict) or set(seed) != {"seed_hex"}:
        raise audit.AuditError("invalid seed document")
    return seed["seed_hex"]


def _plan_options(parser):
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--plan-sha256", required=True)


def _draw_options(parser):
    _plan_options(parser)
    parser.add_argument("--draw", required=True, type=Path)
    parser.add_argument("--draw-sha256", required=True)


def _output(parser):
    parser.add_argument("--output", required=True, type=Path)


def _inputs(args):
    return (_read(args.plan), args.plan_sha256,
            _read(args.draw), args.draw_sha256)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Research-only protected finite-frame physician audit")
    sub = parser.add_subparsers(dest="command", required=True)

    commitment = sub.add_parser("commit-seed")
    commitment.add_argument("--seed", required=True, type=Path)
    _output(commitment)

    freeze = sub.add_parser("freeze")
    freeze.add_argument("--spec", required=True, type=Path)
    _output(freeze)

    draw = sub.add_parser("draw")
    _plan_options(draw)
    draw.add_argument("--seed", required=True, type=Path)
    _output(draw)

    packet = sub.add_parser("packet")
    _draw_options(packet)
    packet.add_argument("--reviewer", required=True)
    packet.add_argument("--reviews", type=Path)
    _output(packet)

    analyze = sub.add_parser("analyze")
    _draw_options(analyze)
    analyze.add_argument("--reviews", required=True, type=Path)
    _output(analyze)

    verify = sub.add_parser("verify")
    _draw_options(verify)
    verify.add_argument("--reviews", required=True, type=Path)
    verify.add_argument("--report", required=True, type=Path)
    verify.add_argument("--report-sha256", required=True)

    budgets = sub.add_parser("compare-budgets")
    _plan_options(budgets)
    budgets.add_argument("--seed", required=True, type=Path)
    budgets.add_argument("--policies", required=True, type=Path)
    _output(budgets)
    return parser


def run(args):
    command = args.command
    if command == "commit-seed":
        return {"seed_commitment": audit.seed_commitment(_seed_file(args.seed))}
    if command == "freeze":
        return audit.freeze(_read(args.spec))
    if command == "draw":
        return audit.draw(_read(args.plan), args.plan_sha256,
                          _seed_file(args.seed))
    if command == "packet":
        return audit.review_packet(*_inputs(args), args.reviewer,
                                   _read(args.reviews) if args.reviews else None)
    if command == "analyze":
        return audit.analyze(*_inputs(args), _read(args.reviews))
    if command == "verify":
        return {"verified": audit.verify_report(
            *_inputs(args), _read(args.reviews), _read(args.report),
            args.report_sha256)}
    if command == "compare-budgets":
        return audit.compare_fixed_budgets(
            _read(args.plan), args.plan_sha256, _seed_file(args.seed),
            _read(args.policies))
    raise audit.AuditError("unsupported operation")


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified")
        else:
            _write(args.output, result)
            if "sha256" in result:
                print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        # Do not echo paths, clinical identifiers, malformed source JSON,
        # exception details or other sensitive material into console logs.
        print("Protected audit operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
