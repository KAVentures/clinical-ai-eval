"""Strict CI export ingestion with synthetic exact-attempt records."""
import copy

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_citation_ci_evidence as citation
from tools import issue160_ci_provider_export as exporter
from tools import issue160_integration_gate as gate
from tools import issue160_release_evidence as release
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph


def pages(rows, key):
    return [{"page": i//exporter.PAGE_SIZE+1, "per_page": exporter.PAGE_SIZE,
             "response": {"total_count": len(rows), key: copy.deepcopy(rows[i:i+exporter.PAGE_SIZE])}}
            for i in range(0, len(rows)+1, exporter.PAGE_SIZE)]


def fixture_export(prepared):
    plan, pin = prepared[7:9]
    run, jobs, artifacts = prepared[10:13]
    row = {"run": copy.deepcopy(run), "job_pages": pages(jobs["jobs"], "jobs"),
           "artifact_pages": pages(artifacts["artifacts"], "artifacts")}
    return plan, pin, {"schema": exporter.INPUT, "before": row, "after": copy.deepcopy(row)}


@pytest.fixture
def retained(prepared):
    return fixture_export(prepared)


def assess(retained):
    plan, pin, value = retained
    return exporter.assess(plan, pin, value, exporter.input_pin(value))


def rows(value, side, key):
    return value[side][("job_pages" if key == "jobs" else "artifact_pages")][0]["response"][key]


def update_both(value, key, index, **changes):
    for side in ("before", "after"):
        rows(value, side, key)[index].update(copy.deepcopy(changes))


def test_exact_complete_exports_replay_without_establishing_artifact_bytes(retained):
    report = assess(retained)
    p = report["payload"]
    assert p["projected_snapshots_identical"]
    assert p["normalized_inputs_available"]
    assert p["metadata_blockers"] == []
    assert p["required_job_success_observed"]
    assert not p["artifact_bytes_supplied"]
    assert len(p["expected_artifact_metadata"]) == 3
    assert all(x["state"] == "observed_metadata_matches_native_identity"
               for x in p["expected_artifact_metadata"])
    assert all(p[k] is False for k in exporter.FLAGS)
    plan, pin, value = retained
    assert exporter.verify(report, report["sha256"], plan, pin, value,
                           exporter.input_pin(value)) == report


def test_normalized_inputs_work_with_canonical_native_assessor(prepared):
    from tools import issue160_combined_candidate_evidence as combined
    retained = fixture_export(prepared)
    data = assess(retained)["payload"]["normalized_native_inputs"]
    changed = list(prepared)
    changed[10:13] = [data[key] for key in ("run", "jobs", "artifacts")]
    p = combined.assess(*changed)["payload"]
    assert p["declared_source_and_ci_observations_complete"]


def test_unrelated_metadata_not_in_normalized_output(retained):
    _, _, value = retained
    value["before"]["run"]["display_title"] = "private unrelated prose"
    value["after"]["run"]["display_title"] = "different private prose"
    rows(value, "before", "jobs")[0]["runner_name"] = "private runner"
    rows(value, "after", "jobs")[0]["runner_name"] = "different runner"
    p = assess(retained)["payload"]
    assert p["projected_snapshots_identical"]
    assert "display_title" not in p["normalized_native_inputs"]["run"]
    assert "runner_name" not in str(p["normalized_native_inputs"])


def test_run_progress_change_is_reported_not_normalized(retained):
    _, _, value = retained
    value["before"]["run"].update(status="in_progress", conclusion=None)
    p = assess(retained)["payload"]
    assert p["snapshot_delta"]["run_changed"]
    assert not p["projected_snapshots_identical"]
    assert p["normalized_native_inputs"] is None
    assert p["metadata_blockers"] == ["retained_ci_snapshots_differ"]


def test_job_state_change_is_reported(retained):
    _, _, value = retained
    row = rows(value, "before", "jobs")[0]
    row.update(status="in_progress", conclusion=None)
    p = assess(retained)["payload"]
    assert p["snapshot_delta"]["jobs"]["changed_ids"] == [row["id"]]
    assert p["normalized_native_inputs"] is None


def test_nonrequired_step_failure_is_not_dropped(retained):
    _, _, value = retained
    for side in ("before", "after"):
        job = rows(value, side, "jobs")[0]
        job["steps"].append({"number": 999, "name": "Additional step", "status": "completed",
                             "conclusion": "failure"})
    p = assess(retained)["payload"]
    assert p["normalized_inputs_available"]
    assert not p["required_job_success_observed"]
    assert any(step["name"] == "Additional step" and step["conclusion"] == "failure"
               for job in p["normalized_native_inputs"]["jobs"]["jobs"] for step in job["steps"])


def test_empty_stable_pending_exports_are_valid_incomplete_inputs(retained):
    _, _, value = retained
    for side in ("before", "after"):
        value[side]["run"].update(status="queued", conclusion=None)
        value[side]["job_pages"] = pages([], "jobs")
        value[side]["artifact_pages"] = pages([], "artifacts")
    p = assess(retained)["payload"]
    assert p["normalized_inputs_available"]
    assert not p["required_job_success_observed"]
    assert all(row["state"] == "not_observed" for row in p["expected_artifact_metadata"])
    assert p["normalized_native_inputs"]["jobs"] == {"total_count": 0, "jobs": []}


def test_artifact_appearing_between_reads_blocks_normalization(retained):
    _, _, value = retained
    before = value["before"]["artifact_pages"][0]["response"]
    removed = before["artifacts"].pop()
    before["total_count"] -= 1
    p = assess(retained)["payload"]
    assert p["snapshot_delta"]["artifacts"]["only_after"] == [removed["id"]]
    assert not p["normalized_inputs_available"]


def test_artifact_expired_is_not_treated_as_missing(retained):
    _, _, value = retained
    update_both(value, "artifacts", 0, expired=True)
    p = assess(retained)["payload"]
    row = next(r for r in p["expected_artifact_metadata"] if r["metadata"] and r["metadata"]["expired"])
    assert row["state"] == "metadata_refused_by_native_validator"
    assert row["native_match"] is None
    assert p["metadata_blockers"] == ["artifact_metadata_refused:" + row["name"]]
    assert not p["normalized_inputs_available"]


@pytest.mark.parametrize("field,new", [("digest", None), ("workflow_run", None),
                                       ("digest", "sha1:"+"a"*40)])
def test_bad_expected_artifact_metadata_prevents_native_input_projection(retained, field, new):
    _, _, value = retained
    update_both(value, "artifacts", 0, **{field: new})
    p = assess(retained)["payload"]
    assert not p["normalized_inputs_available"]
    assert len(p["metadata_blockers"]) == 1
    assert any(r["state"] == "metadata_refused_by_native_validator" for r in p["expected_artifact_metadata"])


def test_irrelevant_artifact_kept_without_inventing_metadata(retained):
    _, _, value = retained
    for side in ("before", "after"):
        response = value[side]["artifact_pages"][0]["response"]
        response["artifacts"].append({"id": 999, "name": "old-attempt-report"})
        response["total_count"] += 1
    p = assess(retained)["payload"]
    assert p["normalized_inputs_available"]
    assert p["normalized_native_inputs"]["artifacts"]["artifacts"][-1] == {
        "id": 999, "name": "old-attempt-report"}


@pytest.mark.parametrize("field,new", [("run_id", 999), ("run_attempt", 999),
                                       ("head_sha", "f"*40), ("id", True)])
def test_wrong_job_identity_refused(retained, field, new):
    _, _, value = retained
    update_both(value, "jobs", 0, **{field: new})
    with pytest.raises(ValueError):
        assess(retained)


@pytest.mark.parametrize("field,new", [("run_attempt", 999), ("head_sha", "f"*40),
                                       ("pull_requests", []), ("workflow_id", 999)])
def test_wrong_run_identity_refused(retained, field, new):
    _, _, value = retained
    value["after"]["run"][field] = new
    with pytest.raises(ValueError):
        assess(retained)


def test_duplicate_artifact_name_refused(retained):
    _, _, value = retained
    for side in ("before", "after"):
        response = value[side]["artifact_pages"][0]["response"]
        row = dict(response["artifacts"][0], id=999)
        response["artifacts"].append(row)
        response["total_count"] += 1
    with pytest.raises(ValueError, match="duplicate expected artifact"):
        assess(retained)


def test_exact_page_total_and_terminal_page(monkeypatch):
    monkeypatch.setattr(exporter, "PAGE_SIZE", 2)
    raw = [{"id": n, "name": "artifact-%d" % n} for n in (1, 2, 3, 4)]
    paged = pages(raw, "artifacts")
    value, sizes = exporter._pages(paged, "artifacts", exporter._artifact)
    assert sizes == [2, 2, 0]
    assert value["artifacts"] == raw
    with pytest.raises(ValueError, match="terminal"):
        exporter._pages(paged[:-1], "artifacts", exporter._artifact)


@pytest.mark.parametrize("mode", ["short_middle", "wrong_page", "wrong_per_page", "total_change",
                                  "duplicate", "count", "wrong_count_type"])
def test_bad_pagination_refused(monkeypatch, mode):
    monkeypatch.setattr(exporter, "PAGE_SIZE", 2)
    raw = [{"id": n, "name": "artifact-%d" % n} for n in (1, 2, 3)]
    paged = pages(raw, "artifacts")
    if mode == "short_middle":
        paged[0]["response"]["artifacts"].pop()
    elif mode == "wrong_page":
        paged[1]["page"] = 3
    elif mode == "wrong_per_page":
        paged[1]["per_page"] = 1
    elif mode == "total_change":
        paged[1]["response"]["total_count"] = 4
    elif mode == "duplicate":
        paged[1]["response"]["artifacts"][0] = copy.deepcopy(raw[0])
    elif mode == "count":
        for page in paged:
            page["response"]["total_count"] = 4
    else:
        paged[0]["response"]["total_count"] = True
    with pytest.raises(ValueError):
        exporter._pages(paged, "artifacts", exporter._artifact)


def test_native_roster_limit_cannot_be_bypassed_by_truncation(monkeypatch):
    monkeypatch.setattr(ci, "MAX_RECORDS", 1)
    raw = [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}]
    with pytest.raises(ValueError, match="native roster limit"):
        exporter._pages(pages(raw, "artifacts"), "artifacts", exporter._artifact)


def test_wrong_independent_input_or_plan_pin(retained):
    plan, pin, value = retained
    for plan_pin, value_pin in ((pin, "f"*64), ("f"*64, exporter.input_pin(value))):
        with pytest.raises(ValueError):
            exporter.assess(plan, plan_pin, value, value_pin)


def test_resealed_normalization_cannot_bypass_replay(retained):
    plan, pin, value = retained
    report = assess(retained)
    payload = dict(report["payload"], provider_exports_authenticated=True)
    forged = gate.seal(exporter.SCHEMA, payload)
    with pytest.raises(ValueError, match="does not reproduce"):
        exporter.verify(forged, forged["sha256"], plan, pin, value, exporter.input_pin(value))


def write_raw(root, value):
    root.mkdir()
    for side in ("before", "after"):
        gate.write_json(root / (side+"-run.json"), value[side]["run"])
        for key, field in (("jobs", "job_pages"), ("artifacts", "artifact_pages")):
            for page in value[side][field]:
                gate.write_json(root / ("%s-%s-%03d.json" % (side, key, page["page"])), page["response"])


@pytest.mark.parametrize("mode", ["extra", "missing", "page_gap", "noncanonical", "symlink", "directory"])
def test_raw_directory_exact_roster(retained, tmp_path, mode):
    _, _, value = retained
    root = tmp_path / "raw"
    write_raw(root, value)
    path = root / "before-jobs-001.json"
    if mode == "extra":
        gate.write_json(root / "notes.json", {})
    elif mode == "missing":
        path.unlink()
    elif mode == "page_gap":
        path.rename(root / "before-jobs-002.json")
    elif mode == "noncanonical":
        path.rename(root / "before-jobs-1.json")
    elif mode == "symlink":
        path.unlink()
        path.symlink_to(root / "after-jobs-001.json")
    else:
        (root / "unexpected").mkdir()
    with pytest.raises((ValueError, OSError)):
        exporter.read_raw(root)


def test_cli_raw_export_assembly_and_verification(retained, tmp_path, capsys):
    plan, pin, value = retained
    root = tmp_path / "raw"
    write_raw(root, value)
    input_path, plan_path = tmp_path / "input.json", tmp_path / "plan.json"
    assert exporter.main(["assemble", "--directory", str(root), "--output", str(input_path)]) == 0
    assert gate.read_json(input_path) == value
    assert capsys.readouterr().out.strip() == exporter.input_pin(value)
    gate.write_json(plan_path, plan)
    flags = ["--ci-plan", str(plan_path), "--ci-plan-sha256", pin, "--input", str(input_path),
             "--input-sha256", exporter.input_pin(value)]
    report_path = tmp_path / "observation.json"
    assert exporter.main(["assess", *flags, "--output", str(report_path)]) == 0
    report = gate.read_json(report_path)
    verified = tmp_path / "verified.json"
    assert exporter.main(["verify", *flags, "--report", str(report_path), "--report-sha256",
                          report["sha256"], "--output", str(verified)]) == 0
    assert gate.read_json(verified) == report
    assert exporter.main(["assemble", "--directory", str(root), "--output", str(input_path)]) == 2
    assert exporter.main(["assemble", "--directory", str(root), "--output", str(root / "forbidden.json")]) == 2
