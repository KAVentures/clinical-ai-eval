"""Local native-account custody CLI for protected physician audit studies.

The original protected ledger engine is the research authority. This
CLI uses native institution roles and the same transactional event store
as the browser reviewer queue. No raw cases, external model execution,
browser upload, secret argv or clinical claim promotion is provided.
"""
import argparse
from pathlib import Path
import sys
import getpass

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_native_audit as native
from . import oversight_native_audit_inventory as inventory
from . import oversight_native_source as source_inventory
from . import oversight_native_study_lock as prospective
from . import oversight_institution_cli as local
from . import oversight_replay_io as io

MUTATIONS=frozenset(("create","screening","draw","finalize","register-replay"))


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--user",required=True)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("create","screening","draw","finalize","status","index","dossier","source-dossier","inventory","check-checkpoint","source-inventory","check-source-checkpoint","register-replay","replay-registration","registration-inventory","check-registration-checkpoint"):
        cmd=sub.add_parser(name)
        cmd.add_argument("--output",type=Path,required=True)
        if name not in ("create","index","inventory","check-checkpoint","source-inventory","check-source-checkpoint","registration-inventory","check-registration-checkpoint"):
            cmd.add_argument("--study",type=local._digest_arg,required=True)
        if name in ("screening","draw","finalize","dossier","source-dossier","register-replay"):
            cmd.add_argument("--head",type=local._digest_arg,required=True)
        if name in MUTATIONS:
            cmd.add_argument("--confirm",action="store_true",required=True)
        if name=="create":
            cmd.add_argument("--plan",type=Path,required=True)
            cmd.add_argument("--plan-sha256",type=local._digest_arg,required=True)
            cmd.add_argument("--source-delivery-basis-sha256",type=local._digest_arg,required=True)
            cmd.add_argument("--source-roster",type=Path)
            cmd.add_argument("--source-root",type=Path)
        if name=="screening":
            cmd.add_argument("--evaluator-sha256",type=local._digest_arg,required=True)
            cmd.add_argument("--rows",type=Path,required=True)
        if name=="draw":
            cmd.add_argument("--seed",type=Path,required=True,
                             help="Private JSON object containing seed_hex; never place unrevealed seed on argv")
        if name=="finalize":
            cmd.add_argument("--review-records-sha256",type=local._digest_arg,required=True)
        if name=="source-dossier":
            for field in ("binding-sha256","roster-sha256","ledger-dossier-sha256"):
                cmd.add_argument("--"+field,type=local._digest_arg,required=True)
        if name=="register-replay":
            cmd.add_argument("--lock",type=Path,required=True)
            cmd.add_argument("--lock-sha256",type=local._digest_arg,required=True)
            cmd.add_argument("--protocol-sha256",type=local._digest_arg,required=True)
        if name in ("check-checkpoint","check-source-checkpoint","check-registration-checkpoint"):
            cmd.add_argument("--checkpoint",type=Path,required=True)
            cmd.add_argument("--checkpoint-sha256",type=local._digest_arg,required=True)
    return p


def execute(args,actor):
    directory=args.workspace
    if args.command=="create":
        roster=(local._read(directory,args.source_roster,2*1024*1024) if args.source_roster else None)
        return native.create(directory,actor,local._read(directory,args.plan,native.MAX_EVENT_BYTES),
                             args.plan_sha256,args.source_delivery_basis_sha256,confirmed=args.confirm,
                             source_roster=roster,source_root=args.source_root)
    if args.command=="screening":
        return native.freeze_screening(directory,actor,args.study,args.head,args.evaluator_sha256,
                                       local._read(directory,args.rows,native.MAX_EVENT_BYTES),confirmed=args.confirm)
    if args.command=="draw":
        seed=local._read(directory,args.seed,4096)
        audit._fields(seed,("seed_hex",),"exact private seed document required")
        return native.draw(directory,actor,args.study,args.head,seed["seed_hex"],confirmed=args.confirm)
    if args.command=="finalize":
        return native.finalize(directory,actor,args.study,args.head,args.review_records_sha256,
                               confirmed=args.confirm)
    if args.command=="status":
        return native.manager_status(directory,actor,args.study)
    if args.command=="index":
        return native.manager_index(directory,actor)
    if args.command=="dossier":
        return native.dossier(directory,actor,args.study,args.head)
    if args.command=="register-replay":
        return prospective.register(directory,actor,args.study,args.head,
                    local._read(directory,args.lock,16*1024*1024),args.lock_sha256,
                    args.protocol_sha256,confirmed=args.confirm)
    if args.command=="replay-registration":
        return prospective.status(directory,actor,args.study)
    if args.command=="source-dossier":
        from . import oversight_native_source_dossier
        return oversight_native_source_dossier.export(directory,actor,args.study,args.binding_sha256,
                         args.roster_sha256,args.ledger_dossier_sha256,args.head)
    if args.command in ("inventory","check-checkpoint","source-inventory","check-source-checkpoint",
                        "registration-inventory","check-registration-checkpoint"):
        previous=(local._read(directory,args.checkpoint,local.MAX_MAPPING_BYTES)
                  if args.command in ("check-checkpoint","check-source-checkpoint",
                                      "check-registration-checkpoint") else None)
        service=(prospective if args.command in ("registration-inventory","check-registration-checkpoint") else
                 source_inventory if args.command in ("source-inventory","check-source-checkpoint") else inventory)
        with access.db(directory) as conn:
            conn.execute("BEGIN IMMEDIATE")
            native._actor(conn,actor,"admin")
            result=(service.inspect_connection(conn) if previous is None else
                    service.check_checkpoint(conn,previous,args.checkpoint_sha256))
            access._audit(conn,actor["user_id"],native.AUDIT_PREFIX+"inventory-verified",result["sha256"])
            return result
    raise audit.AuditError("unsupported native protected audit operation")


def main(argv=None):
    args=parser().parse_args(argv)
    token=None
    committed=None
    status=0
    try:
        out=local._output(args.workspace,args.output)
        password=local._password()
        try:
            token=access.login(args.workspace,args.user,password)
        finally:
            del password
        actor=access.session(args.workspace,token)
        access.require(actor,"admin","operator")
        result=execute(args,actor)
        if args.command in MUTATIONS:
            committed=result
        audit._open(result,result["schema"],result["sha256"])
        io.write(out,result)
        print(result["sha256"])
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,ArithmeticError,
            EOFError,KeyboardInterrupt,getpass.GetPassWarning):
        if committed is not None:
            print("Native study operation returned successfully, but receipt publication failed. "
                  "Use the native study index/status before retrying.",file=sys.stderr)
            print("Study: "+committed["payload"]["native_study_id"],file=sys.stderr)
            if args.command=="register-replay":
                print("Registration: "+committed["sha256"],file=sys.stderr)
            else:
                print("Head: "+committed["payload"]["canonical_ledger_checkpoint"]["payload"]["head_sha256"],
                      file=sys.stderr)
            status=3
        else:
            print("Native protected audit operation rejected or failed; check approved local custody, "
                  "account role and independent pins. Inspect status after interruption.",file=sys.stderr)
            status=2
    finally:
        if token is not None:
            try:
                access.logout(args.workspace,token)
            except (OSError,ValueError,RuntimeError,KeyError):
                print("Local session cleanup could not be confirmed.",file=sys.stderr)
                if status==0:
                    status=4
    return status


if __name__=="__main__":
    raise SystemExit(main())
