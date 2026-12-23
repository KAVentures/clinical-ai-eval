"""Offline Ed25519 shadow-federation receipt signing and verification."""
import argparse
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_shadow_federation_cli as base
from . import oversight_shadow_federation_signatures as signing


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("public-key","freeze","prepare","verify-local","aggregate","verify"):
        cmd=sub.add_parser(name)
        cmd.add_argument("--output",type=Path,required=True)
        if name in ("public-key","prepare"):
            cmd.add_argument("--signing-seed",type=Path,required=True)
        if name=="public-key":
            continue
        base._envelope(cmd,"plan")
        if name=="freeze":
            cmd.add_argument("--spec",type=Path,required=True)
            continue
        base._envelope(cmd,"signing")
        if name in ("prepare","verify-local"):
            for key in ("snapshot","protocol","package"):
                base._envelope(cmd,key)
            cmd.add_argument("--site",required=True)
            cmd.add_argument("--expected-head",required=True)
            cmd.add_argument("--mac-key",type=Path,required=True)
        if name=="prepare":
            cmd.add_argument("--confirm",action="store_true")
        if name=="verify-local":
            base._envelope(cmd,"signed")
            cmd.add_argument("--receipt-sha256",required=True)
        if name in ("aggregate","verify"):
            cmd.add_argument("--signed-receipts",type=Path,required=True)
            cmd.add_argument("--pins",type=Path,required=True)
        if name=="verify":
            base._envelope(cmd,"report")
    return p


def _seed(path):
    value=io.read(path,max_bytes=256)
    audit._fields(value,("seed_hex",),"private Ed25519 seed file required")
    return audit._digest(value["seed_hex"])


def execute(args):
    command=args.command
    if command=="public-key":
        pub=signing.public_key(_seed(args.signing_seed))
        return audit._seal("protected-shadow-federation-public-key/1",{
            "public_key_hex":pub,"key_id":signing.key_id(pub),"algorithm":signing.ALGORITHM})
    plan=base._get(args,"plan")
    if command=="freeze":
        return signing.freeze(*plan,io.read(args.spec,max_bytes=base.federation.MAX_BYTES))
    context=(*plan,*base._get(args,"signing"))
    if command in ("prepare","verify-local"):
        local=(*context,args.site,*base._get(args,"snapshot"),*base._get(args,"protocol"),
               *base._get(args,"package",base.LOCAL_MAX),args.expected_head,base._read_key(args.mac_key))
        if command=="prepare":
            return signing.prepare(*local,_seed(args.signing_seed),confirmed=args.confirm)
        signing.verify_local(*local,*base._get(args,"signed"),args.receipt_sha256)
        return audit._seal("protected-shadow-federation-signature-local-verification/1",{
            "signed_sha256":args.signed_sha256,"receipt_sha256":args.receipt_sha256,
            "exact_local_replay_checked":True,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False})
    material=(*context,io.read(args.signed_receipts,max_bytes=base.federation.MAX_BYTES),
              io.read(args.pins,max_bytes=32768))
    if command=="aggregate":
        return signing.aggregate(*material)
    signing.verify_report(*material,*base._get(args,"report"))
    return audit._seal("protected-shadow-federation-signature-verification/1",{
        "report_sha256":args.report_sha256,"signature_report_reproduced":True,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        result=execute(args)
        io.write(args.output,result)
        print(result["sha256"])
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Restricted signed federation operation rejected; verify independent pins and private key custody.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
