"""Offline restricted protected research replay workbench."""
import argparse
import sys
from pathlib import Path

from . import oversight_replay_batch as batch
from . import oversight_replay_registry as registry
from . import oversight_replay_package as package
from . import oversight_replay_io as io
from . import oversight_replay_rehearsal as rehearsal


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io.read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("registry", "registry-v2", "object-digest", "freeze", "prepare-inputs", "freeze-inputs", "run",
                 "verify-report", "package", "verify-package", "index",
                 "compare", "verify-progress", "rehearse", "verify-rehearsal"):
        cmd = sub.add_parser(name)
        if name == "object-digest":
            cmd.add_argument("--object", type=Path, required=True)
        if name == "freeze":
            cmd.add_argument("--spec", type=Path, required=True)
        if name in ("prepare-inputs", "freeze-inputs", "run", "verify-report", "package"):
            _envelope(cmd, "plan")
        if name == "prepare-inputs":
            cmd.add_argument("--arguments", type=Path, required=True)
        if name == "freeze-inputs":
            cmd.add_argument("--bindings", type=Path, required=True)
            cmd.add_argument("--objects", type=Path, required=True)
        if name in ("run", "verify-report", "package"):
            _envelope(cmd, "inputs")
        if name in ("verify-package", "index"):
            _envelope(cmd, "package")
        if name in ("compare", "verify-progress"):
            _envelope(cmd, "previous")
            _envelope(cmd, "current")
        if name in ("verify-report", "verify-progress", "verify-rehearsal"):
            _envelope(cmd, "report")
        if not name.startswith("verify-"):
            cmd.add_argument("--output", type=Path, required=True)
    return p


def run(args):
    command = args.command
    if command == "rehearse":
        return rehearsal.run()
    if command == "verify-rehearsal":
        return {"verified": rehearsal.verify(*_get(args, "report"))}
    if command == "registry":
        return registry.inventory()
    if command == "registry-v2":
        return registry.inventory(registry.VERSION_2)
    if command == "object-digest":
        return {"sha256": batch.object_digest(io.read(args.object))}
    if command == "freeze":
        return batch.freeze(io.read(args.spec))
    if command == "prepare-inputs":
        return batch.prepare_inputs(*_get(args, "plan"), io.read(args.arguments))
    if command == "freeze-inputs":
        return batch.freeze_inputs(*_get(args, "plan"), io.read(args.bindings), io.read(args.objects))
    if command in ("run", "verify-report", "package"):
        inputs = _get(args, "plan", "inputs")
        if command == "run":
            return batch.run(*inputs)
        if command == "package":
            return package.build(*inputs)
        return {"verified": batch.verify_report(*inputs, *_get(args, "report"))}
    if command in ("verify-package", "index"):
        inputs = _get(args, "package")
        if command == "index":
            return package.index(*inputs)
        package.verify(*inputs)
        return {"verified": True}
    inputs = _get(args, "previous", "current")
    if command == "compare":
        return package.compare(*inputs)
    return {"verified": package.verify_progress(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command.startswith("verify-"):
            print("verified restricted research replay")
        else:
            io.write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Restricted research replay rejected or failed; verify independent pins "
              "and output custody before retrying.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
