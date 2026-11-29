"""Native authenticated local administrator custody withdrawal and verification.

The original native CLI supplies secure interactive authentication,
session cleanup and restricted external private paths. No new remote
endpoint or browser upload route is exposed.
"""
import argparse
from pathlib import Path
import getpass
import sys

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_institution_cli as native
from . import oversight_federation_custody_review as review
from . import oversight_federation_replay_bridge as bridge
from . import oversight_native_federation_custody as service
from . import oversight_replay_io as io


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--user",required=True)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("withdraw","verify-withdrawal"):
        c=sub.add_parser(name)
        native._association_args(c)
        c.add_argument("--output",type=Path,required=True)
        for key in ("lock","review","recovery","report"):
            c.add_argument("--"+key,type=Path,required=True)
            c.add_argument("--"+key+"-sha256",type=native._digest_arg,required=True)
        c.add_argument("--terminal-head",type=native._digest_arg,required=True)
        for key in ("site-pins","statements","review-pins"):
            c.add_argument("--"+key,type=Path,required=True)
        if name=="withdraw":
            c.add_argument("--decision-basis-sha256",type=native._digest_arg,required=True)
            c.add_argument("--confirm",action="store_true",required=True)
        else:
            c.add_argument("--withdrawal",type=Path,required=True)
            c.add_argument("--withdrawal-sha256",type=native._digest_arg,required=True)
    return p


def _get(a,key,limit):
    return native._read(a.workspace,getattr(a,key),limit),getattr(a,key+"_sha256")


def execute(a,actor):
    context=(a.workspace,actor,a.association,a.expected_head)
    materials=(*_get(a,"lock",bridge.MAX_BYTES),*_get(a,"review",review.MAX_BYTES),
               *_get(a,"recovery",bridge.MAX_BYTES),a.terminal_head,
               native._read(a.workspace,a.site_pins,65536),
               native._read(a.workspace,a.statements,review.MAX_BYTES),
               native._read(a.workspace,a.review_pins,65536),
               *_get(a,"report",review.MAX_BYTES))
    if a.command=="withdraw":
        return service.withdraw(*context,*materials,a.decision_basis_sha256,confirmed=a.confirm)
    return service.verify_withdrawal(*context,*_get(a,"withdrawal",65536),*materials)


def main(argv=None):
    a=parser().parse_args(argv)
    token=None
    committed=None
    status=0
    try:
        output=native._output(a.workspace,a.output)
        password=native._password()
        try:
            token=access.login(a.workspace,a.user,password)
        finally:
            del password
        actor=access.session(a.workspace,token)
        access.require(actor,"admin","operator")
        result=execute(a,actor)
        if a.command=="withdraw":
            committed=result["payload"]["native_result"]
        io.write(output,result)
        print(result["sha256"])
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError,ArithmeticError,
            RecursionError,EOFError,KeyboardInterrupt,getpass.GetPassWarning):
        if committed is not None:
            print("Withdrawal committed but receipt publication uncertain. Inspect native history "
                  "and retain original custody report and decision basis before recovery.",file=sys.stderr)
            print("Association: "+committed["association_sha256"],file=sys.stderr)
            print("Event head: "+committed["event_head_sha256"],file=sys.stderr)
            status=3
        else:
            print("Native custody operation rejected or failed; verify authorization, "
                  "independent evidence pins and native association history.",file=sys.stderr)
            status=2
    finally:
        if token is not None:
            try:
                access.logout(a.workspace,token)
            except (OSError,ValueError,RuntimeError,KeyError):
                print("Local session cleanup unconfirmed; have the administrator inspect or revoke it.",
                      file=sys.stderr)
                if status==0:
                    status=4
    return status


if __name__=="__main__":
    raise SystemExit(main())
