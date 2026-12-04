"""Portable source evidence chronology and exact canonical dossier replay."""
import copy
import os

import pytest

from caeval import institution_access as access
from caeval import oversight_audit as audit
from caeval import oversight_native_audit as native
from caeval import oversight_native_audit_cli as native_cli
from caeval import oversight_native_source as source
from caeval import oversight_native_source_dossier as dossier
from caeval import oversight_native_source_dossier_cli as verifier
from caeval import oversight_institution_cli as local
from caeval import oversight_replay_io as io
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_native_source import prepared, packet, release, verdict, d
from tests_unit.test_oversight_native_audit import finish, head, PASSWORD
from tests_unit.test_oversight_institution_live import private_directory

pytestmark=pytest.mark.skipif(os.name!="posix" or not hasattr(os,"O_NOFOLLOW") or
                               os.open not in os.supports_dir_fd,
                               reason="owner-only POSIX native source custody required")


def final_package(prepared):
    ws,custody,plan,roster,objects,ident=prepared
    root,actors,_=ws
    # Deliberately leave some reference and delivery rows incomplete.
    # A portable dossier must preserve both rather than infer success.
    pa=packet(ws,ident,"a")
    pb=packet(ws,ident,"b")
    first=pa["payload"]["assignments"][0]["unit_id"]
    second=pa["payload"]["assignments"][1]["unit_id"]
    release(ws,custody,ident,"a",pa,first)
    release(ws,custody,ident,"a",pa,second)
    verdict(ws,ident,"a",pa,first,"event")
    release(ws,custody,ident,"b",pb,first)
    verdict(ws,ident,"b",pb,first,"non_event")
    pc=packet(ws,ident,"c")
    release(ws,custody,ident,"c",pc,first)
    verdict(ws,ident,"c",pc,first,"event")
    final=finish(ws,ident)
    final_head=head(final)
    original=native.dossier(root,actors["owner"],ident,final_head)
    binding=native.manager_status(root,actors["owner"],ident)["payload"]["binding"]
    pins={"expected_study":ident,"expected_binding":binding["sha256"],
          "expected_roster":roster["sha256"],"expected_dossier":original["sha256"],
          "expected_head":final_head}
    package=dossier.export(root,actors["owner"],ident,binding["sha256"],
                           roster["sha256"],original["sha256"],final_head)
    return package,pins,original


def test_portable_source_evidence_replays_original_dossier_and_unknowns(prepared):
    package,pins,original=final_package(prepared)
    p=package["payload"]
    assert p["canonical_ledger_dossier"]==original
    assert ledger.verify_dossier(p["canonical_ledger_dossier"],pins["expected_dossier"],pins["expected_head"])
    verified=dossier.verify(package,package["sha256"],**pins)["payload"]
    assert verified["exact_portable_replay_verified"]
    report=verified["timeline_report"]
    assert report["first_delivery_count"]==4
    assert report["submitted_reference_count"]==3
    assert report["released_not_submitted_count"]==1
    assert not verified["external_source_bytes_checked"]
    assert not verified["historical_actor_authenticity_verified"]
    assert not verified["trusted_timestamp_verified"]
    assert not verified["deployment_authorized"]
    for private in (b"Synthetic fictional",b"private-native-record",b"private-native-patient",
                    b"native_key_hex",b"opaque_key_hex"):
        assert private not in audit._canonical(package)
    ws,custody,_,_,_,_=prepared
    root,actors,_=ws
    # Offline source disappearance does not change exact metadata replay;
    # neither does it establish source availability.
    for f in custody.iterdir():
        f.unlink()
    assert dossier.verify(package,package["sha256"],**pins)["payload"]["exact_portable_replay_verified"]
    with access.db(root) as conn:
        assert source.inspect_connection(conn)["payload"]["first_delivery_count"]==4


def test_portable_source_dossier_independent_pin_and_role_boundaries(prepared):
    package,pins,_=final_package(prepared)
    for key in pins:
        changed=dict(pins,**{key:d("wrong:"+key)})
        with pytest.raises(audit.AuditError):
            dossier.verify(package,package["sha256"],**changed)
    with pytest.raises(audit.AuditError):
        dossier.verify(package,d("wrong package"),**pins)
    ws,_,_,_,_,ident=prepared
    root,actors,_=ws
    for who in ("a","b","c","observer","other","unassigned"):
        with pytest.raises(access.AccessDenied):
            dossier.export(root,actors[who],ident,pins["expected_binding"],pins["expected_roster"],
                           pins["expected_dossier"],pins["expected_head"])
    admin=dossier.export(root,actors["admin"],ident,pins["expected_binding"],pins["expected_roster"],
                         pins["expected_dossier"],pins["expected_head"])
    assert admin==package


@pytest.mark.parametrize("kind",[
    "missing_release","duplicate_release","release_before_draw","release_after_final",
    "wrong_packet","wrong_projection","wrong_actor","wrong_unit","wrong_study",
    "mutation_sequence_collision","wrong_mutation_actor","wrong_mutation_digest",
    "wrong_mutation_action","missing_mutation","forged_summary","false_authority",
    "extra_content",
])
def test_resealed_portable_source_evidence_tampering(prepared,kind):
    package,pins,_=final_package(prepared)
    p=copy.deepcopy(package["payload"])
    deliveries=p["first_release_audit_index"]
    mutations=p["native_mutation_audit_index"]
    if kind=="missing_release":
        deliveries.pop(0)
    elif kind=="duplicate_release":
        deliveries.insert(1,copy.deepcopy(deliveries[0]))
    elif kind=="release_before_draw":
        deliveries[0]["audit_seq"]=mutations[0]["audit_seq"]
    elif kind=="release_after_final":
        deliveries[0]["audit_seq"]=mutations[-1]["audit_seq"]+10
        deliveries.sort(key=lambda r:r["audit_seq"])
    elif kind in ("wrong_packet","wrong_projection","wrong_actor","wrong_unit","wrong_study"):
        key={"wrong_packet":"packet_sha256","wrong_projection":"projection_sha256",
             "wrong_actor":"reviewer_id","wrong_unit":"unit_id","wrong_study":"native_study_id"}[kind]
        value="unassigned" if key=="reviewer_id" else "unknown-unit" if key=="unit_id" else d(kind)
        body=dict(deliveries[0]["receipt"]["payload"],**{key:value})
        deliveries[0]["receipt"]=audit._seal(source.SCHEMA,body)
    elif kind=="mutation_sequence_collision":
        mutations[1]["audit_seq"]=mutations[0]["audit_seq"]
    elif kind=="wrong_mutation_actor":
        mutations[0]["actor_id"]="other"
    elif kind=="wrong_mutation_digest":
        mutations[0]["event_sha256"]=d("other")
    elif kind=="wrong_mutation_action":
        mutations[0]["action"]="protected-native-audit-reviews"
    elif kind=="missing_mutation":
        mutations.pop()
    elif kind=="forged_summary":
        p["timeline_report"]["released_not_submitted_count"]=99
    elif kind=="false_authority":
        p["deployment_authorized"]=True
    elif kind=="extra_content":
        p["clinical_text"]="not allowed"
    forged=audit._seal(dossier.SCHEMA,p)
    with pytest.raises(audit.AuditError):
        dossier.verify(forged,forged["sha256"],**pins)


def test_native_source_dossier_cli_and_offline_independent_verification(prepared,tmp_path,monkeypatch):
    package,pins,_=final_package(prepared)
    ws,_,_,_,_,ident=prepared
    root,_,_=ws
    private=private_directory(tmp_path.resolve()/"portable")
    package_path=private/"source-dossier.json"
    verify_path=private/"verified.json"
    monkeypatch.setattr(local,"_password",lambda:PASSWORD)
    native_args=["--workspace",str(root),"--user","owner","source-dossier",
          "--study",ident,"--head",pins["expected_head"],"--binding-sha256",pins["expected_binding"],
          "--roster-sha256",pins["expected_roster"],"--ledger-dossier-sha256",pins["expected_dossier"],
          "--output",str(package_path)]
    assert native_cli.main(native_args)==0
    assert io.read(package_path)==package
    args=["--package",str(package_path),"--package-sha256",package["sha256"],
          "--study",ident,"--binding-sha256",pins["expected_binding"],"--roster-sha256",pins["expected_roster"],
          "--ledger-dossier-sha256",pins["expected_dossier"],"--head",pins["expected_head"],
          "--output",str(verify_path)]
    assert verifier.main(args)==0
    assert io.read(verify_path)==dossier.verify(package,package["sha256"],**pins)
    assert verifier.main(args)==2
