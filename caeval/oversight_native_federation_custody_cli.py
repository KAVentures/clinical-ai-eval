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
from . import oversight_native_custody_registry as registry
from . import oversight_native_custody_holds as holds
from . import oversight_replay_io as io


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--user",required=True)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("register","registration","admit","admission","withdraw","verify-withdrawal",
                 "recover-withdrawal","inventory","check-checkpoint",
                 "raise-hold","dismiss-hold","hold-history"):
        c=sub.add_parser(name)
        c.add_argument("--output",type=Path,required=True)
        if name in ("inventory","check-checkpoint"):
            if name=="check-checkpoint":
                c.add_argument("--checkpoint",type=Path,required=True)
                c.add_argument("--checkpoint-sha256",type=native._digest_arg,required=True)
            continue
        if name=="registration":
            c.add_argument("--lock-sha256",type=native._digest_arg,required=True)
            continue
        if name!="register":
            native._association_args(c)
        if name=="recover-withdrawal":
            continue
        if name in ("raise-hold","dismiss-hold","hold-history"):
            c.add_argument("--hold-head",type=native._digest_arg,required=name!="hold-history")
            if name!="hold-history":
                c.add_argument("--lock-sha256",type=native._digest_arg,required=True)
                c.add_argument("--basis-sha256",type=native._digest_arg,required=True)
                c.add_argument("--confirm",action="store_true",required=True)
                if name=="raise-hold":
                    c.add_argument("--reason",choices=holds.REASONS,required=True)
                else:
                    c.add_argument("--hold-sha256",type=native._digest_arg,required=True)
            continue
        if name=="admission":
            c.add_argument("--lock-sha256",type=native._digest_arg,required=True)
            continue
        for key in (("lock","review") if name=="register" else ("lock","review","recovery","report")):
            c.add_argument("--"+key,type=Path,required=True)
            c.add_argument("--"+key+"-sha256",type=native._digest_arg,required=True)
        if name=="register":
            c.add_argument("--registration-basis-sha256",type=native._digest_arg,required=True)
            c.add_argument("--confirm",action="store_true",required=True)
            continue
        c.add_argument("--terminal-head",type=native._digest_arg,required=True)
        for key in ("site-pins","statements","review-pins"):
            c.add_argument("--"+key,type=Path,required=True)
        if name=="withdraw":
            c.add_argument("--decision-basis-sha256",type=native._digest_arg,required=True)
            c.add_argument("--confirm",action="store_true",required=True)
        elif name=="admit":
            c.add_argument("--admission-basis-sha256",type=native._digest_arg,required=True)
            c.add_argument("--confirm",action="store_true",required=True)
        else:
            c.add_argument("--withdrawal",type=Path,required=True)
            c.add_argument("--withdrawal-sha256",type=native._digest_arg,required=True)
    return p


def _get(a,key,limit):
    return native._read(a.workspace,getattr(a,key),limit),getattr(a,key+"_sha256")


def execute(a,actor):
    if a.command=="register":
        return registry.register(a.workspace,actor,*_get(a,"lock",bridge.MAX_BYTES),
            *_get(a,"review",review.MAX_BYTES),a.registration_basis_sha256,confirmed=a.confirm)
    if a.command=="registration":
        return registry.get_registration(a.workspace,actor,a.lock_sha256)
    if a.command in ("inventory","check-checkpoint"):
        with access.db(a.workspace) as conn:
            conn.execute("BEGIN IMMEDIATE")
            registry.store._actor(conn,actor,"admin")
            if a.command=="inventory":
                result=registry.inspect_connection(conn)
            else:
                result=registry.check_checkpoint(conn,*_get(a,"checkpoint",registry.MAX_BYTES*8))
            access._audit(conn,actor["user_id"],"protected-custody-review-inventory-verified",result["sha256"])
            return result
    context=(a.workspace,actor,a.association,a.expected_head)
    if a.command=="admission":
        return registry.get_report(*context,a.lock_sha256)
    if a.command=="recover-withdrawal":
        return registry.recover(*context)
    if a.command=="hold-history":
        return holds.history(*context,a.hold_head)
    if a.command=="raise-hold":
        return holds.raise_hold(*context,a.hold_head,a.lock_sha256,a.reason,a.basis_sha256,confirmed=a.confirm)
    if a.command=="dismiss-hold":
        return holds.dismiss_hold(*context,a.hold_head,a.lock_sha256,a.hold_sha256,a.basis_sha256,confirmed=a.confirm)
    materials=(*_get(a,"lock",bridge.MAX_BYTES),*_get(a,"review",review.MAX_BYTES),
               *_get(a,"recovery",bridge.MAX_BYTES),a.terminal_head,
               native._read(a.workspace,a.site_pins,65536),
               native._read(a.workspace,a.statements,review.MAX_BYTES),
               native._read(a.workspace,a.review_pins,65536),
               *_get(a,"report",review.MAX_BYTES))
    if a.command=="admit":
        return registry.admit(*context,*materials,a.admission_basis_sha256,confirmed=a.confirm)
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
        if a.command in ("register","admit","withdraw","raise-hold","dismiss-hold"):
            committed=result
        io.write(output,result)
        print(result["sha256"])
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError,ArithmeticError,
            RecursionError,EOFError,KeyboardInterrupt,getpass.GetPassWarning):
        if committed is not None:
            print("Native custody operation committed but receipt publication uncertain. "
                  "Recover the original record before retrying.",file=sys.stderr)
            if a.command=="withdraw":
                result=committed["payload"]["native_result"]
                print("Association: "+result["association_sha256"],file=sys.stderr)
                print("Event head: "+result["event_head_sha256"]+"; use recover-withdrawal",file=sys.stderr)
            elif a.command=="register":
                print("Buyer lock: "+a.lock_sha256+"; use registration",file=sys.stderr)
            elif a.command in ("raise-hold","dismiss-hold"):
                print("Association: "+a.association+"; use hold-history with current association head",file=sys.stderr)
                print("Hold head: "+committed["payload"]["hold_head_sha256"],file=sys.stderr)
            else:
                print("Association: "+a.association+"; use admission with current association head",file=sys.stderr)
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
