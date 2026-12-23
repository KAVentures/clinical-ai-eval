"""Local authenticated protected replay handoff command line interface.

Run on the institution's approved local server/admin environment, not
on a staff workstation requiring access to the clinical workspace.
Uses the native local account login/session/role and access audit.
No password or session token is accepted through arguments, environment,
files or stdout. SSO-only accounts use native browser metadata
workflows; full package attachment requires a separately approved local
account and source custody. This is not a remote agent execution tool.
"""
import argparse
import getpass
import os
from pathlib import Path
import stat
import sys
import warnings

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_institution_store as store
from . import oversight_institution_inventory as inventory
from . import oversight_replay_io as io

RECEIPT_SCHEMA = "protected-native-replay-cli-operation/1"
MAX_MAPPING_BYTES = 512 * 1024
MUTATIONS = frozenset(("attach", "acknowledge", "withdraw"))


def _outside(directory, path):
    """Trusted local caller chooses private custody outside workspace."""
    p = Path(path).expanduser()
    root = Path(directory).expanduser().resolve()
    audit._require(not p.is_symlink() and not p.parent.is_symlink(),
                   "linked local custody path refused")
    actual = p.resolve()
    try:
        actual.relative_to(root)
    except ValueError:
        pass
    else:
        raise audit.AuditError("protected package and receipts require external local custody")
    return p


def _output(directory, path):
    p = _outside(directory, path)
    audit._require(not p.exists() and not p.is_symlink() and p.parent.is_dir(),
                   "fresh output in an existing private directory required")
    if os.name == "posix":
        info = p.parent.stat()
        audit._require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                       and not info.st_mode & 0o077,
                       "receipt directory must be owner-only")
    return p


def _read(directory, path, limit=None):
    p = _outside(directory, path)
    return io.read(p) if limit is None else io.read(p,max_bytes=limit)


def _digest_arg(value):
    try:
        return audit._digest(value)
    except audit.AuditError as exc:
        raise argparse.ArgumentTypeError("64 lowercase hexadecimal characters required") from exc


def _package_args(parser):
    parser.add_argument("--package",type=Path,required=True)
    parser.add_argument("--package-sha256",type=_digest_arg,required=True)
    parser.add_argument("--source-bridge",type=Path,
                        help="Exact optional native study replay bridge; required for linked associations")
    parser.add_argument("--source-bridge-pins",type=Path,
                        help="Independently retained private pin document for native study provenance")


def _association_args(parser):
    parser.add_argument("--association",type=_digest_arg,required=True)
    parser.add_argument("--expected-head",type=_digest_arg,required=True)


def _plan_arg(parser):
    parser.add_argument("--plan-id",type=_digest_arg,required=True)


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--workspace", type=Path, required=True,
                      help="Existing approved local institutional workspace")
    root.add_argument("--user", required=True, help="Native local account ID; password prompted securely")
    sub = root.add_subparsers(dest="command", required=True)
    for command in ("scope", "overview", "attach", "acknowledge", "withdraw",
                    "reverify", "history", "recover", "inventory", "check-checkpoint",
                    "register-federation-lock", "federation-lock", "federation-lock-inventory",
                    "check-federation-lock-checkpoint"):
        p = sub.add_parser(command)
        p.add_argument("--output",type=Path,required=True,help="Fresh private output file outside workspace")
        if command in ("scope", "overview", "attach", "withdraw", "recover"):
            _plan_arg(p)
        if command in ("scope", "attach"):
            p.add_argument("--target-identity-sha256",type=_digest_arg,required=True)
        if command in ("attach", "acknowledge", "reverify"):
            _package_args(p)
        if command in ("acknowledge", "withdraw", "reverify", "history"):
            _association_args(p)
        if command in ("attach", "acknowledge", "withdraw"):
            p.add_argument("--confirm",action="store_true",required=True,
                           help="Explicitly confirm this supplementary metadata operation")
        if command == "attach":
            p.add_argument("--mappings",type=Path,required=True)
            p.add_argument("--custody-basis-sha256",type=_digest_arg,required=True)
        if command in ("acknowledge", "withdraw"):
            p.add_argument("--basis-sha256",type=_digest_arg,required=True)
        if command == "withdraw":
            p.add_argument("--reason",choices=sorted(store.REASONS-{"scope_association_reviewed"}),required=True)
        if command == "recover":
            p.add_argument("--package-sha256",type=_digest_arg,required=True)
        if command=="register-federation-lock":
            p.add_argument("--lock",type=Path,required=True)
            p.add_argument("--external-preregistration-basis-sha256",type=_digest_arg,required=True)
            p.add_argument("--confirm",action="store_true",required=True)
        if command in ("register-federation-lock","federation-lock"):
            p.add_argument("--lock-sha256",type=_digest_arg,required=True)
        if command in ("check-checkpoint","check-federation-lock-checkpoint"):
            p.add_argument("--checkpoint",type=Path,required=True)
            p.add_argument("--checkpoint-sha256",type=_digest_arg,required=True)
    return root


def _inventory(directory, actor, previous=None, expected=None):
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin")
        result = (inventory.inspect_connection(conn) if previous is None
                  else inventory.check_checkpoint(conn,previous,expected))
        access._audit(conn,actor["user_id"],"protected-replay-inventory-verified",result["sha256"])
        return result


def _source_bridge_args(args):
    audit._require((args.source_bridge is None)==(args.source_bridge_pins is None),
                   "native source bridge and independent pins required together")
    if args.source_bridge is None:
        return {}
    from . import oversight_study_replay_bridge as bridge
    return {"source_bridge":_read(args.workspace,args.source_bridge,bridge.MAX_BYTES),
            "source_bridge_pins":bridge.pins(_read(args.workspace,args.source_bridge_pins,4096))}


def _execute(args, actor):
    """Dispatch only explicit allowed native operations."""
    directory, command = args.workspace, args.command
    if command == "scope":
        return store.scope(directory,actor,args.plan_id,args.target_identity_sha256)
    if command == "overview":
        return store.overview(directory,actor,args.plan_id)
    if command == "attach":
        package = _read(directory,args.package)
        mappings = _read(directory,args.mappings,MAX_MAPPING_BYTES)
        return store.attach(directory,actor,args.plan_id,args.target_identity_sha256,
                            package,args.package_sha256,mappings,args.custody_basis_sha256,
                            confirmed=args.confirm,**_source_bridge_args(args))
    if command == "acknowledge":
        package = _read(directory,args.package)
        return store.acknowledge(directory,actor,args.association,args.expected_head,
                                 package,args.package_sha256,args.basis_sha256,
                                 confirmed=args.confirm,**_source_bridge_args(args))
    if command == "withdraw":
        return store.withdraw(directory,actor,args.association,args.expected_head,
                              args.reason,args.basis_sha256,confirmed=args.confirm,
                              expected_plan=args.plan_id)
    if command == "reverify":
        package = _read(directory,args.package)
        return store.reverify(directory,actor,args.association,args.expected_head,
                              package,args.package_sha256,**_source_bridge_args(args))
    if command == "history":
        return store.history(directory,actor,args.association,args.expected_head)
    if command == "recover":
        return store.recover(directory,actor,args.plan_id,args.package_sha256)
    if command == "inventory":
        return _inventory(directory,actor)
    if command == "check-checkpoint":
        previous = _read(directory,args.checkpoint,MAX_MAPPING_BYTES)
        return _inventory(directory,actor,previous,args.checkpoint_sha256)
    if command in ("register-federation-lock","federation-lock","federation-lock-inventory",
                   "check-federation-lock-checkpoint"):
        from . import oversight_native_federation_lock as federation_lock
        if command=="register-federation-lock":
            from . import oversight_federation_replay_bridge as bridge
            return federation_lock.register(directory,actor,_read(directory,args.lock,bridge.MAX_BYTES),
                args.lock_sha256,args.external_preregistration_basis_sha256,confirmed=args.confirm)
        if command=="federation-lock":
            return federation_lock.status(directory,actor,args.lock_sha256)
        with access.db(directory) as conn:
            conn.execute("BEGIN IMMEDIATE")
            store._actor(conn,actor,"admin")
            if command=="federation-lock-inventory":
                result=federation_lock.inspect_connection(conn)
            else:
                result=federation_lock.check_checkpoint(conn,_read(directory,args.checkpoint,MAX_MAPPING_BYTES),
                                                         args.checkpoint_sha256)
            access._audit(conn,actor["user_id"],"protected-federation-lock-inventory-verified",result["sha256"])
            return result
    raise audit.AuditError("unsupported protected local operation")


def _seal_result(command, result):
    if command not in MUTATIONS:
        # Keep the canonical native envelope so its original digest is
        # usable directly as the independent pin in subsequent commands.
        audit._fields(result,("schema","payload","sha256"),"unexpected native receipt")
        audit._open(result,result["schema"],result["sha256"])
        return result
    audit._fields(result,("association_sha256","event_head_sha256","association_status",
                         "decision_grade","deployment_authorized"),"unexpected mutation receipt")
    audit._digest(result["association_sha256"])
    audit._digest(result["event_head_sha256"])
    audit._require(result["decision_grade"] is False and result["deployment_authorized"] is False,
                   "unexpected mutation authority")
    return audit._seal(RECEIPT_SCHEMA,{
        "operation":command,"native_result":result,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
    })


def _password():
    # getpass warns when it cannot securely suppress echo. Treat that
    # warning as a failure, never read an echoed password from stdin.
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        return getpass.getpass("Native local account password: ")


def main(argv=None):
    args = parser().parse_args(argv)
    token = None
    committed = None
    result = None
    status = 0
    try:
        output = _output(args.workspace,args.output)
        password = _password()
        try:
            token = access.login(args.workspace,args.user,password)
        finally:
            del password
        actor = access.session(args.workspace,token)
        # Native account role is checked here and again by every service.
        access.require(actor,"admin","operator")
        result = _execute(args,actor)
        if args.command in MUTATIONS or args.command=="register-federation-lock":
            committed = result
        receipt = _seal_result(args.command,result)
        io.write(output,receipt)
        print(receipt["sha256"])
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,ArithmeticError,
            EOFError,KeyboardInterrupt,getpass.GetPassWarning):
        if committed is not None:
            # Mutation already returned from its committed native DB
            # transaction. Do not retry blindly, even if output failed
            # after an exclusive link or directory fsync.
            print("Native metadata operation returned successfully, but the local receipt "
                  "could not be published or confirmed. Use recover or history before retrying.",
                  file=sys.stderr)
            if args.command=="register-federation-lock":
                print("Registration: "+committed["sha256"]+"; recover via federation-lock",file=sys.stderr)
            else:
                print("Association: "+str(committed.get("association_sha256","unavailable")),
                      file=sys.stderr)
                print("Event head: "+str(committed.get("event_head_sha256","unavailable")),
                      file=sys.stderr)
            status = 3
        else:
            print("Protected local operation rejected or failed. Check native authorization, "
                  "independent pins and private custody. If interrupted during a mutation, "
                  "inspect recover/history before retrying.",file=sys.stderr)
            status = 2
    finally:
        if token is not None:
            try:
                access.logout(args.workspace,token)
            except (OSError,ValueError,RuntimeError,KeyError):
                print("Local session cleanup could not be confirmed; have the institution "
                      "administrator inspect or revoke it.",file=sys.stderr)
                if status == 0:
                    status = 4
    return status


if __name__ == "__main__":
    raise SystemExit(main())
