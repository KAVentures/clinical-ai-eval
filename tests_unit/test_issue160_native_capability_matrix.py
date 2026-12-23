"""Native capability matrix integration tests with exact synthetic Git objects."""
import copy

import pytest

from tools import issue160_capability_gate as cap
from tools import issue160_citation_traceability as source
from tools import issue160_integration_gate as gate
from tools import issue160_master_traceability as trace
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_combined_candidate_evidence import prepare, prepared, observe, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_private_combined_replay import members


def inputs(prepared, *, prior=True):
    data, pins = members(prepared, prior=prior)
    manifest, raw = bundle.build(data, pins, authorized=True)
    return prepared[0], raw, manifest["sha256"], bundle._sha(raw)


@pytest.fixture
def ready(prepared):
    return inputs(prepared)


def capture(args):
    return matrix.capture(*args, authorized=True)


def by_id(rows):
    return {row["id"]: row for row in rows}


def by_path(rows):
    return {row["path"]: row for row in rows}


def test_complete_matrix_reproduces_native_commitments(prepared, ready):
    result = capture(ready)
    p = result["payload"]
    observed = observe(prepared)
    c = observed["payload"]
    assert p["combined_observation_sha256"] == observed["sha256"]
    assert p["combined_plan_sha256"] == prepared[2]
    assert p["source_report_sha256"] == c["source"]["report_sha256"]
    assert p["master_traceability_sha256"] == c["source"]["master_traceability_sha256"]
    assert p["dependency_report_sha256"] == c["source"]["dependency_report_sha256"]
    assert p["identity"] == c["identity"]
    assert p["checkout_binding"] == c["checkout_binding"]
    assert p["candidate_complete_tree_sha256"] == c["checkout_binding"]["checkout_complete_tree_sha256"]
    assert p["reviewed_main_commit"] == c["identity"]["base_sha"]
    assert p["global_ci_observation"] == c["ci"]
    assert p["global_release_payload_observation"] == c["release_payload"]
    assert p["global_reported_observation_complete"]
    assert p["global_integration_blockers"] == []
    assert p["native_combined_observation_reproduced"]
    assert p["all_frozen_requirements_represented"]
    assert p["private_custody_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in matrix.FLAGS)
    assert matrix.verify(result, result["sha256"], *ready, authorized=True) == result
    assert git(prepared[0], "status", "--porcelain") == ""


def test_all_master_requirements_and_capabilities_retained(prepared, ready):
    p = capture(ready)["payload"]
    baseline = prepared[9]
    extension = prepared[5]["payload"]
    expected = by_id(baseline[0]["requirements"])
    actual = by_id(p["requirements"])
    assert sorted(actual) == sorted(expected)
    assert p["requirement_count"] == len(expected)
    assert sorted(by_id(p["capabilities"])) == sorted(by_id(extension["capability_spec"]["requirements"]))
    assert p["capability_count"] == extension["extended_capability_count"]
    mapped = by_id(extension["requirement_map"]["rows"])
    for ident, row in actual.items():
        assert row["text"] == expected[ident]["text"]
        assert row["section"] == expected[ident]["section"]
        assert row["mapping_kind"] == mapped[ident]["kind"]
        assert row["linked_capability_ids"] == mapped[ident]["capabilities"]
        assert row["prerequisites"] == mapped[ident]["prerequisites"]
        assert row["owner_role_proposed"] == mapped[ident]["owner_role_proposed"]
        assert row["workflow_proposed"] == mapped[ident]["workflow"]
        assert row["remaining_gap"] == mapped[ident]["remaining_gap"]
        assert row["requirement_closed"] is False
        assert row["individual_test_execution"] == "not_established_by_combined_ci"
        assert row["software_maturity"] == "not_established_by_source_traceability"
        assert row["scientific_maturity"] == "not_established_by_source_traceability"


def test_matrix_summaries_and_review_waves_have_exact_denominators(ready):
    p = capture(ready)["payload"]
    actual = by_id(p["requirements"])
    for group_field in ("requirements_by_mapping_kind", "requirements_by_section",
                        "requirements_by_proposed_owner", "review_waves"):
        groups = p[group_field]
        assert sum(g["requirement_count"] for g in groups) == p["requirement_count"]
        assert sum(g["selected_path_reference_count"] for g in groups) == p["master_artifact_reference_count"]
        assert sorted(ident for g in groups for ident in g["requirement_ids"]) == sorted(actual)
        assert all(g["closed_requirement_count"] == 0 for g in groups)
        assert all(sum(g["source_state_counts"].values()) == g["requirement_count"] for g in groups)
    for row in actual.values():
        assert all(actual[ident]["review_wave"] < row["review_wave"] for ident in row["prerequisites"])
    assert sum(p["requirement_source_state_counts"].values()) == p["requirement_count"]
    assert sum(p["capability_source_state_counts"].values()) == p["capability_count"]
    assert sum(p["unique_selected_artifact_dispositions"].values()) == p["unique_selected_artifact_count"]


def test_unique_path_and_reference_denominators_are_distinct(ready):
    p = capture(ready)["payload"]
    paths = by_path(p["selected_artifacts"])
    req = by_id(p["requirements"])
    caps = by_id(p["capabilities"])
    assert len(paths) == p["unique_selected_artifact_count"]
    assert p["capability_artifact_reference_count"] == sum(len(row["selected_paths"]) for row in caps.values())
    assert p["master_artifact_reference_count"] == sum(len(row["selected_paths"]) for row in req.values())
    for path, row in paths.items():
        assert row["linked_capability_ids"] == sorted(key for key, value in caps.items() if path in value["selected_paths"])
        assert row["linked_master_requirement_ids"] == sorted(key for key, value in req.items() if path in value["selected_paths"])
        assert row["disposition"] in matrix.PATH_DISPOSITIONS
        if row["candidate_state"] == "present":
            assert row["candidate_entry"] is not None
        else:
            assert row["disposition"] == "unavailable_on_candidate"
    for row in [*req.values(), *caps.values()]:
        count = row["selected_path_count"]
        assert count == len(row["selected_paths"])
        for field in ("kind_counts", "base_state_counts", "candidate_state_counts", "disposition_counts"):
            assert sum(row[field].values()) == count
        assert all(paths[path]["kind"] == "test" and paths[path]["candidate_state"] == "present"
                   for path in row["present_test_anchors"])


def test_dependency_proposal_association_is_exact_path_only(ready):
    p = capture(ready)["payload"]
    paths = by_path(p["selected_artifacts"])
    branches = {row["dependency_pr"]: row for row in p["dependency_proposals"]}
    assert sorted(branches) == [1, 2]
    for number, branch in branches.items():
        assert branch["exact_selected_path_count"] + branch["other_proposed_path_count"] == branch["changed_path_count"]
        assert branch["semantic_review_still_required"]
        actual = sorted(path for path, row in paths.items()
                        if any(ref["dependency_pr"] == number for ref in row["exact_dependency_proposals"]))
        assert actual == branch["exact_selected_paths"]
        for path in actual:
            for ref in paths[path]["exact_dependency_proposals"]:
                if ref["dependency_pr"] == number:
                    assert ref["head_commit"] == branch["head_commit"]
                    assert ref["fork_commit"] == branch["fork_commit"]
    for row in [*p["requirements"], *p["capabilities"]]:
        assert row["exact_path_dependency_prs"] == sorted({
            ref["dependency_pr"] for path in row["selected_paths"] for ref in paths[path]["exact_dependency_proposals"]
        })


def test_green_checkout_does_not_close_unanchored_or_mapped_requirements(ready):
    p = capture(ready)["payload"]
    assert p["global_reported_observation_complete"]
    assert p["unanchored_requirement_ids"]
    assert p["missing_source_requirement_ids"] == []
    for ident in p["unanchored_requirement_ids"]:
        row = by_id(p["requirements"])[ident]
        assert row["source_state"] == "no_selected_source_anchors"
        assert row["selected_paths"] == []
        assert row["independent_review_required"]
        assert not row["requirement_closed"]
    for row in p["capabilities"]:
        assert row["runtime_acceptance"] == "not_established_per_capability"
        assert row["independent_review_required"]
        assert all(not gate_row["qualification_established"] and gate_row["independent_review_required"]
                   for gate_row in row["gate_obligations"])
    assert p["closed_requirement_count"] == 0


def test_missing_archives_stay_global_blockers(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    p = capture(inputs(changed))["payload"]
    assert not p["global_reported_observation_complete"]
    assert p["global_integration_blockers"]
    assert p["global_ci_observation"]["original_installed_archive_supplied"] is False
    assert p["global_ci_observation"]["citation_installed_archive_supplied"] is False
    assert p["closed_requirement_count"] == 0
    assert all(row["individual_test_execution"] == "not_established_by_combined_ci" for row in p["requirements"])


@pytest.fixture
def changed_source(graph):
    root, _, _, _ = graph
    write(root, "caeval/old.py", "not executed\n")
    (root / "caeval/citation_fixture.py").unlink()
    commit(root, "synthetic missing anchor and reverted source")
    return prepare(graph)


def test_missing_source_and_reverted_proposal_are_preserved(changed_source):
    p = capture(inputs(changed_source))["payload"]
    assert not p["global_reported_observation_complete"]
    assert "r001" in p["missing_source_requirement_ids"]
    row = by_id(p["requirements"])["r001"]
    assert row["source_state"] == "selected_anchors_unavailable"
    assert "caeval/citation_fixture.py" in row["unavailable_anchors"]
    paths = by_path(p["selected_artifacts"])
    missing = paths["caeval/citation_fixture.py"]
    assert missing["candidate_state"] == "missing"
    assert missing["candidate_entry"] is None
    assert missing["disposition"] == "unavailable_on_candidate"
    assert any(ref["dependency_pr"] == 2 and ref["candidate_state"] == "matches_fork_base"
               for ref in missing["exact_dependency_proposals"])
    assert "source_anchor_unavailable:r001" in p["global_integration_blockers"]
    assert any(label.startswith("source_dependency_review_required:") for label in p["global_integration_blockers"])


@pytest.mark.parametrize("base,candidate,expected", [
    ("present", "missing", "unavailable_on_candidate"),
    ("missing", "missing", "unavailable_on_candidate"),
    ("wrong_type", "present", "present_only_on_candidate"),
    ("present", "wrong_type", "unavailable_on_candidate"),
    ("missing", "present", "present_only_on_candidate"),
])
def test_path_disposition_never_promotes_missing_or_wrong_type(base, candidate, expected):
    row = {"base_state": base, "candidate_state": candidate, "base_entry": None, "candidate_entry": None}
    assert matrix._disposition(row) == expected


def test_present_entries_compare_exactly():
    row = {"base_state": "present", "candidate_state": "present",
           "base_entry": {"mode": "100644", "type": "blob", "oid": "a"*40},
           "candidate_entry": {"mode": "100644", "type": "blob", "oid": "a"*40}}
    assert matrix._disposition(row) == "present_identical_to_reviewed_main"
    row["candidate_entry"]["mode"] = "100755"
    assert matrix._disposition(row) == "present_changed_from_reviewed_main"


@pytest.mark.parametrize("position", [2, 3])
def test_bad_independent_package_pin_before_native_replay(ready, monkeypatch, position):
    args = list(ready)
    args[position] = "f"*64
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("untrusted package replayed"))
    with pytest.raises(ValueError):
        capture(args)


def test_requires_retained_native_report_before_replay(prepared, monkeypatch):
    args = inputs(prepared, prior=False)
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("unretained candidate replayed"))
    with pytest.raises(ValueError, match="requires retained"):
        capture(args)


def test_authorization_required_before_package_open(ready, monkeypatch):
    monkeypatch.setattr(bundle, "open_package", lambda *a, **k: pytest.fail("unapproved access"))
    with pytest.raises(ValueError, match="authorization"):
        matrix.capture(*ready)


def test_derived_source_report_must_match_native_commitment(ready, monkeypatch):
    replay = bundle.replay
    original = source.capture

    def replay_then_tamper(*args, **kwargs):
        result = replay(*args, **kwargs)
        monkeypatch.setattr(source, "capture",
                            lambda *a: reseal(original(*a), lambda p: p.update(closed_requirement_count=99)))
        return result

    monkeypatch.setattr(bundle, "replay", replay_then_tamper)
    with pytest.raises(ValueError, match="digest differs"):
        capture(ready)


def test_derived_capability_snapshot_must_match_master_commitment(ready, monkeypatch):
    original = matrix._source_reports
    # The canonical source capture already uses cap.capture. Alter only
    # the final separately derived inventory after that replay.
    def changed(*args):
        result = original(*args)
        edited = reseal(result[-1], lambda p: p["requirements"][0].update(stage="Z"))
        return (*result[:-1], edited)

    monkeypatch.setattr(matrix, "_source_reports", changed)
    with pytest.raises(ValueError, match="capability metadata differs"):
        capture(ready)


def test_resealed_matrix_cannot_claim_individual_test_success(ready):
    value = capture(ready)
    bad = reseal(value, lambda p: p.update(individual_test_execution_verified=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        matrix.verify(bad, bad["sha256"], *ready, authorized=True)


def test_resealed_matrix_cannot_hide_requirement_gap(ready):
    value = capture(ready)
    bad = reseal(value, lambda p: p.update(unanchored_requirement_ids=[]))
    with pytest.raises(ValueError, match="does not reproduce"):
        matrix.verify(bad, bad["sha256"], *ready, authorized=True)


def test_cli_matrix_capture_verify_output_protection(ready, tmp_path, capsys):
    root, raw, mp, pp = ready
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", mp, "--package-sha256", pp, "--confirm-private-custody"]
    out = tmp_path / "matrix.json"
    assert matrix.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(ready)
    checked = tmp_path / "verified.json"
    assert matrix.main(["verify", *flags, "--report", str(out), "--report-sha256",
                        result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, root / "forbidden.json"):
        assert matrix.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(root) not in capsys.readouterr().out


def test_cli_incomplete_native_matrix_returns_three(prepared, tmp_path):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    root, raw, mp, pp = inputs(changed)
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    out = tmp_path / "incomplete.json"
    flags = ["--repository", str(root), "--package", str(package), "--manifest-sha256", mp,
             "--package-sha256", pp, "--confirm-private-custody", "--output", str(out)]
    assert matrix.main(["capture", *flags]) == 3
    assert gate.read_json(out)["payload"]["global_integration_blockers"]
