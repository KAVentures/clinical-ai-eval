"""Selective site receipt delivery and independent local custody review CLI."""
import argparse
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_replay_io as io
from . import oversight_federation_custody_review as review
from . import oversight_federation_custody_delivery as delivery
from . import oversight_federation_replay_bridge as bridge
from . import oversight_shadow_federation_cli as base
from . import oversight_shadow_federation_signatures_cli as sig_cli


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("anchor","verify-anchor","deliver","verify-delivery","local-replay","finding"):
        c=sub.add_parser(name)
        c.add_argument("--output",type=Path,required=True)
        for key in ("lock","review"):
            base._envelope(c,key)
        if name in ("anchor","verify-anchor","deliver"):
            base._envelope(c,"recovery")
            c.add_argument("--expected-head",required=True)
            c.add_argument("--site-pins",type=Path,required=True)
        if name!="anchor":
            base._envelope(c,"anchor")
        if name in ("deliver","verify-delivery","local-replay","finding"):
            c.add_argument("--site",required=True)
        if name in ("verify-delivery","local-replay","finding"):
            base._envelope(c,"delivery")
        if name in ("deliver","local-replay","finding"):
            c.add_argument("--confirm",action="store_true",required=True)
        if name in ("local-replay","finding"):
            c.add_argument("--observed-at",required=True)
            c.add_argument("--basis-sha256",required=True)
            c.add_argument("--reviewer-seed",type=Path,required=True)
        if name=="local-replay":
            for key in ("snapshot","protocol","local-package"):
                base._envelope(c,key)
            c.add_argument("--local-head",required=True)
            c.add_argument("--local-mac-key",type=Path,required=True)
        if name=="finding":
            c.add_argument("--role",choices=review.ROLES,required=True)
            c.add_argument("--finding",choices=sorted(set(review.SOURCE_FINDINGS+review.KEY_FINDINGS)),required=True)
    return p


def _get(a,key,limit):
    k=key.replace("-","_")
    return io.read(getattr(a,k),max_bytes=limit),getattr(a,k+"_sha256")


def run(a):
    context=(*_get(a,"lock",bridge.MAX_BYTES),*_get(a,"review",review.MAX_BYTES))
    if a.command in ("anchor","verify-anchor","deliver"):
        original=(*context,*_get(a,"recovery",bridge.MAX_BYTES),a.expected_head,
                  io.read(a.site_pins,max_bytes=65536))
        if a.command=="anchor":
            return delivery.anchor(*original)
        full=(*original,*_get(a,"anchor",delivery.MAX_BYTES))
        if a.command=="verify-anchor":
            delivery.verify_anchor(*full)
            return audit._seal("protected-federation-custody-anchor-verification/1",{
                "anchor_sha256":a.anchor_sha256,"complete_terminal_history_replayed":True,
                "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
        return delivery.prepare_delivery(*full,a.site,confirmed=a.confirm)
    local=(*context,*_get(a,"anchor",delivery.MAX_BYTES),*_get(a,"delivery",delivery.MAX_BYTES),a.site)
    if a.command=="verify-delivery":
        return delivery.verify_delivery(*local)
    if a.command=="local-replay":
        return delivery.prepare_local_replay(*local,a.observed_at,a.basis_sha256,
            *_get(a,"snapshot",base.LOCAL_MAX),*_get(a,"protocol",base.LOCAL_MAX),
            *_get(a,"local-package",base.LOCAL_MAX),a.local_head,base._read_key(a.local_mac_key),
            sig_cli._seed(a.reviewer_seed),confirmed=a.confirm)
    return delivery.prepare_finding(*local,a.role,a.finding,a.observed_at,a.basis_sha256,
                                    sig_cli._seed(a.reviewer_seed),confirmed=a.confirm)


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=run(a)
        io.write(a.output,result)
        print(result["sha256"])
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ArithmeticError,RecursionError):
        print("Restricted custody delivery rejected; check the independent anchor, site and receipt pins.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
