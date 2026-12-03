"""Public-key-only signed federation coordinator and local publication CLI."""
import argparse
from pathlib import Path
import sqlite3
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_shadow_federation_cli as base
from . import oversight_shadow_federation_store as shared
from . import oversight_shadow_federation_signatures_cli as sig_cli
from . import oversight_shadow_federation_signed_store as store


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("initialize","admit","status","finalize","export","backup","restore-new",
                 "publish-site-once"):
        cmd=sub.add_parser(name)
        for key in ("plan","signing"):
            base._envelope(cmd,key)
        cmd.add_argument("--output",type=Path,required=True)
        if name!="publish-site-once":
            cmd.add_argument("--journal",type=Path,required=True)
        if name!="initialize":
            cmd.add_argument("--expected-head",required=True)
        if name in ("admit","finalize","publish-site-once"):
            cmd.add_argument("--confirm",action="store_true")
        if name=="admit":
            cmd.add_argument("--site",required=True)
            base._envelope(cmd,"signed")
            cmd.add_argument("--receipt-sha256",required=True)
        if name in ("finalize","export","backup","restore-new"):
            cmd.add_argument("--pins",type=Path,required=True)
        if name=="restore-new":
            base._envelope(cmd,"recovery")
        if name=="publish-site-once":
            cmd.add_argument("--site",required=True)
            cmd.add_argument("--release-directory",type=Path,required=True)
            cmd.add_argument("--mac-key",type=Path,required=True)
            cmd.add_argument("--signing-seed",type=Path,required=True)
            for key in ("snapshot","protocol","package"):
                base._envelope(cmd,key)
    return p


def execute(args):
    command=args.command
    context=(*base._get(args,"plan"),*base._get(args,"signing"))
    if command=="publish-site-once":
        return store.publish_site_once(args.release_directory,*context,args.site,
            *base._get(args,"snapshot"),*base._get(args,"protocol"),
            *base._get(args,"package",base.LOCAL_MAX),args.expected_head,
            base._read_key(args.mac_key),sig_cli._seed(args.signing_seed),confirmed=args.confirm)
    if command=="initialize":
        return store.initialize(args.journal,*context)
    local=(args.journal,*context,args.expected_head)
    if command=="status":
        return store.status(*local)
    if command=="admit":
        return store.admit(*local,args.site,*base._get(args,"signed"),args.receipt_sha256,
                           confirmed=args.confirm)
    final=(*local,io.read(args.pins,max_bytes=32768))
    if command=="finalize":
        return store.finalize(*final,confirmed=args.confirm)
    if command=="export":
        return store.export(*final)
    if command=="backup":
        return store.backup(*final)
    return store.restore_new(*final,*base._get(args,"recovery",shared.MAX_JOURNAL_BYTES))


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        audit._require(not args.output.exists() and not args.output.is_symlink(),
                       "new signed federation receipt output required")
        out=execute(args)
        io.write(args.output,out)
        print(out["sha256"])
        return 0
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Signed federation journal operation rejected; reconcile independently retained head before retrying.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
