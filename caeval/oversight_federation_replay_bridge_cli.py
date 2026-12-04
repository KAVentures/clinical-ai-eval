"""Restricted offline prospective signed federation buyer replay workbench."""
import argparse
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_federation_replay_bridge as bridge
from . import oversight_replay_package as replay


def envelope(p,name):
    p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--"+name+"-sha256",required=True)


def get(a,name):
    return io.read(getattr(a,name),max_bytes=bridge.MAX_BYTES),getattr(a,name+"_sha256")


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("freeze","batch","mapping","build","verify-report","analyze","verify-package"):
        c=sub.add_parser(name)
        c.add_argument("--output",type=Path,required=True)
        if name=="freeze":
            for arg in ("scope","federation","signing"):
                envelope(c,arg)
            c.add_argument("--spec",type=Path,required=True)
        elif name=="verify-package":
            envelope(c,"package")
        else:
            envelope(c,"lock")
        if name in ("build","analyze","verify-report"):
            envelope(c,"recovery")
            c.add_argument("--expected-head",required=True)
            c.add_argument("--pins",type=Path,required=True)
        if name=="verify-report":
            envelope(c,"report")
    return p


def run(a):
    if a.command=="freeze":
        return bridge.freeze(*get(a,"scope"),*get(a,"federation"),*get(a,"signing"),
                             io.read(a.spec,max_bytes=65536))
    if a.command=="verify-package":
        package=io.read(a.package,max_bytes=replay.MAX_PACKAGE_BYTES)
        return replay.index(package,a.package_sha256)
    locked=get(a,"lock")
    if a.command=="batch":
        return bridge.freeze_batch(*locked)
    if a.command=="mapping":
        return audit._seal("protected-shadow-federation-buyer-mapping/1",{
            "lock_sha256":a.lock_sha256,"mappings":bridge.mapping(*locked)})
    args=(*locked,*get(a,"recovery"),a.expected_head,io.read(a.pins,max_bytes=32768))
    if a.command=="build":
        return bridge.build(*args)
    if a.command=="analyze":
        return bridge.analyze(*args)
    bridge.verify_report(*args,*get(a,"report"))
    return audit._seal("protected-shadow-federation-buyer-verification/1",{
        "report_sha256":a.report_sha256,"exact_terminal_replay_checked":True,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        out=run(a)
        io.write(a.output,out)
        print(out["sha256"])
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Restricted federation replay operation rejected; verify independent pins and private custody.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
