"""Real native Git objects exercise the original baseline and supplement scope."""
import copy
import subprocess

import pytest

from tools import issue160_additive_supplement_review as review
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True,
                                   stderr=subprocess.DEVNULL).strip()


def put(root, path, text):
    dst = root / path
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text)


def commit(root, message):
    git(root, "add", "-A")
    git(root, "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def ready(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Fixture")
    put(root, "caeval/original.py", "original\n")
    base = commit(root, "base")
    git(root, "checkout", "-b", "candidate")
    put(root, "tests_unit/test_original.py", "test\n")
    head = commit(root, "candidate")
    git(root, "checkout", "main")
    git(root, "merge", "--no-ff", "candidate", "-m", "exact merge")
    checkout = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "candidate")
    put(root, "tools/issue160_first.py", "# first\n")
    put(root, "docs/ISSUE160_FIRST.md", "first\n")
    first = commit(root, "first supplement")
    put(root, "tests_unit/test_issue160_second.py", "# second\n")
    put(root, "docs/ISSUE160_FIRST.md", "revised\n")
    second = commit(root, "second supplement")
    reader = gate.Git(root)
    spec = {"schema": review.SPEC, "repository": audit.REPOSITORY, "issue": 160,
        "baseline": {"pr_number": 181, "base_sha": base, "head_sha": head, "checkout_sha": checkout,
            "checkout_tree_sha": git(root, "rev-parse", checkout + "^{tree}"),
            "checkout_complete_tree_sha256": gate._tree_digest(reader.tree(checkout))},
        "supplements": [{"pr_number": 182, "base_sha": head, "head_sha": first},
                        {"pr_number": 183, "base_sha": first, "head_sha": second}]}
    return root, spec


def capture(root, spec):
    plan = review.freeze(spec, gate.digest(spec))
    return review.capture(root, root, plan, plan["sha256"], authorized=True)


def append(root, spec, path, text):
    result = copy.deepcopy(spec)
    old = result["supplements"][-1]
    put(root, path, text)
    head = commit(root, "supplement mutation")
    result["supplements"].append({"pr_number": old["pr_number"] + 1,
                                  "base_sha": old["head_sha"], "head_sha": head})
    return result


def test_native_original_preserved_with_explicit_supplement_revision(ready):
    root, spec = ready
    p = capture(root, spec)["payload"]
    assert p["baseline_head_tree_matches_tested_checkout"]
    assert p["original_baseline_preserved_with_only_declared_supplement_additions_or_revisions"]
    assert not p["all_declared_supplements_observed_additive_only"]
    assert p["scope_blockers"] == ["supplement_outside_declared_additive_scope:183"]
    assert p["baseline_preservation_blockers"] == []
    a, b = p["supplement_observations"]
    assert a["source_observation"]["change_counts"] == {"added": 2, "removed": 0, "modified": 0}
    assert b["source_observation"]["change_counts"] == {"added": 1, "removed": 0, "modified": 1}
    assert b["earlier_supplement_file_revision_count"] == 1
    assert b["original_baseline_entries_touched"] == 0
    assert p["cumulative_observation"]["change_counts"] == {"added": 3, "removed": 0, "modified": 0}
    assert all(not p[key] for key in review.FLAGS)


def test_touch_original_source_is_adverse(ready):
    root, spec = ready
    spec = append(root, spec, "caeval/original.py", "mutated\n")
    p = capture(root, spec)["payload"]
    assert not p["original_baseline_preserved_with_only_declared_supplement_additions_or_revisions"]
    assert p["supplement_observations"][-1]["original_baseline_entries_touched"] == 1
    assert p["cumulative_observation"]["change_counts"]["modified"] == 1


def test_reverted_baseline_touch_remains_visible(ready):
    root, spec = ready
    spec = append(root, spec, "caeval/original.py", "mutated\n")
    spec = append(root, spec, "caeval/original.py", "original\n")
    p = capture(root, spec)["payload"]
    assert p["cumulative_observation"]["existing_entries_preserved"]
    assert p["intermediate_changed_path_not_in_final_delta_count"] == 1
    assert not p["original_baseline_preserved_with_only_declared_supplement_additions_or_revisions"]


def test_outside_scope_addition_is_adverse(ready):
    root, spec = ready
    spec = append(root, spec, "caeval/new.py", "# new\n")
    p = capture(root, spec)["payload"]
    assert p["cumulative_observation"]["existing_entries_preserved"]
    assert not p["original_baseline_preserved_with_only_declared_supplement_additions_or_revisions"]
    assert p["cumulative_observation"]["change_category_counts"]["outside_declared_supplement_scope"] == 1


def test_executable_mode_is_not_ordinary_scope(ready):
    root, spec = ready
    put(root, "tools/issue160_exec.py", "# code\n")
    (root / "tools/issue160_exec.py").chmod(0o755)
    head = commit(root, "executable")
    spec["supplements"].append({"pr_number": 184, "base_sha": spec["supplements"][-1]["head_sha"],
                                 "head_sha": head})
    p = capture(root, spec)["payload"]
    assert p["supplement_observations"][-1]["nonadditive_change_outside_earlier_supplement_count"] == 1


@pytest.mark.parametrize("kind", ["wrong_parent", "duplicate_head", "wrong_tree_pin", "wrong_merge_tree", "wrong_pin"])
def test_wrong_boundary_refused(ready, kind):
    root, spec = ready
    if kind == "wrong_parent":
        spec["supplements"][-1]["base_sha"] = "1" * 40
    elif kind == "duplicate_head":
        spec["supplements"][-1]["head_sha"] = spec["supplements"][0]["head_sha"]
    elif kind == "wrong_tree_pin":
        spec["baseline"]["checkout_complete_tree_sha256"] = "f" * 64
    elif kind == "wrong_merge_tree":
        spec["baseline"]["checkout_tree_sha"] = "f" * 40
    with pytest.raises(ValueError):
        plan = review.freeze(spec, "f" * 64 if kind == "wrong_pin" else gate.digest(spec))
        review.capture(root, root, plan, plan["sha256"], authorized=True)


def test_scope_category_uses_exact_anchored_names():
    for path in ("tools/issue160_tool.py", "tests_unit/test_issue160_scope.py",
                 "docs/ISSUE160_SCOPE.md", "docs/issue160/retained-181/report.json",
                 ".github/workflows/issue160-scope.yml"):
        assert review.category(path) != review.CATEGORIES[-1]
    for path in ("caeval/issue160_tool.py", "docs/issue160/code.py",
                 "tools/issue160_tool.py.bak", ".github/workflows/ci.yml",
                 "tools/sub/issue160_tool.py"):
        assert review.category(path) == review.CATEGORIES[-1]


def test_verify_rejects_resealed_authority(ready):
    root, spec = ready
    plan = review.freeze(spec, gate.digest(spec))
    value = review.capture(root, root, plan, plan["sha256"], authorized=True)
    forged = gate.seal(review.REPORT, dict(value["payload"], merge_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], root, root, plan, plan["sha256"], authorized=True)
