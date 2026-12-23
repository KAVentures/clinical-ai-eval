"""Offline independently signed post-release federation custody review."""
import argparse
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_federation_custody_review as review
from . import oversight_federation_replay_bridge as bridge
from . import oversight_shadow_federation_signatures_cli as sig_cli
from . import oversight_shadow_federation_cli as base


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("freeze","local-replay","finding","analyze","verify","summary"):
        c=sub.add_parser(name)
        c.add_argument("--output",type=Path,required=True)
        base._envelope(c,"lock")
        if name=="freeze":
            c.add_argument("--spec",type=Path,required=True)
            continue
        base._envelope(c,"review")
        base._envelope(c,"recovery")
        c.add_argument("--expected-head",required=True)
        c.add_argument("--site-pins",type=Path,required=True)
        if name in ("local-replay","finding"):
            c.add_argument("--site",required=True)
            c.add_argument("--observed-at",required=True)
            c.add_argument("--basis-sha256",required=True)
            c.add_argument("--reviewer-seed",type=Path,required=True)
            c.add_argument("--confirm",action="store_true",required=True)
        if name=="local-replay":
            for key in ("snapshot","protocol","local-package"):
                base._envelope(c,key)
            c.add_argument("--local-head",required=True)
            c.add_argument("--local-mac-key",type=Path,required=True)
        if name=="finding":
            c.add_argument("--role",choices=review.ROLES,required=True)
            c.add_argument("--finding",choices=sorted(set(review.SOURCE_FINDINGS+review.KEY_FINDINGS)),required=True)
        if name in ("analyze","verify","summary"):
            c.add_argument("--statements",type=Path,required=True)
            c.add_argument("--review-pins",type=Path,required=True)
        if name in ("verify","summary"):
            base._envelope(c,"report")
    return p


def _get(a,name,limit):
    k=name.replace("-","_")
    return io.read(getattr(a,k),max_bytes=limit),getattr(a,k+"_sha256")


def run(a):
    context=_get(a,"lock",bridge.MAX_BYTES)
    if a.command=="freeze":
        return review.freeze(*context,io.read(a.spec,max_bytes=review.MAX_BYTES))
    args=(*context,*_get(a,"review",review.MAX_BYTES),
          *_get(a,"recovery",bridge.MAX_BYTES),a.expected_head,
          io.read(a.site_pins,max_bytes=65536))
    if a.command=="local-replay":
        return review.prepare_local_replay(*args,a.site,a.observed_at,a.basis_sha256,
            *_get(a,"snapshot",base.LOCAL_MAX),*_get(a,"protocol",base.LOCAL_MAX),
            *_get(a,"local-package",base.LOCAL_MAX),a.local_head,base._read_key(a.local_mac_key),
            sig_cli._seed(a.reviewer_seed),confirmed=a.confirm)
    if a.command=="finding":
        return review.prepare_finding(*args,a.site,a.role,a.finding,a.observed_at,a.basis_sha256,
                                      sig_cli._seed(a.reviewer_seed),confirmed=a.confirm)
    args=(*args,io.read(a.statements,max_bytes=review.MAX_BYTES),
          io.read(a.review_pins,max_bytes=65536))
    if a.command=="analyze":
        return review.analyze(*args)
    result,pin=_get(a,"report",review.MAX_BYTES)
    review.verify_report(*args,result,pin)
    if a.command=="summary":
        return review.restricted_summary(result,pin)
    return audit._seal("protected-federation-custody-verification/1",{
        "report_sha256":pin,"exact_custody_review_reproduced":True,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=run(a)
        io.write(a.output,result)
        print(result["sha256"])
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Restricted custody review rejected; verify independent pins, reviewer role and private custody.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
