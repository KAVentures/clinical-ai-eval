"""Per-environment descriptive comparison of retained pytest matrix observations."""
import copy
from pathlib import Path

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_ci_pytest_transition as transition
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_ci_pytest_matrix import fixture


def observation(args):
    value = tested.capture(*args, authorized=True)
    return value, value["sha256"], args


@pytest.fixture
def pair(prepared):
    old = fixture(prepared, versions=("3.9", "3.11"), supplied=("3.9",))
    new = fixture(prepared, failure="3.9")
    return (prepared[0], *observation(old), *observation(new))


def capture(args):
    return transition.capture(*args, authorized=True)


def by_version(rows):
    return {row["python_version"]: row for row in rows}


def test_complete_native_transition_preserves_exact_candidate_identity(pair):
    result = capture(pair)
    p = result["payload"]
    assert p["previous_observation_sha256"] == pair[2]
    assert p["current_observation_sha256"] == pair[5]
    assert p["previous_matrix_sha256"] == pair[3][1]
    assert p["current_matrix_sha256"] == pair[6][1]
    assert p["same_checkout_commit"] and p["same_checkout_tree"]
    assert p["same_workflow_attempt"]
    assert p["head_relation"] == p["base_relation"] == "same"
    assert p["same_checklist"] and p["same_requirement_mapping"] and p["same_capability_spec"]
    assert p["both_native_test_observations_replayed"]
    assert p["independent_review_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in transition.FLAGS)
    assert transition.verify(result, result["sha256"], *pair, authorized=True) == result


def test_environment_counts_do_not_treat_missing_receipt_as_zero(pair):
    p = capture(pair)["payload"]
    env = by_version(p["environment_changes"])
    a = env["3.9"]
    assert a["previous_receipt_state"] == a["current_receipt_state"] == "receipt_reconciled"
    assert a["previous_job_conclusion"] == "success"
    assert a["current_job_conclusion"] == "failure"
    assert a["observation_state"] == "changed_reported_counts"
    assert a["previous_counts"] == {"passed": 2, "failed": 0, "error": 0, "skipped": 1}
    assert a["current_counts"] == {"passed": 1, "failed": 1, "error": 0, "skipped": 1}
    assert a["reported_count_delta"] == {"passed": -1, "failed": 1, "error": 0, "skipped": 0}
    assert a["reported_case_count_delta"] == 0
    assert a["same_reported_denominator"]
    assert not a["paired_test_identity_established"]
    assert not a["previous_failure_resolved"]
    for version, state in (("3.11", "archive_not_supplied"), ("3.12", "not_observed")):
        row = env[version]
        assert row["previous_receipt_state"] == state
        assert row["current_receipt_state"] == "receipt_reconciled"
        assert row["observation_state"] == "newly_available"
        assert row["previous_counts"] is None
        assert row["previous_reported_case_count"] is None
        assert row["reported_count_delta"] is None
        assert row["same_reported_denominator"] is None
    assert p["previous_supplemental_observation_blockers"] == [
        "pytest_receipt_unavailable:3.11", "pytest_receipt_unavailable:3.12"]
    assert p["current_supplemental_observation_blockers"] == ["pytest_job_not_successful:3.9"]


def test_reverse_comparison_does_not_claim_failure_resolved(pair):
    reverse = (pair[0], *pair[4:], *pair[1:4])
    p = capture(reverse)["payload"]
    env = by_version(p["environment_changes"])
    assert env["3.9"]["reported_count_delta"]["failed"] == -1
    assert not env["3.9"]["previous_failure_resolved"]
    assert env["3.12"]["observation_state"] == "no_longer_available"
    assert env["3.12"]["reported_case_count_delta"] is None
    assert not p["previous_failure_resolved"]
    assert not p["chronology_authenticated"]


def test_selected_source_and_requirement_denominators_are_exact(pair):
    p = capture(pair)["payload"]
    old = pair[3][0]["payload"]
    new = pair[6][0]["payload"]
    paths = {row["path"]: row for row in p["selected_test_path_changes"]}
    expected = {row["path"] for value in (old, new) for row in value["selected_artifacts"] if row["kind"] == "test"}
    assert set(paths) == expected
    assert p["selected_test_path_count"] == len(paths)
    assert sum(p["selected_test_source_state_counts"].values()) == len(paths)
    assert all(sum(row["path_observation_state_counts"].values()) == len(paths)
               for row in p["selected_path_environment_state_counts"])
    assert p["requirement_count"] == old["requirement_count"] == new["requirement_count"]
    for row in p["requirement_changes"]:
        assert row["previous_requirement_observed"] and row["current_requirement_observed"]
        assert row["current_requirement_review_required"]
        assert not row["requirement_closed"]
        assert row["added_selected_test_paths"] == row["removed_selected_test_paths"] == []
        assert row["previous_selected_test_paths"] == row["current_selected_test_paths"]
        for env in row["environments"]:
            assert sum(env["common_selected_path_observation_state_counts"].values()) == len(
                row["common_selected_test_paths"])
            assert set(env["current_paths_without_observed_counts"]) <= set(row["current_selected_test_paths"])
    for row in paths.values():
        assert not row["historical_test_success_carried_forward"]
        assert row["source_state"] in ("same_selected_source", "unavailable_selected_source")


def count(passed=0, failed=0, error=0, skipped=0):
    return {"passed": passed, "failed": failed, "error": error, "skipped": skipped}


@pytest.mark.parametrize("old,new,state,delta", [
    (None, None, "neither_available", None),
    (None, count(), "newly_available", None),
    (count(), None, "no_longer_available", None),
    (count(), count(), "same_reported_counts", 0),
    (count(2), count(3), "changed_reported_counts", 1),
    (count(2, 1), count(3), "changed_reported_counts", 0),
])
def test_count_transition_semantics(old, new, state, delta):
    row = transition._count_change(old, new)
    assert row["observation_state"] == state
    assert row["reported_case_count_delta"] == delta
    assert row["same_reported_denominator"] == (None if delta is None else delta == 0)
    assert not row["paired_test_identity_established"]
    assert not row["previous_failure_resolved"]


def source(oid="a"*40, state="present", requirements=None):
    return {"candidate_state": state,
            "candidate_entry": {"mode": "100644", "type": "blob", "oid": oid} if state == "present" else None,
            "linked_master_requirement_ids": ["r001"] if requirements is None else requirements,
            "linked_capability_ids": ["example"]}


@pytest.mark.parametrize("a,b,state", [
    (None, source(), "added_selected_path"),
    (source(), None, "removed_selected_path"),
    (source(), source(), "same_selected_source"),
    (source(), source("b"*40), "changed_selected_source"),
    (source(), source(state="missing"), "unavailable_selected_source"),
    (source(state="wrong_type"), source(), "unavailable_selected_source"),
])
def test_source_transition_does_not_infer_semantic_equivalence(a, b, state):
    assert transition._source_state(a, b) == state


def test_path_transition_handles_mapping_additions_removals_and_changed_bytes():
    old_sources = {"tests_unit/test_a.py": source(), "tests_unit/test_b.py": source()}
    new_sources = {"tests_unit/test_a.py": source("b"*40), "tests_unit/test_c.py": source()}
    def rows(sources):
        return {path: {"environment_observations": [
            {"python_version": version, "reported_outcome_counts": count(1)}
            for version in tested.VERSIONS]} for path in sources}
    values = transition._path_changes(rows(old_sources), rows(new_sources), old_sources, new_sources)
    by_path = {row["path"]: row for row in values}
    assert by_path["tests_unit/test_a.py"]["source_state"] == "changed_selected_source"
    assert by_path["tests_unit/test_b.py"]["source_state"] == "removed_selected_path"
    assert by_path["tests_unit/test_c.py"]["source_state"] == "added_selected_path"
    for row in values:
        assert not row["historical_test_success_carried_forward"]
    assert all(row["observation_state"] == "same_reported_counts" for row in
               by_path["tests_unit/test_a.py"]["environment_changes"])
    assert all(row["reported_count_delta"] is None for path in ("tests_unit/test_b.py", "tests_unit/test_c.py")
               for row in by_path[path]["environment_changes"])


@pytest.mark.parametrize("mode", ["wrong_prior_pin", "wrong_current_pin", "same_receipt", "different_pr",
                                  "different_repo", "reversed_attempt", "changed_checkout",
                                  "wrong_matrix_pin", "wrong_root", "authority"])
def test_scope_preflight_refuses_invalid_comparisons(pair, monkeypatch, tmp_path, mode):
    args = list(pair)
    if mode == "wrong_prior_pin":
        args[2] = "f"*64
    elif mode == "wrong_current_pin":
        args[5] = "f"*64
    elif mode == "same_receipt":
        args[4:7] = args[1:4]
    elif mode in ("wrong_matrix_pin", "wrong_root"):
        inputs = list(args[6])
        if mode == "wrong_matrix_pin":
            inputs[1] = "f"*64
        else:
            native = list(inputs[2])
            native[0] = tmp_path
            inputs[2] = native
        args[6] = inputs
    else:
        def edit(p):
            if mode == "different_pr":
                p["identity"]["pr_number"] += 1
            elif mode == "different_repo":
                p["identity"]["repository"] = "another/repo"
            elif mode == "reversed_attempt":
                p["identity"]["run_attempt"] -= 1
            elif mode == "changed_checkout":
                p["identity"]["checkout_tree_sha"] = "f"*40
            else:
                p["test_execution_independently_reproduced"] = True
        bad = reseal(args[4], edit)
        args[4:6] = [bad, bad["sha256"]]
    monkeypatch.setattr(tested, "verify", lambda *a, **k: pytest.fail("invalid comparison replayed"))
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("mode", ["wrong_count", "bad_source_state", "wrong_case_count", "bad_environment",
                                  "missing_path", "bad_availability", "authority"])
def test_selected_test_path_denominators_checked(pair, mode):
    p = copy.deepcopy(pair[4]["payload"])
    sources = transition._sources(pair[6][0], pair[6][1])
    row = next(row for row in p["selected_test_paths"] if row["candidate_source_state"] == "present")
    env = row["environment_observations"][0]
    if mode == "wrong_count":
        p["selected_test_path_count"] += 1
    elif mode == "bad_source_state":
        row["candidate_source_state"] = "missing"
    elif mode == "wrong_case_count":
        env["reported_case_count"] += 1
    elif mode == "bad_environment":
        env["python_version"] = "3.10"
    elif mode == "missing_path":
        p["selected_test_paths"].pop()
        p["selected_test_path_count"] -= 1
    elif mode == "bad_availability":
        env["tracked_path_observed"] = False
    else:
        row["test_execution_verified"] = True
    with pytest.raises(ValueError):
        transition._paths(p, sources)


def test_native_verification_required_for_both_receipts(pair, monkeypatch):
    original = tested.verify
    calls = []

    def spy(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)
    monkeypatch.setattr(tested, "verify", spy)
    capture(pair)
    assert calls == [pair[2], pair[5]]


def test_resealed_but_well_formed_summary_does_not_replace_native_replay(pair):
    args = list(pair)
    changed = reseal(args[4], lambda p: p.update(supplemental_observation_blockers=[]))
    args[4:6] = [changed, changed["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_transition_cannot_be_resealed_to_claim_regression_causation(pair):
    result = capture(pair)
    changed = reseal(result, lambda p: p.update(regression_causation_established=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        transition.verify(changed, changed["sha256"], *pair, authorized=True)


def descriptor(directory, observation, inputs):
    directory.mkdir()
    value, pin, (root, package, mp, pp), archives = inputs
    obs = directory / "observation.json"
    matrix = directory / "matrix.json"
    pack = directory / "package.zip"
    archive_dir = directory / "archives"
    archive_dir.mkdir()
    gate.write_json(obs, observation)
    gate.write_json(matrix, value)
    pack.write_bytes(package)
    for version, raw in archives.items():
        (archive_dir / ("pytest-" + version + ".zip")).write_bytes(raw)
    return {"observation": str(obs.resolve()), "observation_sha256": observation["sha256"],
            "matrix": str(matrix.resolve()), "matrix_sha256": pin,
            "package": str(pack.resolve()), "manifest_sha256": mp, "package_sha256": pp,
            "archives": str(archive_dir.resolve())}


def test_cli_two_independent_descriptors_capture_verify_and_output_protection(pair, tmp_path, capsys):
    old = descriptor(tmp_path / "old", pair[1], pair[3])
    new = descriptor(tmp_path / "new", pair[4], pair[6])
    old_path, new_path = tmp_path / "old.json", tmp_path / "new.json"
    gate.write_json(old_path, old)
    gate.write_json(new_path, new)
    flags = ["--repository", str(pair[0]), "--previous-inputs", str(old_path),
             "--current-inputs", str(new_path), "--confirm-private-custody"]
    out = tmp_path / "transition.json"
    assert transition.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(pair)
    checked = tmp_path / "verified.json"
    assert transition.main(["verify", *flags, "--report", str(out), "--report-sha256",
                            result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, Path(old["archives"]) / "extra.json", Path(new["archives"]) / "extra.json"):
        assert transition.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(pair[0]) not in capsys.readouterr().out


def test_descriptor_refuses_relative_paths_and_extra_fields(pair, tmp_path):
    value = descriptor(tmp_path / "previous", pair[1], pair[3])
    assert transition._descriptor(value, pair[0])[0] == pair[1]
    with pytest.raises(ValueError, match="absolute private input"):
        transition._descriptor(dict(value, package="relative.zip"), pair[0])
    with pytest.raises(ValueError, match="unexpected document fields"):
        transition._descriptor(dict(value, secret="not allowed"), pair[0])
