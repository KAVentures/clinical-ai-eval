"""Release receipt eligibility stays distinct from ordinary installed testing."""
from pathlib import Path
import subprocess

import pytest
import yaml

from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate


def workflow_steps():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    return workflow["jobs"]["wheel"]["steps"]


def step_by_name(steps, name):
    rows = [row for row in steps if row.get("name") == name]
    assert len(rows) == 1
    return rows[0]


@pytest.mark.parametrize("name,prerequisite", [
    ("Retain installed acceptance receipt", "steps.installed_acceptance.outcome != 'skipped'"),
    ("Upload installed acceptance evidence", "steps.retain_installed_receipt.outcome == 'success'"),
    ("Retain citation acceptance evidence", "steps.citation_acceptance.outcome == 'success'"),
    ("Upload citation acceptance evidence", "steps.retain_citation_receipt.outcome == 'success'"),
])
def test_main_only_receipt_steps_preserve_exact_eligibility(name, prerequisite):
    row = step_by_name(workflow_steps(), name)
    # Exact conjunction, not substring matching that could accidentally
    # permit a second alternative or negate a release-custody condition.
    assert row["if"] == (
        "${{ !cancelled() && github.event_name == 'pull_request' && "
        "github.base_ref == 'main' && " + prerequisite + " }}"
    )
    assert row.get("continue-on-error", False) is False


@pytest.mark.parametrize("ident", [
    "installed_acceptance", "core_payload_comparison",
    "signing_payload_comparison", "citation_acceptance",
])
def test_stacked_pr_still_runs_installed_and_payload_checks(ident):
    rows = [row for row in workflow_steps() if row.get("id") == ident]
    assert len(rows) == 1
    row = rows[0]
    assert "github.base_ref" not in row.get("if", "")
    assert row.get("continue-on-error", False) is False
    if ident == "signing_payload_comparison":
        assert row["if"] == "${{ !cancelled() && steps.installed_acceptance.outcome == 'success' }}"
        assert "Core comparison did not pass" in row["run"]
    else:
        assert "if" not in row


def test_release_custody_is_not_disabled_for_main_pr():
    steps = workflow_steps()
    installed = step_by_name(steps, "Retain installed acceptance receipt")
    citation = step_by_name(steps, "Retain citation acceptance evidence")
    assert "issue160_ci_evidence.py capture" in installed["run"]
    assert "issue160_citation_ci_evidence capture" in citation["run"]
    for name in ("Upload installed acceptance evidence", "Upload citation acceptance evidence"):
        row = step_by_name(steps, name)
        assert row["with"]["if-no-files-found"] == "error"
        assert "manifest.json" in row["with"]["path"]
        assert "report.json" in row["with"]["path"]


@pytest.fixture
def checkout(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args],
                                       stderr=subprocess.DEVNULL).decode().strip()
    git("init", "-b", "main")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "Fixture")
    git("commit", "--allow-empty", "-m", "root")
    git("checkout", "-b", "candidate")
    git("commit", "--allow-empty", "-m", "candidate")
    head = git("rev-parse", "HEAD")
    git("checkout", "main")
    git("commit", "--allow-empty", "-m", "base")
    base = git("rev-parse", "HEAD")
    git("merge", "--no-ff", "candidate", "-m", "synthetic merge")
    merge = git("rev-parse", "HEAD")
    env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_JOB": "wheel",
           "GITHUB_RUN_ID": "51", "GITHUB_RUN_ATTEMPT": "2",
           "GITHUB_REPOSITORY_ID": "13", "GITHUB_REPOSITORY": "example/clinical",
           "GITHUB_SHA": merge}
    event = {"number": 162, "repository": {"id": 13, "full_name": "example/clinical"},
             "pull_request": {"number": 162, "head": {"sha": head},
                              "base": {"sha": base, "ref": "main", "repo": {"id": 13}}}}
    return tmp_path, env, event


@pytest.mark.parametrize("target", ["integration/stack", "release", "Main", "main/other", ""])
def test_native_release_identity_remains_strict_for_non_main_checkout(checkout, target):
    root, env, event = checkout
    assert ci.capture_identity(root, env, event)["pr_number"] == 162
    event["pull_request"]["base"]["ref"] = target
    with pytest.raises(gate.GateError, match="PR must target main"):
        ci.capture_identity(root, env, event)
