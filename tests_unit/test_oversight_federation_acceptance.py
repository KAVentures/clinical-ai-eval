"""Whole synthetic federation lifecycle acceptance through canonical services."""
import copy
import json

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_federation_acceptance as acceptance
from caeval import oversight_federation_custody_review as review
from caeval import oversight_replay_io as io


@pytest.mark.parametrize("preset",acceptance.PRESETS)
def test_disposable_full_federation_acceptance(preset):
    result=acceptance.run(preset)
    p=acceptance.validate_receipt(result,result["sha256"])
    assert p["preset"]==preset
    assert p["all_checks_passed"] and p["native_accounts_and_database_exercised"]
    assert tuple(row["check_id"] for row in p["checks"])==acceptance.CHECK_IDS
    assert all(row["passed"] is True for row in p["checks"])
    assert p["native_withdrawal_performed"] is (preset!="complete")
    assert p["native_withdrawals"]==int(preset!="complete")
    assert p["native_final_association_state"]==("acknowledged_metadata_only" if preset=="complete" else "withdrawn")
    assert p["real_clinical_data_used"] is False and p["actual_hospital_it_acceptance"] is False
    assert p["native_router_mounted_and_http_tested"] is False
    assert not p["clinical_validation"] and not p["deployment_authorized"]
    serialized=json.dumps(result)
    for token in ("site-a","site-b","site-c","native-site","signature_hex","public_key_hex",
                  "registered_episodes","patient_group_key","password","secret","workspace/"):
        assert token not in serialized


@pytest.fixture
def receipt():
    # The actual full path is already exercised above. For structural
    # mutation tests use a clearly synthetic fixture, not a purported
    # record of test execution or an authoritative clinical receipt.
    expected={key:0 for key in review.STATES}
    expected[review.STATES[3]]=3
    p={"preset":"complete","fixture_kind":"synthetic_disposable_native_workspace",
        "checks":[{"check_id":key,"passed":True} for key in acceptance.CHECK_IDS],
        "all_checks_passed":True,
        "site_release_counts":{value:1 for value in acceptance.EXPECTED_RELEASE.values()},
        "custody_review_state_counts":expected,
        "native_final_association_state":"acknowledged_metadata_only",
        "native_withdrawal_performed":False,"native_registrations":1,
        "native_report_admissions":1,"native_withdrawals":0,
        "native_accounts_and_database_exercised":True,
        "native_router_mounted_and_http_tested":False,"actual_hospital_it_acceptance":False,
        "trusted_external_time_verified":False,"real_clinical_data_used":False,
        "network_model_execution_performed":False,"bytewise_deterministic_replay_claimed":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False}
    return audit._seal(acceptance.SCHEMA,p)


@pytest.mark.parametrize("kind",[
    "missing_check","duplicate_check","unknown_check","failed_check","truthy_check",
    "wrong_preset","site_count","release_category","custody_count","withdrawn",
    "false_execution","true_clinical","true_hospital","true_http","true_patient",
    "truthy_authority","extra_data","reordered_checks",
])
def test_structural_receipt_rejects_malformed_or_overclaiming_inputs(receipt,kind):
    p=copy.deepcopy(receipt["payload"])
    assert acceptance.validate_receipt(receipt,receipt["sha256"])==p
    if kind=="missing_check":
        p["checks"].pop()
    elif kind=="duplicate_check":
        p["checks"][-1]=p["checks"][0]
    elif kind=="unknown_check":
        p["checks"][0]["check_id"]="unregistered-check"
    elif kind=="failed_check":
        p["checks"][0]["passed"]=False
    elif kind=="truthy_check":
        p["checks"][0]["passed"]=1
    elif kind=="wrong_preset":
        p["preset"]="missing_and_revoked"
    elif kind=="site_count":
        p["site_release_counts"]["released_registered_frame"]=2
    elif kind=="release_category":
        p["site_release_counts"]["withheld_unreconciled_frame"]=0
    elif kind=="custody_count":
        p["custody_review_state_counts"][review.STATES[3]]=2
        p["custody_review_state_counts"][review.STATES[1]]=1
    elif kind=="withdrawn":
        p["native_withdrawals"]=1
    elif kind=="false_execution":
        p["native_accounts_and_database_exercised"]=False
    elif kind=="true_clinical":
        p["clinical_validation"]=True
    elif kind=="true_hospital":
        p["actual_hospital_it_acceptance"]=True
    elif kind=="true_http":
        p["native_router_mounted_and_http_tested"]=True
    elif kind=="true_patient":
        p["real_clinical_data_used"]=True
    elif kind=="truthy_authority":
        p["deployment_authorized"]=0
    elif kind=="extra_data":
        p["clinical_text"]="PRIVATE"
    else:
        p["checks"].reverse()
    forged=audit._seal(acceptance.SCHEMA,p)
    with pytest.raises(audit.AuditError):
        acceptance.validate_receipt(forged,forged["sha256"])


def test_wrong_receipt_digest_rejected(receipt):
    with pytest.raises(audit.AuditError):
        acceptance.validate_receipt(receipt,"0"*64)


def test_cli_runs_actual_acceptance_and_publishes_once(tmp_path):
    output=tmp_path/"acceptance.json"
    assert acceptance.main(["--preset","missing_and_revoked","--output",str(output)])==0
    result=io.read(output)
    assert acceptance.validate_receipt(result,result["sha256"])["all_checks_passed"]
    assert acceptance.main(["--preset","complete","--output",str(output)])==2
    assert io.read(output)==result


def test_invalid_preset_rejected_before_workspace_creation():
    with pytest.raises(audit.AuditError):
        acceptance.run("real_patients")
