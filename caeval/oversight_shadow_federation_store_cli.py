"""Private one-shot shadow federation journal and site publication CLI."""
import argparse
from pathlib import Path
import sqlite3
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_shadow_federation as federation
from . import oversight_shadow_federation_cli as base
from . import oversight_shadow_federation_store as store


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("initialize","admit","status","finalize","export","backup","restore-new","publish-site-once"):
        cmd=sub.add_parser(name)
        base._envelope(cmd,"plan")
        cmd.add_argument("--output",type=Path,required=True)
        if name!="publish-site-once":
            cmd.add_argument("--journal",type=Path,required=True)
        if name!="initialize":
            cmd.add_argument("--expected-head",required=True)
        if name in ("admit","finalize","publish-site-once"):
            cmd.add_argument("--confirm",action="store_true")
        if name in ("admit","publish-site-once"):
            cmd.add_argument("--site",required=True)
            cmd.add_argument("--key",type=Path,required=True)
        if name=="admit":
            base._envelope(cmd,"receipt")
        if name in ("finalize","export","backup","restore-new"):
            cmd.add_argument("--pins",type=Path,required=True)
            cmd.add_argument("--keys",type=Path,required=True)
        if name=="restore-new":
            base._envelope(cmd,"recovery")
        if name=="publish-site-once":
            cmd.add_argument("--release-directory",type=Path,required=True)
            for key in ("snapshot","protocol","package"):
                base._envelope(cmd,key)
    return p


def execute(args):
    command=args.command
    plan=base._get(args,"plan")
    if command=="publish-site-once":
        return store.publish_site_once(args.release_directory,*plan,args.site,
            *base._get(args,"snapshot"),*base._get(args,"protocol"),
            *base._get(args,"package",base.LOCAL_MAX),args.expected_head,
            base._read_key(args.key),confirmed=args.confirm)
    if command=="initialize":
        return store.initialize(args.journal,*plan)
    local=(args.journal,*plan,args.expected_head)
    if command=="status":
        return store.status(*local)
    if command=="admit":
        return store.admit(*local,args.site,*base._get(args,"receipt"),
                           base._read_key(args.key),confirmed=args.confirm)
    context=(*local,io.read(args.pins,max_bytes=16384),io.read(args.keys,max_bytes=16384))
    if command=="finalize":
        return store.finalize(*context,confirmed=args.confirm)
    if command=="export":
        return store.export(*context)
    if command=="backup":
        return store.backup(*context)
    return store.restore_new(*context,*base._get(args,"recovery",store.MAX_JOURNAL_BYTES))


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        audit._require(not args.output.exists() and not args.output.is_symlink(),
                       "new receipt output required")
        result=execute(args)
        io.write(args.output,result)
        print(result["sha256"])
        return 0
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Federation journal operation rejected; reconcile independently retained head before retrying.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
