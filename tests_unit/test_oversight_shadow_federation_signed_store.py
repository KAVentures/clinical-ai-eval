"""Public-key-only signed federation durable admission and recovery."""
import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_replay_io as io
from caeval import oversight_shadow_federation as fed
from caeval import oversight_shadow_federation_store as shared
from caeval import oversight_shadow_federation_signatures as signing
from caeval import oversight_shadow_federation_signed_store as store
from caeval import oversight_shadow_federation_signed_store_cli as cli
from tests_unit.test_oversight_shadow_federation_signatures import (
    signed_study, signed_data, material, study, FROZEN, d,
)


def setup(signed_study,tmp_path):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    path=tmp_path/"signed-coordinator.sqlite"
    context=(plan,plan["sha256"],roster,roster["sha256"])
    created=store.initialize(path,*context)
    return path,context,receipts,pins,created["payload"]["head_sha256"]


def admit(path,context,head,site,receipts,pins):
    return store.admit(path,*context,head,site,receipts[site],pins[site]["signed_sha256"],
                       pins[site]["receipt_sha256"],confirmed=True)


def test_durable_public_key_only_path(signed_study,tmp_path):
    path,context,receipts,pins,h=setup(signed_study,tmp_path)
    plan,sites,seeds,roster=signed_study
    created=store.status(path,*context,h)
    assert created["payload"]["phase"]=="collecting"
    assert created["payload"]["journal_binding_sha256"]==store.binding(context[1],context[3])
    assert h==shared.genesis(store.binding(context[1],context[3]))
    with pytest.raises(audit.AuditError):
        shared.status(path,plan,plan["sha256"],h)
    with pytest.raises(audit.AuditError):
        store.export(path,*context,h,pins)
    first=admit(path,context,h,"alpha",receipts,pins)
    h2=first["payload"]["head_sha256"]
    assert store.status(path,*context,h2)==first
    assert "registered_frame" not in json.dumps(first)
    assert first["payload"]["admitted_signatures_reverified"]
    with pytest.raises(audit.AuditError):
        admit(path,context,h,"beta",receipts,pins)
    with pytest.raises(audit.AuditError):
        admit(path,context,h2,"alpha",receipts,pins)
    second=admit(path,context,h2,"gamma",receipts,pins)
    h3=second["payload"]["head_sha256"]
    with pytest.raises(audit.AuditError):
        store.finalize(path,*context,h3,pins,confirmed=True)
    final_pins=dict(pins,beta=None)
    with pytest.raises(audit.AuditError):
        store.finalize(path,*context,h3,final_pins)
    assert store.status(path,*context,h3)==second
    final=store.finalize(path,*context,h3,final_pins,confirmed=True)
    h4=final["payload"]["checkpoint"]["payload"]["head_sha256"]
    result=final["payload"]["report"]
    assert result==signing.aggregate(*context,{k:v for k,v in receipts.items() if k!="beta"},
                                    final_pins)
    assert store.export(path,*context,h4,final_pins)==final
    for func in (
        lambda:admit(path,context,h4,"beta",receipts,pins),
        lambda:store.finalize(path,*context,h4,final_pins,confirmed=True),
        lambda:store.export(path,*context,h4,pins),
        lambda:store.export(path,*context,h3,final_pins),
    ):
        with pytest.raises(audit.AuditError):
            func()
    backup=store.backup(path,*context,h4,final_pins)
    for k in sites:
        for secret in (sites[k]["key"],seeds[k]):
            assert secret.encode() not in path.read_bytes()
            assert secret not in json.dumps(backup)
    assert store.restore_new(tmp_path/"restored-signed.sqlite",*context,h4,final_pins,
                             backup,backup["sha256"])==final
    with pytest.raises(FileExistsError):
        store.restore_new(path,*context,h4,final_pins,backup,backup["sha256"])


def test_signature_invalid_admission_rolls_back(signed_study,tmp_path):
    path,context,receipts,pins,h=setup(signed_study,tmp_path)
    prior=store.status(path,*context,h)
    p=copy.deepcopy(receipts["alpha"]["payload"])
    value=p["signature_hex"]
    p["signature_hex"]=("1" if value[0]=="0" else "0")+value[1:]
    forged=audit._seal(signing.SIGNED,p)
    with pytest.raises(audit.AuditError):
        store.admit(path,*context,h,"alpha",forged,forged["sha256"],
                    pins["alpha"]["receipt_sha256"],confirmed=True)
    with pytest.raises(audit.AuditError):
        store.admit(path,*context,h,"alpha",receipts["alpha"],pins["alpha"]["signed_sha256"],
                    d("wrong"),confirmed=True)
    assert store.status(path,*context,h)==prior


def test_wrong_roster_and_shared_key_mode_cannot_open_signed_journal(signed_study,tmp_path):
    path,context,receipts,pins,h=setup(signed_study,tmp_path)
    plan,sites,seeds,roster=signed_study
    pub={k:signing.public_key(v) for k,v in seeds.items()}
    pub["alpha"]=signing.public_key(d("alternate"))
    changed=signing.freeze(plan,plan["sha256"],{"frozen_at":FROZEN,
        "key_governance_sha256":d("keys"),"site_public_keys":pub})
    with pytest.raises(audit.AuditError):
        store.status(path,plan,plan["sha256"],changed,changed["sha256"],h)
    plain=tmp_path/"shared.sqlite"
    original=shared.initialize(plain,plan,plan["sha256"])
    with pytest.raises(audit.AuditError):
        store.status(plain,*context,original["payload"]["head_sha256"])


def test_signed_concurrent_writers(signed_study,tmp_path):
    path,context,receipts,pins,h=setup(signed_study,tmp_path)
    def submit(site):
        try:
            return admit(path,context,h,site,receipts,pins)
        except audit.AuditError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        out=list(pool.map(submit,("alpha","beta")))
    winners=[r for r in out if r is not None]
    assert len(winners)==1
    assert store.status(path,*context,winners[0]["payload"]["head_sha256"])==winners[0]


def test_signed_history_tampering_with_resealed_hash_chain_still_fails_signature(signed_study,tmp_path):
    path,context,receipts,pins,h=setup(signed_study,tmp_path)
    first=admit(path,context,h,"alpha",receipts,pins)
    h2=first["payload"]["head_sha256"]
    # Model a malicious database writer that can rewrite the event hash
    # and even the supplied head, but cannot create a valid site signature.
    with sqlite3.connect(path) as conn:
        raw=conn.execute("SELECT payload FROM federation_events").fetchone()[0]
        env=json.loads(raw)
        data=env["payload"]["data"]
        sig=data["signed_receipt"]["payload"]["signature_hex"]
        data["signed_receipt"]["payload"]["signature_hex"]=("1" if sig[0]=="0" else "0")+sig[1:]
        forged=audit._seal(signing.SIGNED,data["signed_receipt"]["payload"])
        data["signed_receipt"]=forged
        data["pins"]["signed_sha256"]=forged["sha256"]
        rewritten=audit._seal(shared.EVENT,env["payload"])
        encoded=audit._canonical(rewritten).decode("ascii")
        conn.execute("UPDATE federation_events SET event_sha256=?,payload=?",
                     (rewritten["sha256"],encoded))
        conn.execute("UPDATE federation_meta SET head_sha256=?,total_bytes=?",
                     (rewritten["sha256"],len(encoded)))
    with pytest.raises(audit.AuditError):
        store.status(path,*context,h2)
    with pytest.raises(audit.AuditError,match="signature"):
        store.status(path,*context,rewritten["sha256"])


def test_signed_and_shared_publication_mutually_exclusive(signed_study,tmp_path):
    plan,sites,seeds,roster=signed_study
    a=sites["alpha"]
    folder=tmp_path/"released"
    folder.mkdir(mode=0o700)
    receipt=store.publish_site_once(folder,*material(plan,roster,a),seeds["alpha"],confirmed=True)
    path=folder/receipt["payload"]["receipt_filename"]
    assert io.read(path)["schema"]==signing.SIGNED
    assert receipt["payload"]["signed_sha256"]==io.read(path)["sha256"]
    with pytest.raises(FileExistsError):
        store.publish_site_once(folder,*material(plan,roster,a),seeds["alpha"],confirmed=True)
    with pytest.raises(FileExistsError):
        shared.publish_site_once(folder,plan,plan["sha256"],a["label"],*a["context"],
            a["package"],a["package"]["sha256"],a["head"],a["key"],confirmed=True)
    assert len(list(folder.iterdir()))==1


def test_signed_recovery_rejects_changed_pin_report_and_authority(signed_study,tmp_path):
    path,context,receipts,pins,h=setup(signed_study,tmp_path)
    final=store.finalize(path,*context,h,dict.fromkeys(pins),confirmed=True)
    final_head=final["payload"]["checkpoint"]["payload"]["head_sha256"]
    pinmap=dict.fromkeys(pins)
    recovery=store.backup(path,*context,final_head,pinmap)
    for kind in ("authority","checkpoint","event","binding"):
        body=copy.deepcopy(recovery["payload"])
        if kind=="authority":
            body["deployment_authorized"]=True
        elif kind=="checkpoint":
            body["checkpoint"]["payload"]["admitted_site_count"]=2
        elif kind=="event":
            body["events"][0]["payload"]["data"]["report_sha256"]=d("other")
        else:
            body["journal_binding_sha256"]=d("different")
        forged=audit._seal(store.BACKUP,body)
        with pytest.raises(audit.AuditError):
            store.verify_backup(*context,final_head,pinmap,forged,forged["sha256"])


def test_cli_coordinator_has_no_private_key_arguments(signed_study,tmp_path):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    folder=tmp_path/"cli-signed"
    folder.mkdir(mode=0o700)
    for name,value in (("plan",plan),("roster",roster),("alpha",receipts["alpha"]),
                       ("pins",dict(pins,beta=None,gamma=None))):
        io.write(folder/(name+".json"),value)
    p=["--plan",str(folder/"plan.json"),"--plan-sha256",plan["sha256"],
       "--signing",str(folder/"roster.json"),"--signing-sha256",roster["sha256"],
       "--journal",str(folder/"journal.sqlite")]
    init=folder/"init.json"
    assert cli.main(["initialize",*p,"--output",str(init)])==0
    h=io.read(init)["payload"]["head_sha256"]
    admitted=folder/"admitted.json"
    assert cli.main(["admit",*p,"--expected-head",h,"--site","alpha",
        "--signed",str(folder/"alpha.json"),"--signed-sha256",pins["alpha"]["signed_sha256"],
        "--receipt-sha256",pins["alpha"]["receipt_sha256"],"--confirm","--output",str(admitted)])==0
    h=io.read(admitted)["payload"]["head_sha256"]
    final=folder/"final.json"
    assert cli.main(["finalize",*p,"--expected-head",h,"--pins",str(folder/"pins.json"),
        "--confirm","--output",str(final)])==0
    assert io.read(final)["payload"]["report"]["payload"]["received_site_signatures_verified"]
