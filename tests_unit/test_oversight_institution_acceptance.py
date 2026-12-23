"""Actual disposable native acceptance entrypoint, no external endpoints."""
from caeval import oversight_institution_acceptance as acceptance


def test_native_handoff_acceptance():
    result = acceptance.run()["payload"]
    assert result["all_checks_passed"]
    assert len(result["checks"]) == 16
    assert len({row["check_id"] for row in result["checks"]}) == 16
    assert result["native_accounts_and_database_exercised"]
    assert not result["native_router_mounted_and_http_tested"]
    assert not result["actual_institutional_security_acceptance"]
    assert not result["real_clinical_data_used"]
    assert not result["deployment_authorized"]
