"""Minimized CI test receipt custody and exact multi-environment replay tests."""
import copy
import hashlib
import io
import sys
import zipfile

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_capability_matrix import inputs
from tests_unit.test_issue160_retained_pytest_report import case, xml


def archive(value, *, member=tested.MEMBER):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(member, gate.canonical(value) + b"\n")
    return buffer.getvalue()


def identity(prepared):
    return prepared[1]["payload"]["identity"]


def selected_test(prepared):
    root, *_ = prepared
    _, paths = tested._checkout(root, identity(prepared))
    return next(path for path, state in paths.items() if state == "present")


def runner_report(prepared, *, status="passed", version="3.12"):
    path = selected_test(prepared)
    raw = xml([
        case("private-test-name", file=path, status=status),
        case("private-skipped-name", file=path, status="skipped"),
        case("private-unknown-name", classname="tests_unit.inferred", status="passed"),
    ])
    return tested.make_receipt(prepared[0], identity(prepared), version, raw), raw


def append_steps(job):
    start = max(row["number"] for row in job["steps"]) + 1
    job["steps"].extend({"name": title, "number": start + i,
                         "status": "completed", "conclusion": "success"}
                        for i, title in enumerate(tested.STEPS[1:]))


def append_artifact(artifacts, identity, version, raw):
    ident = max(row["id"] for row in artifacts["artifacts"]) + 1
    artifacts["artifacts"].append({
        "id": ident,
        "name": tested.artifact_name(identity, version),
        "expired": False,
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "workflow_run": {"id": identity["run_id"], "repository_id": identity["repository_id"],
                         "head_sha": identity["head_sha"]},
    })
    artifacts["total_count"] += 1


def fixture(prepared, versions=tested.VERSIONS, failure=None, supplied=None):
    rows = list(prepared)
    jobs = rows[11] = copy.deepcopy(rows[11])
    artifacts = rows[12] = copy.deepcopy(rows[12])
    archives = {}
    ident = identity(rows)
    for version in versions:
        job = next(row for row in jobs["jobs"] if row["name"] == tested.job_name(version))
        append_steps(job)
        if failure == version:
            job["conclusion"] = "failure"
            next(row for row in job["steps"] if row["name"] == tested.STEPS[0])["conclusion"] = "failure"
        receipt, raw = runner_report(rows, status="failed" if failure == version else "passed", version=version)
        z = archive(receipt)
        append_artifact(artifacts, ident, version, z)
        if supplied is None or version in supplied:
            archives[version] = z
    native = inputs(rows)
    value = matrix.capture(*native, authorized=True)
    return value, value["sha256"], native, archives


@pytest.fixture
def ready(prepared):
    return fixture(prepared)


def capture(args):
    return tested.capture(*args, authorized=True)


def test_runner_receipt_contains_only_counts_and_pinned_tree(prepared):
    value, raw = runner_report(prepared)
    p = value["payload"]
    assert p["identity"] == identity(prepared)
    assert p["python_version"] == "3.12"
    assert p["job_name"] == "test (3.12)"
    assert p["artifact_name"] == tested.artifact_name(identity(prepared), "3.12")
    tree, paths = tested._checkout(prepared[0], identity(prepared))
    assert p["checkout_complete_tree_sha256"] == tree
    assert p["tracked_test_path_roster_sha256"] == gate.digest(paths)
    assert p["raw_junit_sha256"] == hashlib.sha256(raw).hexdigest()
    assert p["raw_junit_size_bytes"] == len(raw)
    assert p["raw_junit_included"] is False
    assert not p["runner_identity_independently_attested"]
    assert not p["clinical_validation"]
    summary = p["summary"]
    assert summary["reported_case_count"] == 3
    assert summary["reported_outcome_counts"] == {"passed": 2, "failed": 0, "error": 0, "skipped": 1}
    assert summary["association_outcome_counts"]["selected_test_path"]["passed"] == 1
    assert summary["association_outcome_counts"]["missing_file_attribute"]["passed"] == 1
    assert summary["selected_test_path_count"] == len(paths)
    assert summary["selected_test_paths_with_reported_cases"] == 1
    for private in ("private-test-name", "private-skipped-name", "private-unknown-name",
                    "private captured output", "private synthetic traceback", "tests_unit.inferred"):
        assert private not in str(value)


def test_reconcile_all_python_environments_without_aggregating_across_versions(ready):
    value, pin, _, _ = ready
    result = capture(ready)
    p = result["payload"]
    assert p["matrix_sha256"] == pin
    assert p["identity"] == value["payload"]["identity"]
    assert p["combined_observation_sha256"] == value["payload"]["combined_observation_sha256"]
    assert p["environment_count"] == 3
    assert p["environment_state_counts"] == {"not_observed": 0, "archive_not_supplied": 0,
                                             "receipt_reconciled": 3}
    assert p["all_declared_environment_receipts_reconciled"]
    assert p["all_declared_environment_jobs_report_success"]
    assert p["supplemental_observation_blockers"] == []
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in tested.FLAGS)
    for env, version in zip(p["environments"], tested.VERSIONS):
        assert env["python_version"] == version
        assert env["state"] == "receipt_reconciled"
        assert env["receipt"]["summary"]["reported_case_count"] == 3
        assert env["job"]["required_success_observed"]
        assert [row["name"] for row in env["steps"]] == list(tested.STEPS)
        assert not env["raw_junit_independently_replayed"]
        assert not env["test_execution_independently_reproduced"]
    assert all([x["python_version"] for x in row["environment_observations"]] == list(tested.VERSIONS)
               for row in p["selected_test_paths"])
    assert all(not row["individual_requirement_test_execution_verified"] and not row["requirement_closed"]
               for row in p["requirements"])
    assert tested.verify(result, result["sha256"], *ready, authorized=True) == result


def test_failed_environment_remains_visible_without_overwriting_other_environments(prepared):
    args = fixture(prepared, failure="3.9")
    p = capture(args)["payload"]
    assert p["all_declared_environment_receipts_reconciled"]
    assert not p["all_declared_environment_jobs_report_success"]
    assert p["supplemental_observation_blockers"] == ["pytest_job_not_successful:3.9"]
    rows = {row["python_version"]: row for row in p["environments"]}
    assert rows["3.9"]["receipt"]["summary"]["reported_outcome_counts"]["failed"] == 1
    assert rows["3.11"]["receipt"]["summary"]["reported_outcome_counts"]["failed"] == 0
    assert rows["3.12"]["receipt"]["summary"]["reported_outcome_counts"]["failed"] == 0


def test_missing_metadata_and_missing_bytes_remain_distinct(prepared):
    args = fixture(prepared, versions=("3.9", "3.11"), supplied=("3.9",))
    p = capture(args)["payload"]
    assert p["environment_state_counts"] == {"not_observed": 1, "archive_not_supplied": 1,
                                             "receipt_reconciled": 1}
    assert p["supplemental_observation_blockers"] == [
        "pytest_receipt_unavailable:3.11", "pytest_receipt_unavailable:3.12"]
    assert p["all_declared_environment_jobs_report_success"]
    assert not p["all_declared_environment_receipts_reconciled"]
    for row in p["selected_test_paths"]:
        a, b, c = row["environment_observations"]
        assert b["reported_case_count"] is None and c["reported_case_count"] is None
        if row["candidate_source_state"] == "present":
            assert a["reported_case_count"] is not None


def test_old_attempt_stays_incomplete_for_supplemental_evidence(prepared):
    p = capture(fixture(prepared, versions=()))["payload"]
    assert p["environment_state_counts"]["not_observed"] == 3
    assert p["all_declared_environment_jobs_report_success"]
    assert not p["all_declared_environment_receipts_reconciled"]
    assert len(p["supplemental_observation_blockers"]) == 3


def test_historical_checkout_replay_does_not_require_current_worktree_head(prepared):
    args = fixture(prepared)
    original = git(prepared[0], "rev-parse", "HEAD")
    git(prepared[0], "checkout", "--detach", identity(prepared)["head_sha"])
    try:
        assert capture(args)["payload"]["all_declared_environment_receipts_reconciled"]
        assert git(prepared[0], "rev-parse", "HEAD") == identity(prepared)["head_sha"]
    finally:
        git(prepared[0], "checkout", "--detach", original)


@pytest.mark.parametrize("field", ["head_sha", "base_sha", "checkout_tree_sha"])
def test_wrong_git_binding_refused(prepared, field):
    changed = dict(identity(prepared), **{field: "f"*40})
    with pytest.raises(ValueError):
        tested.make_receipt(prepared[0], changed, "3.12", xml([case("one")]))


@pytest.mark.parametrize("version", ["3.10", "3.13", "", None])
def test_unrecognized_environment_refused(prepared, version):
    with pytest.raises(ValueError):
        tested.make_receipt(prepared[0], identity(prepared), version, xml([case("one")]))


def test_successful_job_cannot_claim_failed_cases(prepared):
    i = identity(prepared)
    value, _ = runner_report(prepared, status="failed", version="3.12")
    raw = archive(value)
    jobs, artifacts = copy.deepcopy(prepared[11]), copy.deepcopy(prepared[12])
    job = next(row for row in jobs["jobs"] if row["name"] == "test (3.12)")
    append_steps(job)
    append_artifact(artifacts, i, "3.12", raw)
    tree, paths = tested._checkout(prepared[0], i)
    with pytest.raises(ValueError, match="contradicts reported outcomes"):
        tested._environment(jobs, artifacts, i, "3.12", raw, tree, paths)


@pytest.mark.parametrize("mode", ["no_metadata", "expired", "wrong_run", "wrong_head", "duplicate",
                                  "wrong_digest", "unretained", "unuploaded", "reverse_steps"])
def test_archive_requires_exact_metadata_and_completed_ordered_steps(prepared, mode):
    i = identity(prepared)
    value, _ = runner_report(prepared, version="3.12")
    raw = archive(value)
    jobs, artifacts = copy.deepcopy(prepared[11]), copy.deepcopy(prepared[12])
    job = next(row for row in jobs["jobs"] if row["name"] == "test (3.12)")
    append_steps(job)
    append_artifact(artifacts, i, "3.12", raw)
    item = artifacts["artifacts"][-1]
    if mode == "no_metadata":
        artifacts["artifacts"].pop()
        artifacts["total_count"] -= 1
    elif mode == "expired":
        item["expired"] = True
    elif mode == "wrong_run":
        item["workflow_run"]["id"] += 1
    elif mode == "wrong_head":
        item["workflow_run"]["head_sha"] = "f"*40
    elif mode == "duplicate":
        artifacts["artifacts"].append(dict(item, id=item["id"] + 1))
        artifacts["total_count"] += 1
    elif mode == "wrong_digest":
        item["digest"] = "sha256:" + "f"*64
    elif mode in ("unretained", "unuploaded"):
        name = tested.STEPS[1 if mode == "unretained" else 2]
        next(row for row in job["steps"] if row["name"] == name)["conclusion"] = "skipped"
    else:
        a, b = [next(row for row in job["steps"] if row["name"] == name) for name in tested.STEPS[1:]]
        a["number"], b["number"] = b["number"], a["number"]
    tree, paths = tested._checkout(prepared[0], i)
    with pytest.raises(ValueError):
        tested._environment(jobs, artifacts, i, "3.12", raw, tree, paths)


@pytest.mark.parametrize("mode", ["extra_field", "wrong_env", "wrong_tree", "wrong_roster", "invalid_raw_digest",
                                  "wrong_case_count", "bad_suite_total", "bad_association", "missing_path",
                                  "wrong_path_state", "wrong_path_count", "wrong_path_authority", "raw_included"])
def test_resealed_summary_shape_and_denominators_are_checked(prepared, mode):
    i = identity(prepared)
    value, _ = runner_report(prepared)
    tree, paths = tested._checkout(prepared[0], i)

    def edit(p):
        s = p["summary"]
        row = s["selected_test_paths"][0]
        if mode == "extra_field":
            p["raw_junit"] = "private content"
        elif mode == "wrong_env":
            p["python_version"] = "3.9"
        elif mode == "wrong_tree":
            p["checkout_complete_tree_sha256"] = "f"*64
        elif mode == "wrong_roster":
            p["tracked_test_path_roster_sha256"] = "f"*64
        elif mode == "invalid_raw_digest":
            p["raw_junit_sha256"] = "not-a-digest"
        elif mode == "wrong_case_count":
            s["reported_case_count"] += 1
        elif mode == "bad_suite_total":
            s["reported_suite_summaries"][0]["case_count"] += 1
        elif mode == "bad_association":
            s["association_outcome_counts"]["selected_test_path"]["passed"] += 1
        elif mode == "missing_path":
            s["selected_test_paths"].pop()
        elif mode == "wrong_path_state":
            row["candidate_source_state"] = "missing"
        elif mode == "wrong_path_count":
            row["reported_case_count"] += 1
        elif mode == "wrong_path_authority":
            row["test_execution_verified"] = True
        else:
            p["raw_junit_included"] = True

    forged = reseal(value, edit)
    with pytest.raises(ValueError):
        tested._receipt(forged, i, "3.12", tree, paths)


@pytest.mark.parametrize("member", ["../pytest-summary.json", "sub/pytest-summary.json", "raw.xml", "pytest-summary.json/"])
def test_archive_never_extracts_or_accepts_unexpected_members(prepared, member):
    value, _ = runner_report(prepared)
    raw = archive(value, member=member)
    with pytest.raises(ValueError):
        tested._archive(raw, hashlib.sha256(raw).hexdigest())


def test_archive_rejects_extra_member(prepared):
    value, _ = runner_report(prepared)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(tested.MEMBER, gate.canonical(value))
        z.writestr("raw.xml", "<private/>")
    raw = buffer.getvalue()
    with pytest.raises(ValueError):
        tested._archive(raw, hashlib.sha256(raw).hexdigest())


def test_archive_refuses_altered_bytes_before_parsing(prepared):
    value, _ = runner_report(prepared)
    raw = archive(value)
    with pytest.raises(ValueError, match="archive digest differs"):
        tested._archive(raw + b"tamper", hashlib.sha256(raw).hexdigest())


def test_private_authorization_before_package_open(ready, monkeypatch):
    from tools import issue160_private_combined_replay as bundle
    monkeypatch.setattr(bundle, "open_package", lambda *a, **k: pytest.fail("unapproved access"))
    with pytest.raises(ValueError, match="authorization"):
        tested.capture(*ready)


def test_corrupt_archive_refused_before_native_matrix_replay(ready, monkeypatch):
    args = list(ready)
    args[3] = dict(args[3], **{"3.12": args[3]["3.12"] + b"alteration"})
    monkeypatch.setattr(matrix, "verify", lambda *a, **k: pytest.fail("bad archive replayed"))
    with pytest.raises(ValueError, match="archive digest differs"):
        capture(args)


def test_matrix_must_reproduce_not_merely_match_checkout(ready):
    args = list(ready)
    changed = reseal(args[0], lambda p: p.update(mapping_scope_note="altered"))
    args[:2] = [changed, changed["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_resealed_report_cannot_claim_independent_execution(ready):
    result = capture(ready)
    bad = reseal(result, lambda p: p.update(test_execution_independently_reproduced=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        tested.verify(bad, bad["sha256"], *ready, authorized=True)


def test_cli_assess_verify_and_private_output_paths(ready, tmp_path, capsys):
    value, pin, (root, package, mp, pp), archives = ready
    package_path = tmp_path / "package.zip"
    package_path.write_bytes(package)
    matrix_path = tmp_path / "matrix.json"
    gate.write_json(matrix_path, value)
    directory = tmp_path / "archives"
    directory.mkdir()
    for version, raw in archives.items():
        (directory / ("pytest-" + version + ".zip")).write_bytes(raw)
    flags = ["--repository", str(root), "--package", str(package_path), "--manifest-sha256", mp,
             "--package-sha256", pp, "--matrix", str(matrix_path), "--matrix-sha256", pin,
             "--archives", str(directory), "--confirm-private-custody"]
    out = tmp_path / "observation.json"
    assert tested.main(["assess", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(ready)
    checked = tmp_path / "verified.json"
    assert tested.main(["verify", *flags, "--report", str(out), "--report-sha256", result["sha256"],
                        "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, root / "forbidden.json", directory / "forbidden.json"):
        assert tested.main(["assess", *flags, "--output", str(target)]) == 2
    assert "private-test-name" not in capsys.readouterr().out


def test_cli_capture_runner_identity_and_version(prepared, tmp_path, monkeypatch):
    i = identity(prepared)
    env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_JOB": "test",
           "GITHUB_RUN_ID": str(i["run_id"]), "GITHUB_RUN_ATTEMPT": str(i["run_attempt"]),
           "GITHUB_REPOSITORY_ID": str(i["repository_id"]), "GITHUB_REPOSITORY": i["repository"],
           "GITHUB_SHA": i["checkout_sha"]}
    event = {"number": i["pr_number"], "repository": {"id": i["repository_id"], "full_name": i["repository"]},
             "pull_request": {"number": i["pr_number"], "head": {"sha": i["head_sha"]},
                              "base": {"sha": i["base_sha"], "ref": "main", "repo": {"id": i["repository_id"]}}}}
    event_path = tmp_path / "event.json"
    gate.write_json(event_path, event)
    env["GITHUB_EVENT_PATH"] = str(event_path)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    version = "%d.%d" % sys.version_info[:2]
    if version not in tested.VERSIONS:
        pytest.skip("CLI runner fixture uses a declared Python matrix environment")
    raw_path = tmp_path / "raw.xml"
    raw_path.write_bytes(xml([case("synthetic", file=selected_test(prepared))]))
    out = tmp_path / tested.MEMBER
    args = ["capture-runner", "--repository", str(prepared[0]), "--python-version", version,
            "--raw-report", str(raw_path), "--output", str(out)]
    assert tested.main(args) == 0
    assert gate.read_json(out) == tested.make_receipt(prepared[0], i, version, raw_path.read_bytes())
    # Wheel capture's original default still refuses the test job.
    with pytest.raises(ValueError, match="wheel runner"):
        ci.capture_identity(prepared[0], env, event)
    assert ci.capture_identity(prepared[0], env, event, runner_job="test") == i
    monkeypatch.setenv("GITHUB_JOB", "wheel")
    assert tested.main([*args[:-1], str(tmp_path / "refused.json")]) == 2


@pytest.mark.parametrize("versions", [(), ("3.9",), ("3.11", "3.12"), tested.VERSIONS])
def test_archive_directory_preserves_partial_roster(tmp_path, versions):
    expected = {version: version.encode("ascii") for version in versions}
    for version, data in expected.items():
        (tmp_path / ("pytest-" + version + ".zip")).write_bytes(data)
    assert tested._read_archives(tmp_path) == expected


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement", "rewrite"])
def test_archive_directory_refuses_post_read_mutation(tmp_path, monkeypatch, kind):
    for version in ("3.9", "3.12"):
        (tmp_path / ("pytest-" + version + ".zip")).write_bytes(b"abcd")
    original = tested.bundle._read_regular
    reads = []

    def interrupted(path, maximum):
        data = original(path, maximum)
        reads.append(path)
        if len(reads) == 2:
            victim = reads[0]
            if kind == "extra":
                (tmp_path / "pytest-3.11.zip").write_bytes(b"abcd")
            elif kind == "removed":
                victim.unlink()
            elif kind == "rewrite":
                victim.write_bytes(b"wxyz")
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(b"abcd")
                replacement.replace(victim)
        return data

    monkeypatch.setattr(tested.bundle, "_read_regular", interrupted)
    with pytest.raises(gate.GateError):
        tested._read_archives(tmp_path)
    assert len(reads) == 2


def test_archive_directory_bounds_before_read_and_allows_exact_budget(tmp_path, monkeypatch):
    for version in ("3.9", "3.12"):
        (tmp_path / ("pytest-" + version + ".zip")).write_bytes(b"abcd")
    monkeypatch.setattr(tested, "MAX_ARCHIVE_BYTES", 4)
    monkeypatch.setattr(tested, "MAX_TOTAL_ARCHIVE_BYTES", 8)
    assert len(tested._read_archives(tmp_path)) == 2
    monkeypatch.setattr(tested.bundle, "_read_regular",
                        lambda *a, **k: pytest.fail("over-budget archive read"))
    monkeypatch.setattr(tested, "MAX_TOTAL_ARCHIVE_BYTES", 7)
    with pytest.raises(gate.GateError, match="aggregate byte budget"):
        tested._read_archives(tmp_path)
    monkeypatch.setattr(tested, "MAX_TOTAL_ARCHIVE_BYTES", 8)
    monkeypatch.setattr(tested, "MAX_ARCHIVE_BYTES", 3)
    with pytest.raises(gate.GateError, match="member exceeds size limit"):
        tested._read_archives(tmp_path)
