"""Regression coverage for exact native review contexts and static observations."""
import copy

import pytest

from tools import issue160_additive_supplement_review as boundary
from tools import issue160_commit_scope_review as history
from tools import issue160_integration_gate as gate
from tools import issue160_supplement_review_inventory as review
from tests_unit.test_issue160_additive_supplement_review import ready, git, put, commit
from tests_unit.test_issue160_commit_scope_review import extend


def inputs(root, spec):
    plan = boundary.freeze(spec, gate.digest(spec))
    report = history.capture(root, root, plan, plan["sha256"], authorized=True)
    return root, root, plan, plan["sha256"], report, report["sha256"]


def run(root, spec):
    return review.capture(*inputs(root, spec), authorized=True)["payload"]


def test_native_inventory_preserves_prior_and_final_contexts(ready):
    root, spec = ready
    p = run(root, spec)
    assert p["source_context_count"] == 4
    assert p["final_entry_context_count"] == 3
    assert p["nonfinal_entry_context_count"] == 1
    assert p["original_entry_context_count"] == 0
    assert p["historical_event_count"] == 4
    assert p["historical_changed_path_count"] == 3
    assert p["review_reason_counts"]["manual_source_review"] == 4
    assert p["review_reason_counts"]["historical_nonfinal_content_review"] == 1
    assert p["review_reason_counts"]["document_claim_review"] == 2
    assert p["review_reason_counts"]["python_execution_review"] == 1
    assert p["review_reason_counts"]["test_assertion_review"] == 1
    assert not any(p[k] for k in review.FLAGS)
    assert gate.digest(p["review_contexts"]) == p["review_context_roster_sha256"]
    assert all(not row["review_completed"] for row in p["review_contexts"])
    assert len({row["review_context_id"] for row in p["review_contexts"]}) == 4


def test_original_entry_change_retains_both_sides(ready):
    root, spec = ready
    put(root, "caeval/original.py", "changed\n")
    spec = extend(spec, commit(root, "change original"))
    p = run(root, spec)
    rows = [r for r in p["review_contexts"] if r["path"] == "caeval/original.py"]
    assert len(rows) == 2
    assert sum(r["original_entry_context"] for r in rows) == 1
    assert sum(r["final_entry_context"] for r in rows) == 1
    assert all("original_or_outside_scope_change" in r["review_reasons"] for r in rows)
    assert p["source_scope_blockers"]


def test_identical_blob_at_two_paths_keeps_two_contexts(ready):
    root, spec = ready
    put(root, "tools/issue160_copy_a.py", "# same\n")
    put(root, "tools/issue160_copy_b.py", "# same\n")
    spec = extend(spec, commit(root, "identical blobs"))
    p = run(root, spec)
    rows = [r for r in p["review_contexts"] if "copy_" in r["path"]]
    assert len(rows) == 2
    assert rows[0]["entry"] == rows[1]["entry"]
    assert rows[0]["review_context_id"] != rows[1]["review_context_id"]
    assert p["distinct_blob_count"] < p["source_context_count"]


def test_removed_transient_blob_reviewed(ready):
    root, spec = ready
    path = "tools/issue160_ephemeral.py"
    put(root, path, "import os\nos.system('not executed')\n")
    commit(root, "transient source")
    (root / path).unlink()
    spec = extend(spec, commit(root, "remove transient source"))
    p = run(root, spec)
    row = next(r for r in p["review_contexts"] if r["path"] == path)
    assert not row["final_entry_context"]
    assert row["static_features"]["call_feature_counts"]["os"] == 1
    assert len(row["references"]) == 2
    assert "not executed" not in str(row)


def test_nonordinary_entry_remains_unread(ready):
    root, spec = ready
    path = root / "tools/issue160_link.py"
    path.symlink_to("../caeval/original.py")
    spec = extend(spec, commit(root, "symlink"))
    p = run(root, spec)
    row = next(r for r in p["review_contexts"] if r["path"] == "tools/issue160_link.py")
    assert row["exact_blob_observation"]["preview_state"] == "symlink_not_read"
    assert row["static_features"]["state"] == "text_unavailable"
    assert "nonordinary_entry_review" in row["review_reasons"]


def test_python_observation_never_executes(tmp_path):
    target = tmp_path / "forbidden"
    text = "import pathlib as p\np.Path(" + repr(str(target)) + ").touch()\n"
    f = review.python_features(text)
    assert f["state"] == "python_ast_observed"
    assert f["call_feature_counts"]["filesystem"] == 1
    assert f["unresolved_call_expression_count"] == 1
    assert not target.exists()
    assert str(target) not in str(f)


def test_python_aliases_and_dynamic_expressions():
    f = review.python_features(
        "from subprocess import run as invoke\n"
        "import urllib.request as req\n"
        "def example():\n"
        "    assert invoke([])\n"
        "    req.urlopen('redacted')\n"
        "    eval('redacted')\n"
        "    factory()()\n"
    )
    assert f["call_feature_counts"] == {"dynamic_execution": 1, "network": 1, "process": 1}
    assert f["assert_statement_count"] == 1
    assert f["unresolved_call_expression_count"] == 1
    assert f["definition_names"] == ["example"]
    assert "redacted" not in str(f)


@pytest.mark.parametrize("value", ["def broken(", "\x00", "if True print(1)"])
def test_invalid_python_visible(value):
    assert review.python_features(value)["state"] == "python_parse_unavailable"


def test_python_budget(monkeypatch):
    monkeypatch.setattr(review, "MAX_AST_NODES", 2)
    assert review.python_features("x = 1")["state"] == "python_ast_budget_exceeded"


def test_workflow_observes_on_and_permissions():
    f = review.workflow_features(
        "on: [push, pull_request]\n"
        "permissions: {contents: read}\n"
        "jobs:\n"
        "  build:\n"
        "    permissions: {contents: write}\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - uses: org/action@" + "a" * 40 + "\n"
        "      - run: echo private-marker\n"
        "        env: {TOKEN: '\${{ secrets.PRIVATE }}'}\n"
    )
    assert f["state"] == "workflow_declarations_observed"
    assert f["triggers"] == ["pull_request", "push"]
    assert f["permissions"]["entries"] == {"contents": "read"}
    job = f["jobs"][0]
    assert job["permissions"]["entries"] == {"contents": "write"}
    assert job["step_secret_marker_count"] == 1
    assert job["run_step_count"] == 1
    assert [a["state"] for a in job["action_references"]] == [
        "mutable_or_unclassified_reference", "full_sha1_reference"]
    assert "private-marker" not in str(f)
    assert "PRIVATE" not in str(f)


@pytest.mark.parametrize("source", [
    "on: push\non: pull_request\njobs: {}",
    "on: &anchor push\njobs: *anchor",
    "on: !custom push\njobs: {}",
    "on: push\npermissions: invalid\njobs: {build: {steps: []}}",
    "on: push\njobs: [",
    "on: push\njobs: {build: {steps: invalid}}",
])
def test_workflow_unavailable_on_unsupported_structure(source):
    assert review.workflow_features(source)["state"] == "workflow_parse_unavailable"


@pytest.mark.parametrize("source", ['{"x":1,"x":2}', '{"x":NaN}', '[', '{"x":Infinity}'])
def test_invalid_json_visible(source):
    assert review.json_features(source)["state"] == "json_parse_unavailable"


def test_json_summary_does_not_retain_values():
    f = review.json_features('{"secret":"never emit this","nested":{"a":1}}')
    assert f["top_level_keys"] == ["nested", "secret"]
    assert f["top_level_item_count"] == 2
    assert "never emit this" not in str(f)


def test_budget_does_not_silently_drop_contexts(ready, monkeypatch):
    root, spec = ready
    monkeypatch.setattr(review, "MAX_ROWS", 2)
    with pytest.raises(ValueError, match="context budget"):
        run(root, spec)


def test_unavailable_blob_explicit(ready, monkeypatch):
    root, spec = ready
    monkeypatch.setattr(review.preview, "MAX_BLOB_BYTES", 1)
    p = run(root, spec)
    assert p["source_context_count"] == 4
    assert p["preview_state_counts"] == {"blob_size_limit": 4}
    assert p["review_reason_counts"]["unavailable_static_observation"] == 4


def test_forged_historical_report_refused(ready):
    root, spec = ready
    args = inputs(root, spec)
    forged = gate.seal(history.REPORT, dict(args[4]["payload"], change_event_count=0))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.capture(*args[:4], forged, forged["sha256"], authorized=True)


@pytest.mark.parametrize("key,value", [
    ("merge_authorized", True),
    ("source_context_count", 0),
    ("security_review_completed", True),
    ("review_contexts", []),
])
def test_forged_inventory_refused(ready, key, value):
    root, spec = ready
    args = inputs(root, spec)
    result = review.capture(*args, authorized=True)
    forged = gate.seal(review.REPORT, dict(result["payload"], **{key: value}))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *args, authorized=True)


def test_inventory_replay_and_authorization(ready):
    root, spec = ready
    args = inputs(root, spec)
    with pytest.raises(ValueError, match="explicit private"):
        review.capture(*args)
    result = review.capture(*args, authorized=True)
    assert review.verify(result, result["sha256"], *args, authorized=True) == result
