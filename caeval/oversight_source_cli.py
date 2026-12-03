"""Approved local source projection custody preparation.

This trusted, offline custodian tool does not expose a server or accept
clinical source input from an agent/browser. It reuses the native keyed
holdout verification and existing exclusive private JSON publication.
No source text, native record ID, or key appears in command output.
An institution separately governs data provenance, clinical validity,
de-identification, blinding, consent, encrypted storage and retention.
"""
import argparse
import os
from pathlib import Path
import sys

from . import oversight_audit as audit
from . import oversight_source_projection as projection
from . import oversight_institution_cli as local
from . import oversight_replay_io as io


def _keys(value):
    audit._fields(value,("native_key_hex","opaque_key_hex"),"exact private key file required")
    result=[]
    for field in ("native_key_hex","opaque_key_hex"):
        text=value[field]
        audit._require(isinstance(text,str) and len(text)==64 and
                       all(c in "0123456789abcdef" for c in text),
                       "invalid private source audit key encoding")
        result.append(bytes.fromhex(text))
    audit._require(result[0]!=result[1],"distinct private audit keys required")
    return result


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",required=True,type=Path)
    sub=p.add_subparsers(dest="command",required=True)
    stage=sub.add_parser("stage")
    stage.add_argument("--source",type=Path,required=True)
    stage.add_argument("--source-root",type=Path,required=True)
    stage.add_argument("--content-sha256",type=local._digest_arg,required=True,
                       help="Independently retained native projection content commitment")
    stage.add_argument("--confirm",action="store_true",required=True)
    roster=sub.add_parser("prepare")
    for key in ("manifest","receipt","keys","metadata","settings","holdout-binding","source-root","output"):
        roster.add_argument("--"+key,type=Path,required=True)
    roster.add_argument("--holdout-binding-sha256",type=local._digest_arg,required=True)
    roster.add_argument("--governance-basis-sha256",type=local._digest_arg,required=True)
    roster.add_argument("--confirm",action="store_true",required=True)
    check=sub.add_parser("check")
    for key in ("plan","roster","source-root"):
        check.add_argument("--"+key,type=Path,required=True)
    for key in ("plan-sha256","roster-sha256"):
        check.add_argument("--"+key,type=local._digest_arg,required=True)
    return p


def stage(workspace,root,value,expected,*,confirmed=False):
    """Exclusive publication of one independently committed projection."""
    audit._require(confirmed is True,"explicit approved custody staging required")
    clean=projection.projection(value)
    actual=projection.content_digest(clean)
    audit._require(actual==audit._digest(expected),"source differs from independent native content pin")
    root=projection.private_root(workspace,root)
    target=root/(actual+".json")
    if target.exists() or target.is_symlink():
        # Never overwrite; an exact already-staged object is an idempotent
        # success only after the same strict private read verification.
        audit._require(projection.load(workspace,root,actual)==clean,"existing source object differs")
        return {"content_sha256":actual,"published_new":False}
    io.write(target,clean)
    audit._require(projection.load(workspace,root,actual)==clean,"staged source verification failed")
    return {"content_sha256":actual,"published_new":True}


def execute(args):
    workspace=args.workspace
    if args.command=="stage":
        return stage(workspace,args.source_root,
                     local._read(workspace,args.source,projection.MAX_ITEM_BYTES+1),
                     args.content_sha256,confirmed=args.confirm)
    if args.command=="check":
        return projection.check_all(workspace,args.source_root,
            local._read(workspace,args.plan,8*1024*1024),args.plan_sha256,
            local._read(workspace,args.roster,2*1024*1024),args.roster_sha256)
    audit._require(args.command=="prepare" and args.confirm,"explicit approved source roster preparation required")
    output=local._output(workspace,args.output)
    native_key,opaque_key=_keys(local._read(workspace,args.keys,4096))
    binding=local._read(workspace,args.holdout_binding,8*1024*1024)
    receipt=projection.prepare(
        local._read(workspace,args.manifest,32*1024*1024),
        local._read(workspace,args.receipt,2*1024*1024),native_key,opaque_key,
        local._read(workspace,args.metadata,4*1024*1024),
        local._read(workspace,args.settings,2*1024*1024),
        binding,args.holdout_binding_sha256,
        governance_basis_sha256=args.governance_basis_sha256)
    plan=binding["payload"]["audit_plan"]
    verified=projection.check_all(workspace,args.source_root,plan,plan["sha256"],
                                  receipt,receipt["sha256"])
    io.write(output,receipt)
    return {"roster_sha256":receipt["sha256"],"plan_sha256":plan["sha256"],
            "verified_objects":verified["verified_objects"]}


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        # Require the actual existing native workspace; do not silently
        # create a directory or accept a source root inside a buyer workspace.
        from . import buyer_agent
        buyer_agent.load(args.workspace)
        result=execute(args)
        print(audit._canonical(result).decode("ascii"))
        return 0
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError,RecursionError):
        print("Protected source custody operation refused; inspect approved local inputs and independent pins.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
