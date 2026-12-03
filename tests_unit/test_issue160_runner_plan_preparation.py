"""Prepare CI plans only from original pinned runner archive observations."""
import copy
import hashlib

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tools import issue160_runner_plan_preparation as prepare
from tests_unit.test_issue160_combined_candidate_evidence import prepared, graph, reseal
from tests_unit.test_issue160_ci_evidence import archive, receipt, native_receipts, receipt_members
from tests_unit.test_issue160_citation_traceability import git


def byte_pin(raw):
    return None if raw is None else hashlib.sha256(raw).hexdigest()


def scope_of(plan):
    return {**{key: plan["identity"][key] for key in prepare.SCOPE_FIELDS if key != "workflow_id"},
            "workflow_id": plan["workflow_id"]}


def inputs(root, scope, run, jobs, artifacts, raw):
    frozen = prepare.freeze(scope, gate.digest(run), gate.digest(jobs), gate.digest(artifacts),
                            byte_pin(raw), authorized=True)
    return root, frozen, frozen["sha256"], run, jobs, artifacts, raw


@pytest.fixture
def ready(prepared):
    root, plan = prepared[0], prepared[7]["ci_plan"]
    return inputs(root, scope_of(plan), *prepared[10:14]), plan


def capture(args):
    return prepare.capture(*args, authorized=True)


def test_native_original_runner_plan_prepared_and_reproduced(ready):
    args, original = ready
    value = capture(args)
    p = value["payload"]
    assert p["proposed_ci_plan"] == original
    assert p["proposed_ci_plan_sha256"] == ci.pin_plan(original)
    assert p["installed_archive_supplied"]
    assert p["installed_manifest_sha256"] == p["original_ci_assessment"]["payload"]["installed"]["manifest_sha256"]
    assert p["plan_preparation_state"] == "runner_bound_plan_prepared_for_independent_review"
    binding = p["native_checkout_binding"]
    identity = original["identity"]
    assert binding["commit"] == identity["checkout_sha"]
    assert binding["tree"] == identity["checkout_tree_sha"]
    assert binding["parents"] == [identity["base_sha"], identity["head_sha"]]
    assert binding["complete_tree_sha256"] == gate._tree_digest(gate.Git(args[0]).tree(binding["commit"]))
    assert p["original_ci_assessment"] == ci.assess(original, ci.pin_plan(original), *args[3:])
    assert p["independent_plan_review_required"]
    assert all(p[key] is False for key in prepare.FLAGS)
    assert prepare.verify(value, value["sha256"], *args, authorized=True) == value
    assert prepare.export_candidate(value, value["sha256"], *args, authorized=True) == original


def test_preparation_does_not_depend_on_live_worktree(ready):
    args, _ = ready
    expected = capture(args)
    git(args[0], "checkout", "combined")
    assert capture(args) == expected
    assert git(args[0], "status", "--porcelain") == ""


@pytest.mark.parametrize("artifact_exists", [False, True])
def test_missing_archive_never_fabricates_checkout_or_candidate_plan(ready, monkeypatch, artifact_exists):
    args, _ = ready
    root, frozen, _, run, jobs, artifacts, _ = args
    if not artifact_exists:
        artifacts = {"artifacts": [], "total_count": 0}
    new = inputs(root, frozen["payload"]["scope"], run, jobs, artifacts, None)
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("missing archive accessed native Git"))
    value = capture(new)
    p = value["payload"]
    assert p["installed_artifact"] is not None if artifact_exists else p["installed_artifact"] is None
    assert p["native_checkout_binding"] is p["proposed_ci_plan"] is p["proposed_ci_plan_sha256"] is None
    assert p["original_ci_assessment"] is None
    assert not p["installed_archive_supplied"]
    assert p["plan_preparation_state"] == "runner_archive_not_supplied"
    assert p["observed_blockers"] == [
        "installed_receipt_archive_not_supplied" if artifact_exists else "installed_receipt_artifact_not_observed"]
    with pytest.raises(ValueError, match="not available"):
        prepare.export_candidate(value, value["sha256"], *new, authorized=True)


def test_pending_workflow_retains_observed_jobs_and_missing_archive(ready):
    args, _ = ready
    root, frozen, _, run, _, _, _ = args
    run = dict(run, status="in_progress", conclusion=None)
    new = inputs(root, frozen["payload"]["scope"], run, {"jobs": [], "total_count": 0},
                 {"artifacts": [], "total_count": 0}, None)
    p = capture(new)["payload"]
    assert p["proposed_ci_plan"] is None
    assert p["observed_workflow"] == {"status": "in_progress", "conclusion": None}
    assert all(row["status"] == "not_observed" for row in p["observed_jobs"])
    assert "workflow_success_not_observed" in p["observed_blockers"]
    assert len(p["observed_blockers"]) == 2 + len(ci.REQUIRED_STEPS)


@pytest.mark.parametrize("index", [2, 3, 4, 5, 6])
def test_input_pin_tampering_refused_before_archive_or_native_read(ready, monkeypatch, index):
    args, _ = ready
    changed = list(args)
    if index == 2:
        changed[index] = "f"*64
    elif index == 6:
        changed[index] += b" "
    else:
        changed[index] = dict(changed[index], unretained_change=True)
    monkeypatch.setattr(ci, "_read_archive", lambda *a: pytest.fail("invalid pin reached archive"))
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid pin reached Git"))
    with pytest.raises(ValueError):
        capture(changed)


@pytest.mark.parametrize("kind", ["checkout_in_scope", "preview_in_scope", "bool", "same_head_base", "workflow"])
def test_freeze_exact_expected_scope_and_independent_pins(ready, kind):
    args, _ = ready
    scope = copy.deepcopy(args[1]["payload"]["scope"])
    if kind == "checkout_in_scope":
        scope["checkout_sha"] = "a"*40
    elif kind == "preview_in_scope":
        scope["merge_preview_sha"] = "a"*40
    elif kind == "bool":
        scope["run_attempt"] = True
    elif kind == "same_head_base":
        scope["head_sha"] = scope["base_sha"]
    else:
        scope["workflow_id"] = 0
    with pytest.raises(ValueError):
        prepare.freeze(scope, *(args[1]["payload"][key] for key in prepare.PIN_FIELDS),
                       args[1]["payload"]["archive_sha256"], authorized=True)


@pytest.mark.parametrize("key", ["pr_number", "run_id", "run_attempt", "head_sha", "base_sha",
                                 "repository_id", "workflow_id"])
def test_explicit_scope_must_match_provider_run_before_archive_decode(ready, monkeypatch, key):
    args, _ = ready
    scope = copy.deepcopy(args[1]["payload"]["scope"])
    scope[key] = "f"*40 if key.endswith("_sha") else scope[key]+1
    changed = inputs(args[0], scope, *args[3:])
    monkeypatch.setattr(ci, "_read_archive", lambda *a: pytest.fail("mismatched provider scope reached archive"))
    with pytest.raises(ValueError):
        capture(changed)


def replace_archive(args, raw):
    root, frozen, _, run, jobs, artifacts, _ = args
    artifacts = copy.deepcopy(artifacts)
    name = ci.artifact_name(frozen["payload"]["scope"])
    item = next(row for row in artifacts["artifacts"] if row["name"] == name)
    item["digest"] = "sha256:"+byte_pin(raw)
    return inputs(root, frozen["payload"]["scope"], run, jobs, artifacts, raw)


def archive_for(identity):
    report = receipt(identity)
    native = native_receipts(report)
    return archive([("manifest.json", ci.make_manifest(identity, report, native)),
                    ("report.json", report), *receipt_members(native)])


@pytest.mark.parametrize("key", ["pr_number", "run_id", "run_attempt", "head_sha", "base_sha"])
def test_resealed_original_manifest_cannot_replace_operator_scope(ready, key):
    args, original = ready
    identity = dict(original["identity"])
    identity[key] = "f"*40 if key.endswith("_sha") else identity[key]+1
    changed = replace_archive(args, archive_for(identity))
    with pytest.raises(ValueError, match="archive identity differs"):
        capture(changed)


@pytest.mark.parametrize("kind", ["tree", "checkout", "reversed_parents"])
def test_valid_archive_cannot_replace_native_merge_identity(ready, kind):
    args, original = ready
    root = args[0]
    identity = dict(original["identity"])
    if kind == "tree":
        identity["checkout_tree_sha"] = "f"*40
    elif kind == "checkout":
        identity["checkout_sha"] = "f"*40
    else:
        identity["checkout_sha"] = git(root, "commit-tree", identity["checkout_tree_sha"],
                                       "-p", identity["head_sha"], "-p", identity["base_sha"],
                                       "-m", "wrong ordered parents")
    changed = replace_archive(args, archive_for(identity))
    with pytest.raises(ValueError):
        capture(changed)


def test_provider_digest_and_independent_byte_pin_both_required(ready, monkeypatch):
    args, _ = ready
    root, frozen, _, run, jobs, artifacts, raw = args
    artifacts = copy.deepcopy(artifacts)
    name = ci.artifact_name(frozen["payload"]["scope"])
    next(row for row in artifacts["artifacts"] if row["name"] == name)["digest"] = "sha256:"+"f"*64
    changed = inputs(root, frozen["payload"]["scope"], run, jobs, artifacts, raw)
    monkeypatch.setattr(ci, "_read_archive", lambda *a: pytest.fail("wrong artifact digest reached archive"))
    with pytest.raises(ValueError, match="archive pins differ"):
        capture(changed)


def test_unapproved_or_resealed_preparation_never_exports_plan(ready):
    args, _ = ready
    value = capture(args)
    with pytest.raises(ValueError):
        prepare.capture(*args)
    with pytest.raises(ValueError):
        prepare.export_candidate(value, value["sha256"], *args)
    changed = reseal(value, lambda p: p.update(generated_ci_plan_independently_approved=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        prepare.export_candidate(changed, changed["sha256"], *args, authorized=True)


def test_cli_freeze_capture_verify_export_exact_candidate(ready, tmp_path, capsys):
    args, original = ready
    root, plan, pin, run, jobs, artifacts, raw = args
    scope = tmp_path / "scope.json"
    gate.write_json(scope, plan["payload"]["scope"])
    common = ["--repository", str(root), "--confirm-private-custody"]
    frozen = tmp_path / "frozen.json"
    flags = ["--scope", str(scope), "--archive-sha256", byte_pin(raw)]
    for key in prepare.PIN_FIELDS:
        flags += ["--"+key.replace("_", "-"), plan["payload"][key]]
    assert prepare.main(["freeze", *common, *flags, "--output", str(frozen)]) == 0
    assert gate.read_json(frozen) == plan
    common += ["--preparation-scope", str(frozen), "--preparation-scope-sha256", pin]
    for label, value in (("run", run), ("jobs", jobs), ("artifacts", artifacts)):
        path = tmp_path / (label+".json")
        gate.write_json(path, value)
        common += ["--"+label, str(path)]
    archive_path = tmp_path / "runner.zip"
    archive_path.write_bytes(raw)
    common += ["--archive", str(archive_path)]
    report_path = tmp_path / "report.json"
    assert prepare.main(["capture", *common, "--output", str(report_path)]) == 0
    report = gate.read_json(report_path)
    assert report == capture(args)
    common += ["--report", str(report_path), "--report-sha256", report["sha256"]]
    output = tmp_path / "verified.json"
    assert prepare.main(["verify", *common, "--output", str(output)]) == 0
    assert gate.read_json(output) == report
    candidate = tmp_path / "candidate.json"
    assert prepare.main(["export-candidate", *common, "--output", str(candidate)]) == 0
    assert gate.read_json(candidate) == original
    assert capsys.readouterr().out.splitlines()[-1] == ci.pin_plan(original)
    assert prepare.main(["export-candidate", *common, "--output", str(candidate)]) == 2
    assert prepare.main(["export-candidate", *common, "--output", str(root/"forbidden.json")]) == 2
