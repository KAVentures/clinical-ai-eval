"""Offline private prospective study-to-replay bridge operations.

All artifacts are bounded private JSON files. No target model, external
service, private holdout key or clinical source text is accessed by
these commands. The original source preparation is separately approved.
"""
import argparse
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_study_replay_bridge as bridge
from . import oversight_replay_io as io
from . import oversight_institution_cli as local


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command",required=True)
    for name in ("protocol","lock","build","verify","index","extract-package"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--output",type=Path,required=True)
        if name=="protocol":
            for key in ("scope","spec"):
                cmd.add_argument("--"+key,type=Path,required=True)
            cmd.add_argument("--scope-sha256",type=local._digest_arg,required=True)
        if name=="lock":
            for key in ("protocol","holdout-binding","source-roster","native-binding"):
                cmd.add_argument("--"+key,type=Path,required=True)
                cmd.add_argument("--"+key+"-sha256",type=local._digest_arg,required=True)
        if name=="build":
            for key in ("lock","source-dossier"):
                cmd.add_argument("--"+key,type=Path,required=True)
                cmd.add_argument("--"+key+"-sha256",type=local._digest_arg,required=True)
            for key in ("protocol-sha256","ledger-dossier-sha256","head"):
                cmd.add_argument("--"+key,type=local._digest_arg,required=True)
        if name in ("verify","index","extract-package"):
            cmd.add_argument("--bridge",type=Path,required=True)
            cmd.add_argument("--pins",type=Path,required=True)
    return p


def execute(args):
    if args.command=="protocol":
        return bridge.freeze_protocol(io.read(args.scope,max_bytes=512*1024),
            args.scope_sha256,io.read(args.spec,max_bytes=512*1024))
    if args.command=="lock":
        return bridge.lock(io.read(args.protocol,max_bytes=512*1024),args.protocol_sha256,
            io.read(args.holdout_binding,max_bytes=8*1024*1024),args.holdout_binding_sha256,
            io.read(args.source_roster,max_bytes=2*1024*1024),args.source_roster_sha256,
            io.read(args.native_binding,max_bytes=512*1024),args.native_binding_sha256)
    if args.command=="build":
        return bridge.build(io.read(args.lock,max_bytes=16*1024*1024),args.lock_sha256,
            args.protocol_sha256,io.read(args.source_dossier,max_bytes=64*1024*1024),
            args.source_dossier_sha256,args.ledger_dossier_sha256,args.head)
    bundle = io.read(args.bridge,max_bytes=bridge.MAX_BYTES)
    pins = io.read(args.pins,max_bytes=4096)
    if args.command=="extract-package":
        return bridge.verify(bundle,pins)["replay_package"]
    return bridge.index(bundle,pins)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        io.write(args.output,result)
        print(result["sha256"])
        return 0
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError,
            ArithmeticError,RecursionError):
        print("Restricted study replay bridge operation failed; verify independent pins and private custody.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
