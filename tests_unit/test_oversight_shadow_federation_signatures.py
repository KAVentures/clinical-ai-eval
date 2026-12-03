"""Ed25519 federation receipt verification with independently pinned public keys."""
import copy
import json

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_replay_io as io
from caeval import oversight_shadow_federation as fed
from caeval import oversight_shadow_federation_signatures as signing
from caeval import oversight_shadow_federation_signatures_cli as cli
from tests_unit.test_oversight_shadow_federation import study, FROZEN, d


@pytest.fixture
def signed_study(study):
    plan,sites=study
    seeds={name:d("signing-seed-"+name) for name in sites}
    pubs={name:signing.public_key(seed) for name,seed in seeds.items()}
    roster=signing.freeze(plan,plan["sha256"],{"frozen_at":FROZEN,
        "key_governance_sha256":d("keys"),"site_public_keys":pubs})
    return plan,sites,seeds,roster


def material(plan,roster,s):
    return (plan,plan["sha256"],roster,roster["sha256"],s["label"],
            *s["context"],s["package"],s["package"]["sha256"],s["head"],s["key"])


def signed_data(signed_study):
    plan,sites,seeds,roster=signed_study
    receipts={name:signing.prepare(*material(plan,roster,s),seeds[name],confirmed=True)
              for name,s in sites.items()}
    pins={name:{"signed_sha256":r["sha256"],
                "receipt_sha256":r["payload"]["statement"]["site_receipt_sha256"]}
          for name,r in receipts.items()}
    return receipts,pins


def test_standard_ed25519_known_answer_vector():
    # RFC 8032, section 7.1, TEST 1. Public test data, not a real signing key.
    seed=("9d61b19deffd5a60ba844af492ec2cc4"
          "4449c5697b326919703bac031cae7f60")
    expected=("d75a980182b10ab7d54bfed3c964073a"
              "0ee172f3daa62325af021a68f707511a")
    assert signing.public_key(seed)==expected


def test_signed_receipts_and_public_only_aggregation(signed_study):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    for name,s in sites.items():
        assert signing.verify_local(*material(plan,roster,s),receipts[name],
                                    pins[name]["signed_sha256"],pins[name]["receipt_sha256"])
        data=json.dumps(receipts[name])
        assert seeds[name] not in data and s["key"] not in data
        assert "unit-0" not in data and "patient_group_key" not in data
    report=signing.aggregate(plan,plan["sha256"],roster,roster["sha256"],receipts,pins)
    p=report["payload"]
    assert p["received_site_signatures_verified"]
    assert not p["site_mac_keys_required"] and not p["site_signing_seeds_required"]
    assert not p["key_ownership_independently_verified"]
    assert not p["trusted_timestamp_verified"]
    projection=p["aggregate"]["payload"]
    assert projection["asymmetric_site_signatures_verified"]
    assert not projection["received_receipt_macs_verified"]
    assert projection["site_state_counts"]["released_registered_frame"]==1
    assert projection["site_state_counts"]["suppressed_small_cells"]==1
    assert projection["site_state_counts"]["withheld_unreconciled_frame"]==1
    assert projection["pooled_risk_estimate"] is None
    assert not projection["deployment_authorized"]
    assert signing.verify_report(plan,plan["sha256"],roster,roster["sha256"],
                                 receipts,pins,report,report["sha256"])


def test_signed_missing_site_inventory(signed_study):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    pins=dict(pins,beta=None,gamma=None)
    result=signing.aggregate(plan,plan["sha256"],roster,roster["sha256"],
                             {"alpha":receipts["alpha"]},pins)
    p=result["payload"]["aggregate"]["payload"]
    assert p["received_sites"]==1 and p["site_state_counts"]["not_received"]==2
    assert not p["all_sites_received"]


@pytest.mark.parametrize("change",["duplicate_key","extra_site","missing_site","late",
                                  "early","bad_public_key"])
def test_invalid_signing_roster(signed_study,change):
    plan,sites,seeds,roster=signed_study
    pubs={name:signing.public_key(seed) for name,seed in seeds.items()}
    raw={"frozen_at":FROZEN,"key_governance_sha256":d("keys"),"site_public_keys":pubs}
    if change=="duplicate_key":
        pubs["alpha"]=pubs["beta"]
    elif change=="extra_site":
        pubs["extra"]=signing.public_key(d("extra"))
    elif change=="missing_site":
        pubs.pop("beta")
    elif change=="late":
        raw["frozen_at"]="2026-01-02T00:00:01Z"
    elif change=="early":
        raw["frozen_at"]="2026-01-01T11:59:59Z"
    else:
        pubs["alpha"]="bad-key"
    with pytest.raises(audit.AuditError):
        signing.freeze(plan,plan["sha256"],raw)


def test_seed_cannot_be_wrong_or_reused_mac_key(signed_study):
    plan,sites,seeds,roster=signed_study
    a=sites["alpha"]
    with pytest.raises(audit.AuditError,match="explicit"):
        signing.prepare(*material(plan,roster,a),seeds["alpha"])
    with pytest.raises(audit.AuditError,match="differs from frozen"):
        signing.prepare(*material(plan,roster,a),seeds["beta"],confirmed=True)
    with pytest.raises(audit.AuditError,match="must differ"):
        signing.prepare(*material(plan,roster,a),a["key"],confirmed=True)


@pytest.mark.parametrize("mutation",["signature","statement","receipt","cross_site",
                                     "pin","receipt_pin","wrong_roster"])
def test_signature_and_receipt_attack_rejected(signed_study,mutation):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    if mutation=="cross_site":
        receipts["alpha"]=receipts["beta"]
        pins["alpha"]=pins["beta"]
    elif mutation=="pin":
        pins["alpha"]["signed_sha256"]=d("bad")
    elif mutation=="receipt_pin":
        pins["alpha"]["receipt_sha256"]=d("bad")
    elif mutation=="wrong_roster":
        pubs={name:signing.public_key(seed) for name,seed in seeds.items()}
        pubs["alpha"]=signing.public_key(d("attacker"))
        roster=signing.freeze(plan,plan["sha256"],{"frozen_at":FROZEN,
            "key_governance_sha256":d("keys"),"site_public_keys":pubs})
    else:
        payload=copy.deepcopy(receipts["alpha"]["payload"])
        if mutation=="signature":
            signature=payload["signature_hex"]
            payload["signature_hex"]=("1" if signature[0]=="0" else "0")+signature[1:]
        elif mutation=="statement":
            payload["statement"]["clinical_validation"]=True
        else:
            body=payload["statement"]["site_receipt"]["payload"]["body"]
            body["release_state"]="suppressed_small_cells"
            body["registered_frame"]=None
            body["logical_registered_event_rate_range"]=None
            modified=audit._seal(fed.RECEIPT,payload["statement"]["site_receipt"]["payload"])
            payload["statement"]["site_receipt"]=modified
            payload["statement"]["site_receipt_sha256"]=modified["sha256"]
            pins["alpha"]["receipt_sha256"]=modified["sha256"]
        receipts["alpha"]=audit._seal(signing.SIGNED,payload)
        pins["alpha"]["signed_sha256"]=receipts["alpha"]["sha256"]
    with pytest.raises(audit.AuditError):
        signing.aggregate(plan,plan["sha256"],roster,roster["sha256"],receipts,pins)


def test_signed_site_count_projection_equals_original_mac_projection_except_auth(signed_study):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    actual=signing.aggregate(plan,plan["sha256"],roster,roster["sha256"],receipts,pins)
    original={s:r["payload"]["statement"]["site_receipt"] for s,r in receipts.items()}
    original_pins={s:p["receipt_sha256"] for s,p in pins.items()}
    keys={s:v["key"] for s,v in sites.items()}
    mac=fed.aggregate(plan,plan["sha256"],original,original_pins,keys)["payload"]
    expected=dict(mac,asymmetric_site_signatures_verified=True,received_receipt_macs_verified=False)
    assert actual["payload"]["aggregate"]["payload"]==expected


def test_public_only_cli_and_private_seed_file(signed_study,tmp_path):
    plan,sites,seeds,roster=signed_study
    receipts,pins=signed_data(signed_study)
    folder=tmp_path/"signed"
    folder.mkdir(mode=0o700)
    for name,value in (("plan",plan),("signing",roster),("receipts",receipts),("pins",pins)):
        io.write(folder/(name+".json"),value)
    p=["--plan",str(folder/"plan.json"),"--plan-sha256",plan["sha256"],
       "--signing",str(folder/"signing.json"),"--signing-sha256",roster["sha256"]]
    result=folder/"aggregate.json"
    assert cli.main(["aggregate",*p,"--signed-receipts",str(folder/"receipts.json"),
                     "--pins",str(folder/"pins.json"),"--output",str(result)])==0
    assert io.read(result)==signing.aggregate(plan,plan["sha256"],roster,roster["sha256"],receipts,pins)
    seed=folder/"seed.json"
    io.write(seed,{"seed_hex":seeds["alpha"]})
    output=folder/"public.json"
    assert cli.main(["public-key","--signing-seed",str(seed),"--output",str(output)])==0
    assert io.read(output)["payload"]["public_key_hex"]==signing.public_key(seeds["alpha"])
    assert seeds["alpha"] not in output.read_text()
