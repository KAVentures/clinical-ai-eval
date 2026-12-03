"""Offline local receipt and aggregate coordinator for protected shadow research.

The key is never passed on the command line or included in output. The
coordinator's private key map is a separate approved local file; neither
the plan nor aggregate report contains keys or episode records.
"""
import argparse
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_shadow_federation as federation

LOCAL_MAX=72*1024*1024


def _envelope(parser,name):
    parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--"+name+"-sha256",required=True)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("key-commitment","enrol","freeze","prepare","verify-local","aggregate","verify"):
        cmd=sub.add_parser(name)
        cmd.add_argument("--output",type=Path,required=True)
        if name in ("key-commitment","prepare","verify-local"):
            cmd.add_argument("--key",type=Path,required=True)
        if name in ("enrol","prepare","verify-local"):
            _envelope(cmd,"snapshot")
            _envelope(cmd,"protocol")
            cmd.add_argument("--site",required=True)
        if name=="enrol":
            cmd.add_argument("--key-commitment",required=True)
            cmd.add_argument("--site-scope-basis-sha256",required=True)
        if name=="freeze":
            cmd.add_argument("--spec",type=Path,required=True)
        if name in ("prepare","verify-local","aggregate","verify"):
            _envelope(cmd,"plan")
        if name in ("prepare","verify-local"):
            _envelope(cmd,"package")
            cmd.add_argument("--expected-head",required=True)
        if name=="prepare":
            cmd.add_argument("--confirm",action="store_true")
        if name=="verify-local":
            _envelope(cmd,"receipt")
        if name in ("aggregate","verify"):
            for key in ("receipts","pins","keys"):
                cmd.add_argument("--"+key,type=Path,required=True)
        if name=="verify":
            _envelope(cmd,"report")
    return p


def _get(args,name,maximum=federation.MAX_BYTES):
    return io.read(getattr(args,name),max_bytes=maximum),getattr(args,name+"_sha256")


def _read_key(path):
    value=io.read(path,max_bytes=256)
    audit._fields(value,("key_hex",),"private federation key document required")
    return audit._digest(value["key_hex"])


def run(args):
    command=args.command
    if command=="key-commitment":
        return audit._seal("protected-shadow-federation-key-commitment/1",
            {"key_commitment_sha256":federation.key_commitment(_read_key(args.key))})
    if command=="freeze":
        return federation.freeze(io.read(args.spec,max_bytes=federation.MAX_BYTES))
    if command=="enrol":
        return federation.enrol(*_get(args,"snapshot"),*_get(args,"protocol"),args.site,
                                 args.key_commitment,args.site_scope_basis_sha256)
    context=_get(args,"plan")
    if command in ("prepare","verify-local"):
        local=(*context,args.site,*_get(args,"snapshot"),*_get(args,"protocol"),
               *_get(args,"package",LOCAL_MAX),args.expected_head,_read_key(args.key))
        if command=="prepare":
            return federation.prepare(*local,confirmed=args.confirm)
        receipt,pin=_get(args,"receipt")
        federation.verify_local(*local,receipt,pin)
        return audit._seal("protected-shadow-federation-local-verification/1",
            {"receipt_sha256":pin,"exact_local_replay_checked":True,
             "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    data=(*context,io.read(args.receipts,max_bytes=federation.MAX_BYTES),
          io.read(args.pins,max_bytes=16384),io.read(args.keys,max_bytes=16384))
    if command=="aggregate":
        return federation.aggregate(*data)
    result,pin=_get(args,"report")
    federation.verify_report(*data,result,pin)
    return audit._seal("protected-shadow-federation-verification/1",
        {"report_sha256":pin,"aggregate_reproduced":True,
         "local_replays_independently_verified_by_coordinator":False,
         "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        out=run(args)
        io.write(args.output,out)
        print(out["sha256"])
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Restricted shadow federation operation rejected; check private inputs and independent pins.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
