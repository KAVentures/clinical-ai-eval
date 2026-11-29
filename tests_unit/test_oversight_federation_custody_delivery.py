"""Selective signed site delivery and proof-bound local custody reviews."""
import copy
import itertools
import json

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_federation_custody_delivery as delivery
from caeval import oversight_federation_custody_delivery_cli as cli
from caeval import oversight_federation_custody_review as review
from caeval import oversight_replay_io as io
from caeval import oversight_shadow_federation_signatures as signing
from tests_unit.test_oversight_federation_custody_review import (
    reviewed, completed, locked, native, workspace, signed_study, study,
    materials, AT, SOURCE, KEY, d,
)


@pytest.fixture
def delivered(reviewed):
    completed,context,seeds,spec,statements,pins,report=reviewed
    anchor=delivery.anchor(*context)
    a=delivery.prepare_delivery(*context,anchor,anchor["sha256"],"alpha",confirmed=True)
    g=delivery.prepare_delivery(*context,anchor,anchor["sha256"],"gamma",confirmed=True)
    return reviewed,anchor,{"alpha":a,"gamma":g}


def local_context(delivered,site="alpha"):
    reviewed,anchor,site_packages=delivered
    context=reviewed[1]
    packet=site_packages[site]
    return (*context[:4],anchor,anchor["sha256"],packet,packet["sha256"],site)


def test_selective_site_delivery_matches_exact_original_terminal_receipt(delivered):
    reviewed,anchor,site_packages=delivered
    completed,context,seeds,spec,statements,pins,report=reviewed
    assert delivery.verify_anchor(*context,anchor,anchor["sha256"])
    assert anchor["payload"]["site_count"]==3
    assert anchor["payload"]["complete_terminal_pin_roster_committed"]
    assert not anchor["payload"]["anchor_signature_present"]
    assert not anchor["payload"]["external_anchor_custody_independently_verified"]
    assert "site_receipt_pins" not in json.dumps(anchor)
    assert "registered_episodes" not in json.dumps(anchor)
    for site,packet in site_packages.items():
        result=delivery.verify_delivery(*local_context(delivered,site))["payload"]
        assert result["merkle_inclusion_verified_under_pinned_anchor"]
        assert result["original_site_signature_verified"]
        assert not result["full_terminal_history_replayed_locally"]
        assert not result["external_anchor_custody_verified"]
        assert not result["clinical_validation"]
        assert len(packet["payload"]["authentication_path"])==2
        assert packet["payload"]["site_receipt_pins"]==context[-1][site]
        assert packet["payload"]["signed_site_receipt"]["sha256"]==context[-1][site]["signed_sha256"]
        assert not packet["payload"]["other_site_receipts_included"]
        assert not packet["payload"]["full_recovery_included"]
        other="gamma" if site=="alpha" else "alpha"
        assert context[-1][other]["signed_sha256"] not in json.dumps(packet)
        assert context[-1][other]["receipt_sha256"] not in json.dumps(packet)
    assert "registered_episodes" not in json.dumps(site_packages["gamma"])
    assert "registered_episodes" in json.dumps(site_packages["alpha"])


def test_selective_source_review_reproduces_canonical_full_history_statement(delivered):
    reviewed,anchor,site_packages=delivered
    completed,context,seeds,spec,statements,pins,report=reviewed
    a=completed[1][1]["alpha"]
    statement=delivery.prepare_local_replay(*local_context(delivered),AT,d("replay"),
        *a["context"],a["package"],a["package"]["sha256"],a["head"],a["key"],
        seeds["alpha"][SOURCE],confirmed=True)
    assert statement==statements["alpha"][SOURCE]
    governance=delivery.prepare_finding(*local_context(delivered),KEY,"no_known_key_concern",
        AT,d("key-review"),seeds["alpha"][KEY],confirmed=True)
    assert governance==statements["alpha"][KEY]
    adverse=delivery.prepare_finding(*local_context(delivered,"gamma"),KEY,"key_revoked",
        AT,d("revocation"),seeds["gamma"][KEY],confirmed=True)
    assert adverse==statements["gamma"][KEY]
    rebuilt={site:dict(roles) for site,roles in statements.items()}
    rebuilt["alpha"][SOURCE]=statement
    rebuilt["alpha"][KEY]=governance
    rebuilt["gamma"][KEY]=adverse
    assert review.analyze(*context,rebuilt,pins)==report
    with pytest.raises(audit.AuditError,match="requires exact local replay"):
        delivery.prepare_finding(*local_context(delivered),SOURCE,"exact_local_replay_checked",
            AT,d("replay"),seeds["alpha"][SOURCE],confirmed=True)


def test_no_delivery_for_missing_site_or_without_confirmation(delivered):
    reviewed,anchor,site_packages=delivered
    context=reviewed[1]
    for site,confirmed in (("alpha",False),("beta",True),("unknown",True)):
        with pytest.raises(audit.AuditError):
            delivery.prepare_delivery(*context,anchor,anchor["sha256"],site,confirmed=confirmed)


@pytest.mark.parametrize("kind",["wrong_anchor_pin","wrong_delivery_pin","wrong_site","cross_site",
    "wrong_root","wrong_context","wrong_report","wrong_review","wrong_recovery","wrong_head",
    "wrong_site_count","wrong_algorithm","wrong_flags","path_changed","path_short","path_long",
    "path_swapped","pin_changed","receipt_changed","receipt_extra","extra_field","absent_pin"])
def test_delivery_proof_and_scope_substitution_rejected(delivered,kind):
    reviewed,anchor,packets=delivered
    context=reviewed[1]
    args=list(local_context(delivered))
    if kind=="wrong_anchor_pin":
        args[5]=d("wrong anchor pin")
    elif kind=="wrong_delivery_pin":
        args[7]=d("wrong delivery pin")
    elif kind=="wrong_site":
        args[8]="beta"
    elif kind=="cross_site":
        args[6:8]=packets["gamma"],packets["gamma"]["sha256"]
    elif kind.startswith("wrong_"):
        body=copy.deepcopy(anchor["payload"])
        field={"wrong_root":"root_sha256","wrong_context":"context_sha256",
               "wrong_report":"terminal_signed_report_sha256","wrong_review":"review_plan_sha256",
               "wrong_recovery":"terminal_recovery_sha256","wrong_head":"terminal_head_sha256",
               "wrong_site_count":"site_count","wrong_algorithm":"tree_algorithm",
               "wrong_flags":"clinical_validation"}[kind]
        body[field]=3+1 if kind=="wrong_site_count" else True if kind=="wrong_flags" else (
            "invalid" if kind=="wrong_algorithm" else d("forged "+kind))
        forged=audit._seal(delivery.ANCHOR,body)
        args[4:6]=forged,forged["sha256"]
    else:
        body=copy.deepcopy(packets["alpha"]["payload"])
        path=body["authentication_path"]
        if kind=="path_changed":
            path[0]=d("wrong sibling")
        elif kind=="path_short":
            path.pop()
        elif kind=="path_long":
            path.append(d("extra"))
        elif kind=="path_swapped":
            path.reverse()
        elif kind=="pin_changed":
            body["site_receipt_pins"]["signed_sha256"]=d("other receipt")
        elif kind=="receipt_changed":
            body["signed_site_receipt"]["payload"]["statement"]["site_receipt_sha256"]=d("other")
        elif kind=="receipt_extra":
            body["signed_site_receipt"]["payload"]["extra"]="OTHER"
        elif kind=="extra_field":
            body["other_site_receipt"]=packets["gamma"]
        else:
            body["site_receipt_pins"]=None
        forged=audit._seal(delivery.DELIVERY,body)
        args[6:8]=forged,forged["sha256"]
    with pytest.raises(audit.AuditError):
        delivery.verify_delivery(*args)


def test_forged_anchor_cannot_pass_full_terminal_verification(delivered):
    reviewed,anchor,packets=delivered
    context=reviewed[1]
    body=copy.deepcopy(anchor["payload"])
    body["root_sha256"]=d("attacker root")
    forged=audit._seal(delivery.ANCHOR,body)
    with pytest.raises(audit.AuditError):
        delivery.verify_anchor(*context,forged,forged["sha256"])
    with pytest.raises(audit.AuditError):
        delivery.prepare_delivery(*context,forged,forged["sha256"],"alpha",confirmed=True)


def test_merkle_tree_exhaustive_small_rosters_and_all_supported_sizes():
    context=d("merkle-context")
    tested=0
    for n in range(2,31):
        sites=[f"site-{i:02}" for i in range(n)]
        patterns=itertools.product((False,True),repeat=n) if n<=7 else (
            tuple((i+j)%3!=0 for i in range(n)) for j in range(3))
        for pattern in patterns:
            pins={s:{"signed_sha256":d("signed:"+s),"receipt_sha256":d("receipt:"+s)}
                    if present else None for s,present in zip(sites,pattern)}
            levels=delivery._tree(context,sites,pins)
            root=levels[-1][0]
            assert len(levels)==(n-1).bit_length()+1
            for index,site in enumerate(sites):
                path=delivery._path(levels,index)
                assert delivery._root_from_path(context,sites,site,pins[site],path)==root
                assert delivery._root_from_path(d("different context"),sites,site,pins[site],path)!=root
                altered=None if pins[site] else {
                    "signed_sha256":d("changed signed"),"receipt_sha256":d("changed receipt")}
                assert delivery._root_from_path(context,sites,site,altered,path)!=root
                other=sites[(index+1)%n]
                assert delivery._root_from_path(context,sites,other,pins[site],path)!=root
                tested+=1
    assert tested>1000


def test_selective_local_review_checks_original_local_pins_and_role(delivered):
    reviewed,anchor,packets=delivered
    completed,context,seeds,spec,statements,pins,report=reviewed
    a=completed[1][1]["alpha"]
    inputs=(*a["context"],a["package"],a["package"]["sha256"],a["head"],a["key"],seeds["alpha"][SOURCE])
    for i,value in ((1,d("other snapshot")),(3,d("other protocol")),(5,d("other local export")),
                    (6,d("other local head")),(7,d("other MAC")),(8,seeds["alpha"][KEY])):
        changed=list(inputs)
        changed[i]=value
        with pytest.raises(audit.AuditError):
            delivery.prepare_local_replay(*local_context(delivered),AT,d("replay"),*changed,confirmed=True)
    with pytest.raises(audit.AuditError):
        delivery.prepare_local_replay(*local_context(delivered),AT,d("replay"),*inputs)


def test_cli_selective_delivery_and_key_finding_without_full_history_at_reviewer(delivered,tmp_path):
    reviewed,anchor,packets=delivered
    completed,context,seeds,spec,statements,pins,report=reviewed
    lock,lock_pin,plan,plan_pin,recovery,recovery_pin,head,site_pins=context
    folder=tmp_path/"selective-site-review"
    folder.mkdir(mode=0o700)
    for name,value in (("lock",lock),("review",plan),("anchor",anchor),("delivery",packets["alpha"]),
                       ("reviewer-seed",{"seed_hex":seeds["alpha"][KEY]})):
        io.write(folder/(name+".json"),value)
    p=[]
    for name,pin in (("lock",lock_pin),("review",plan_pin),("anchor",anchor["sha256"]),
                     ("delivery",packets["alpha"]["sha256"])):
        p.extend(("--"+name,str(folder/(name+".json")),"--"+name+"-sha256",pin))
    p.extend(("--site","alpha"))
    out=folder/"verified.json"
    assert cli.main(["verify-delivery",*p,"--output",str(out)])==0
    assert io.read(out)["payload"]["original_site_signature_verified"]
    finding=folder/"finding.json"
    assert cli.main(["finding",*p,"--role",KEY,"--finding","no_known_key_concern",
        "--observed-at",AT,"--basis-sha256",d("key-review"),
        "--reviewer-seed",str(folder/"reviewer-seed.json"),"--confirm","--output",str(finding)])==0
    assert io.read(finding)==statements["alpha"][KEY]
    assert not (folder/"recovery.json").exists()
    assert not (folder/"site-pins.json").exists()
