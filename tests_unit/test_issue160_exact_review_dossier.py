"""Frozen native audit and unresolved source dossier regressions."""
import copy

import pytest

from tools import issue160_exact_review_dossier as dossier
from tools import issue160_historical_contract_rehearsal as historical
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_main_consolidation import prepared, ready, run


@pytest.fixture
def exact(prepared):
    root, scope, target, _, _ = prepared
    observed = run(prepared)["payload"]
    prior = scope["prior_candidate"]["target"]
    # The synthetic fixture has no original test file. The contract
    # declaration is only used for source-free navigation in this test;
    # the historical execution tool separately verifies original blobs.
    h = {
        "schema": historical.SPEC, "repository": scope["repository"], "issue": 160,
        "candidate": {**{k: prior[k] for k in
                          ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha")},
                      "checkout_complete_tree_sha256": gate._tree_digest(gate.Git(root).tree(prior["checkout_sha"]))},
        "cases": [{"dependency_pr": 182, "original_head": scope["observed_open_prs"][2]["head_commit"],
                   "selected_tests": [{"path": "tests_unit/test_original.py", "blob_oid": "a" * 40}]}],
    }
    spec = dossier.normalize({
        "schema": dossier.SPEC, "scope": scope, "target": target,
        "current_audit_sha256": observed["current_audit_sha256"],
        "unresolved_path_roster_sha256": observed["unresolved_path_roster_sha256"],
        "historical_spec": h,
    })
    plan = dossier.freeze(spec, gate.digest(spec), authorized=True)
    return root, spec, plan


def run_exact(exact):
    root, spec, plan = exact
    return dossier.capture(root, root, plan, plan["sha256"], authorized=True)


def test_native_exact_dossier(exact):
    result = run_exact(exact)
    p = result["payload"]
    assert p["unresolved_path_count"] == 1
    assert p["unresolved_reference_count"] == 1
    assert p["linked_contract_reference_counts"] == {"182": 1}
    assert p["unlinked_contract_reference_count"] == 0
    assert p["proposal_to_candidate_diff_state_counts"] == {"text_difference": 1}
    row = p["review_rows"][0]
    assert row["path"] == "docs/ISSUE160_FIRST.md"
    ref = row["references"][0]
    assert ref["comparisons"]["proposal_to_candidate"]["diff_sha256"]
    assert not ref["contract_case_link_is_coverage"]
    assert not ref["reference_review_completed"]
    assert not row["review_completed"]
    assert all(p[k] is False for k in dossier.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert p["candidate_historical_contract_spec"]["candidate"]["pr_number"] == 188
    assert p["candidate_historical_contract_spec"]["cases"] == exact[1]["historical_spec"]["cases"]
    assert gate.digest(p["review_rows"]) == p["review_rows_sha256"]


@pytest.mark.parametrize("key", ["current_audit_sha256", "unresolved_path_roster_sha256"])
def test_independent_source_commitments_required(exact, key):
    root, spec, _ = exact
    spec = dict(spec, **{key: "f" * 64})
    plan = dossier.freeze(spec, gate.digest(spec), authorized=True)
    with pytest.raises(ValueError, match="retained"):
        dossier.capture(root, root, plan, plan["sha256"], authorized=True)


def test_unlinked_reference_not_dropped(exact):
    root, spec, _ = exact
    spec = copy.deepcopy(spec)
    case = spec["historical_spec"]["cases"][0]
    case["dependency_pr"] = 162
    case["original_head"] = spec["scope"]["observed_open_prs"][0]["head_commit"]
    plan = dossier.freeze(spec, gate.digest(dossier.normalize(spec)), authorized=True)
    p = dossier.capture(root, root, plan, plan["sha256"], authorized=True)["payload"]
    assert p["unlinked_contract_reference_count"] == 1
    assert p["unresolved_reference_count"] == 1
    assert p["review_rows"][0]["references"][0]["linked_original_contract_case"] is None


def test_wrong_historical_proposal_refused(exact):
    _, spec, _ = exact
    spec = copy.deepcopy(spec)
    spec["historical_spec"]["cases"][0]["original_head"] = "f" * 40
    with pytest.raises(ValueError, match="proposal head"):
        dossier.normalize(spec)


def test_wrong_historical_candidate_refused(exact):
    _, spec, _ = exact
    spec = copy.deepcopy(spec)
    spec["historical_spec"]["candidate"]["pr_number"] = 123
    with pytest.raises(ValueError, match="rehearsal identity"):
        dossier.normalize(spec)


@pytest.mark.parametrize("key,value", [
    ("merge_authorized", True), ("unresolved_reference_count", 0),
    ("review_rows", []), ("closed_dependency_count", 1),
    ("historical_contract_results_transferred", True),
])
def test_resealed_report_refused(exact, key, value):
    root, _, plan = exact
    report = run_exact(exact)
    forged = gate.seal(dossier.REPORT, dict(report["payload"], **{key: value}))
    with pytest.raises(ValueError, match="does not reproduce"):
        dossier.verify(forged, forged["sha256"], root, root, plan, plan["sha256"], authorized=True)


def test_exact_reproduction_and_authorization(exact):
    root, spec, plan = exact
    with pytest.raises(ValueError, match="explicit private"):
        dossier.freeze(spec, gate.digest(spec))
    with pytest.raises(ValueError, match="explicit private"):
        dossier.capture(root, root, plan, plan["sha256"])
    result = run_exact(exact)
    assert dossier.verify(result, result["sha256"], root, root, plan, plan["sha256"], authorized=True) == result
