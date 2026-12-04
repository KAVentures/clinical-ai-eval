"""Run explicitly selected original regression tests against an exact successor.

Both sides use the *original complete tests_unit tree*, including helpers,
not the successor's revised test files. The successor source stays at
its exact native checkout. Disposable local clones alone are modified.
The trusted test interpreter runs without automatic third-party pytest
plugins, implicit Python paths or raw test output publication.

This is not a sandbox or proof of semantic equivalence, clinical safety,
complete source preservation, independent review or full CI execution.
"""
from __future__ import annotations

import argparse
from collections import Counter
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import tempfile

from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_local_rehearsal as local
from . import issue160_private_combined_replay as bundle
from . import issue160_private_test_comparison as compare
from . import issue160_pytest_private_identity as private
from . import issue160_rehearsal_checkout as checkout

SPEC = "issue160-historical-contract-campaign-spec/1"
PLAN = "issue160-historical-contract-campaign-plan/1"
REPORT = "issue160-historical-contract-rehearsal/1"
MAX_CASES = 12
MAX_SELECTED = 24
MAX_SECONDS = 3600
PLUGIN_FILES = ("issue160_integration_gate.py", "issue160_pytest_event_junit.py",
                "issue160_pytest_timing.py", "issue160_pytest_private_identity.py")
FLAGS = (
    "all_original_regressions_selected", "full_repository_ci_reproduced",
    "full_source_semantics_preserved", "execution_attested", "candidate_environment_equivalent",
    "individual_subtest_identities_established", "independent_review_completed",
    "clinical_qualification_established", "merge_authorized", "deployment_authorized",
)
LIMITATIONS = (
    "Selected paths are operator-declared original regression contracts, not exhaustive tests of changed source.",
    "Both disposable executions use the exact complete historical tests_unit tree, including original helpers.",
    "Successor non-test tracked bytes remain at the exact pinned successor checkout at verification boundaries.",
    "Original and successor source configuration and dependencies can differ; one shared interpreter is used.",
    "The private identity recorder compares ordinary phase outcomes and subtest outcome totals, not individual subtest identity.",
    "A trusted test process is not sandboxed; boundary checks cannot attest unchanged bytes throughout execution.",
    "Missing profiles, collection errors, failed tests, nonzero exits, timeouts and boundary changes remain explicit adverse observations.",
    "Raw identities, keys, test output and disposable clones are not published; the source-free summary is not a durable private profile archive.",
    "No review, full CI, requirement closure, semantic equivalence or clinical qualification is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _test_path(value):
    path = gate._path(value)
    gate.require(path.startswith("tests_unit/test_") and path.endswith(".py"), "unsupported selected original test path")
    return path


def normalize(spec):
    gate.fields(spec, ("schema", "repository", "issue", "candidate", "cases"))
    same(spec["schema"], SPEC, "unsupported historical contract scope")
    same(spec["repository"], audit.REPOSITORY, "wrong historical contract repository")
    same(spec["issue"], 160, "wrong historical contract issue")
    t = gate.fields(spec["candidate"], ("pr_number", "base_sha", "head_sha", "checkout_sha",
                                        "checkout_tree_sha", "checkout_complete_tree_sha256"))
    target = {"pr_number": audit._number(t["pr_number"]), **{
        key: gate._oid(t[key], "sha1") for key in ("base_sha", "head_sha", "checkout_sha", "checkout_tree_sha")},
        "checkout_complete_tree_sha256": gate._digest(t["checkout_complete_tree_sha256"])}
    gate.require(len({target["base_sha"], target["head_sha"], target["checkout_sha"]}) == 3,
                 "distinct candidate merge checkout required")
    rows = spec["cases"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_CASES, "bounded original contract cases required")
    cases, seen = [], set()
    for row in rows:
        gate.fields(row, ("dependency_pr", "original_head", "selected_tests"))
        n = audit._number(row["dependency_pr"])
        gate.require(n not in seen and n < target["pr_number"], "invalid or duplicate historical dependency")
        seen.add(n)
        head = gate._oid(row["original_head"], "sha1")
        gate.require(head != target["checkout_sha"] and head != target["head_sha"],
                     "distinct historical source required")
        tests = row["selected_tests"]
        gate.require(isinstance(tests, list) and 1 <= len(tests) <= MAX_SELECTED, "bounded selected test roster required")
        selected, paths = [], set()
        for item in tests:
            gate.fields(item, ("path", "blob_oid"))
            path = _test_path(item["path"])
            gate.require(path not in paths, "duplicate selected historical test path")
            paths.add(path)
            selected.append({"path": path, "blob_oid": gate._oid(item["blob_oid"], "sha1")})
        cases.append({"dependency_pr": n, "original_head": head,
                      "selected_tests": sorted(selected, key=lambda x: x["path"])})
    return {"schema": SPEC, "repository": audit.REPOSITORY, "issue": 160, "candidate": target,
            "cases": sorted(cases, key=lambda row: row["dependency_pr"])}


def freeze(spec, spec_pin):
    normalized = normalize(spec)
    same(gate.digest(normalized), gate._digest(spec_pin), "historical contract specification pin differs")
    return gate.seal(PLAN, {"spec": normalized, "spec_sha256": spec_pin,
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["spec"], p["spec_sha256"]), "historical contract plan differs")
    return p


def _test_tree(tree):
    return {path: entry for path, entry in tree.items() if path.startswith("tests_unit/")}


def _overlay(original, candidate):
    old = _test_tree(original)
    gate.require(old, "empty historical test tree")
    result = {path: entry for path, entry in candidate.items() if not path.startswith("tests_unit/")}
    result.update(old)
    gate.require(len(result) <= gate.MAX_PATHS, "historical overlay exceeds tree budget")
    return result


def _source_scope(repository, spec, number):
    rows = [row for row in spec["cases"] if row["dependency_pr"] == number]
    gate.require(type(number) is int and len(rows) == 1, "selected historical case absent from frozen plan")
    row, target = rows[0], spec["candidate"]
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1" and git._run("rev-parse", "--is-shallow-repository") == b"false\n",
                 "complete trusted SHA-1 repository required")
    merge = independent.local_merge_identity(repository, target)
    before, after = git.tree(row["original_head"]), git.tree(target["checkout_sha"])
    same(gate._tree_digest(after), target["checkout_complete_tree_sha256"], "successor complete tree differs")
    for item in row["selected_tests"]:
        entry = before.get(item["path"])
        gate.require(entry is not None and entry["type"] == "blob" and entry["mode"] in ("100644", "100755"),
                     "selected historical test is not a regular Git blob")
        same(entry["oid"], item["blob_oid"], "selected historical test blob differs")
    expected = _overlay(before, after)
    return git, row, merge, before, after, expected


def _index(git):
    raw = git._run("ls-files", "--stage", "-z")
    rows = {}
    for value in raw.split(b"\0"):
        if not value:
            continue
        header, sep, path = value.partition(b"\t")
        gate.require(bool(sep), "invalid index entry")
        mode, oid, stage = header.decode("ascii").split(" ")
        gate.require(stage == "0" and mode in ("100644", "100755"), "unsupported index stage or mode")
        name = gate._path(path.decode("utf-8"))
        gate.require(name not in rows, "duplicate index entry")
        rows[name] = {"mode": mode, "type": "blob", "oid": gate._oid(oid, git.object_format)}
        gate.require(len(rows) <= gate.MAX_PATHS, "index roster exceeds budget")
    flags = git._run("ls-files", "-v", "-z")
    gate.require(all(not row or row.startswith(b"H ") for row in flags.split(b"\0")),
                 "unsupported index flags")
    return rows


def verify_worktree(repository, source, expected):
    """Check exact staged tree and raw tracked bytes, not Git status alone."""
    git = gate.Git(repository)
    same(git._run("rev-parse", "--verify", "HEAD").decode("ascii").strip(), source, "disposable HEAD differs")
    same(_index(git), expected, "disposable index differs from exact planned tree")
    gate.require(not git._run("diff", "--name-only", "-z"), "unstaged tracked file changes")
    gate.require(not git._run("ls-files", "--others", "-z"), "untracked or ignored disposable files observed")
    root, total = Path(git.repository), 0
    for name, entry in sorted(expected.items()):
        gate.require(entry["type"] == "blob" and entry["mode"] in ("100644", "100755"),
                     "nonregular tracked rehearsal entry")
        path = checkout._path(root, name)
        oid, size, mode = checkout._blob(path, git.object_format,
                                        min(checkout.MAX_BLOB_BYTES, checkout.MAX_CHECKOUT_BYTES-total))
        same(oid, entry["oid"], "disposable tracked raw blob differs")
        if os.name == "posix":
            same(bool(mode & stat.S_IXUSR), entry["mode"] == "100755", "disposable executable mode differs")
        total += size
    same(_index(git), expected, "disposable index changed during verification")
    gate.require(not git._run("diff", "--name-only", "-z") and not git._run("ls-files", "--others", "-z"),
                 "disposable tracked or untracked state changed during verification")
    return {"head_commit": source, "expected_worktree_sha256": gate._tree_digest(expected),
            "tracked_file_count": len(expected), "tracked_raw_byte_count": total}


def _git_write(git, *args, clone=False):
    env = dict(git.env)
    if clone:
        # Only the approved local file transport, never an external remote.
        env["GIT_ALLOW_PROTOCOL"] = "file"
    command = ["git", "-c", "core.hooksPath=" + os.devnull, "-C", git.repository, *args]
    try:
        completed = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise gate.GateError("disposable Git preparation unavailable") from exc
    gate.require(completed.returncode == 0, "disposable Git preparation refused")


def _clone(git, destination, source):
    _git_write(git, "clone", "--local", "--no-hardlinks", "--no-checkout", "--",
               git.repository, str(destination), clone=True)
    local_git = gate.Git(destination)
    _git_write(local_git, "checkout", "--detach", source)
    checkout.verify(destination, source)
    return local_git


def _plugins(root):
    package = root / "issue160_review_plugins"
    package.mkdir(mode=0o700)
    (package / "__init__.py").write_bytes(b"")
    trusted = Path(__file__).resolve().parent
    for name in PLUGIN_FILES:
        raw = bundle._read_regular(trusted / name, 1024 * 1024)
        bundle._write_private(package / name, raw)
    return root


def _execute(repository, source, expected, paths, key, key_pin, plugins, out, seconds):
    before = verify_worktree(repository, source, expected)
    env = local._environment(out)
    env["PYTHONPATH"] = str(plugins)
    # No provider or model credentials are required. The caller must
    # run on a trusted isolated interpreter with no secrets supplied.
    for name in list(env):
        if name in ("GH_TOKEN", "GITHUB_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                    "GOOGLE_API_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "AZURE_OPENAI_API_KEY", "CAEVAL_HOME"):
            env.pop(name, None)
    destination = out / "identities.json"
    command = [sys.executable, "-B", "-m", "pytest", "-q", "--rootdir", str(repository),
               "-p", "no:cacheprovider", "-p", "issue160_review_plugins.issue160_pytest_private_identity",
               "--issue160-identity-profile", str(destination), "--issue160-identity-key-file", str(key),
               "--issue160-identity-source", source, "--", *paths]
    status, code = local._run(command, repository, env, seconds)
    try:
        after = verify_worktree(repository, source, expected)
        same(after, before, "disposable worktree boundary changed")
        boundary = True
    except (ValueError, OSError, UnicodeError):
        boundary = False
    value = None
    if destination.exists():
        try:
            candidate = gate.read_json(destination)
            p = private.validate(candidate, candidate["sha256"])
            same(p["source_commit_label"], source, "private observation source differs")
            same(p["python_version"], "%d.%d" % sys.version_info[:2], "private observation interpreter differs")
            same(p["key_commitment"], key_pin, "private observation key differs")
            same(p["pytest_exit_status"], code, "private observation process exit differs")
            gate.require(all(row["path"] in paths for row in p["items"]), "outside selected original test identity")
            value = candidate
        except (ValueError, OSError, TypeError, KeyError, UnicodeError):
            value = None
    return {"process_state": status, "process_exit_status": code, "boundary_verified": boundary,
            "pre_execution_tree": before, "profile": value}


def _outcome_summary(observation):
    value = observation["profile"]
    result = {key: observation[key] for key in ("process_state", "process_exit_status",
                                                "boundary_verified", "pre_execution_tree")}
    blockers = []
    if observation["process_state"] != "completed":
        blockers.append("execution_timeout")
    if not observation["boundary_verified"]:
        blockers.append("post_execution_boundary_changed")
    if value is None:
        return {**result, "profile_sha256": None, "collected_item_count": None,
                "phase_outcome_counts": None, "subtest_outcome_counts": None,
                "blockers": [*blockers, "private_identity_profile_unavailable"]}
    p = private.validate(value, value["sha256"])
    blockers.extend(compare._blockers(p))
    if p["collected_item_count"] == 0:
        blockers.append("no_selected_tests_collected")
    return {**result, "profile_sha256": value["sha256"], "collected_item_count": p["collected_item_count"],
            "phase_outcome_counts": p["phase_outcome_counts"], "subtest_outcome_counts": p["subtest_outcome_counts"],
            "blockers": blockers}


def compare_observations(before, after, paths):
    a, b = _outcome_summary(before), _outcome_summary(after)
    blockers = ["original:" + item for item in a["blockers"]] + ["successor:" + item for item in b["blockers"]]
    result = {"original": a, "successor": b, "shared_item_count": None, "missing_original_item_count": None,
              "additional_successor_item_count": None, "changed_shared_item_count": None,
              "changed_shared_observation_kind_counts": None, "per_selected_file": None}
    if before["profile"] is None or after["profile"] is None:
        return {**result, "comparison_blockers": blockers, "selected_contract_observations_match": False}
    p, q = (private.validate(row["profile"], row["profile"]["sha256"]) for row in (before, after))
    same(p["key_commitment"], q["key_commitment"], "historical comparison key differs")
    same(p["python_version"], q["python_version"], "historical comparison interpreter differs")
    gate.require(all(row["path"] in paths for value in (p, q) for row in value["items"]),
                 "outside selected original contract path")
    x, y = compare._index(p["items"]), compare._index(q["items"])
    shared = set(x) & set(y)
    missing, extra = set(x) - set(y), set(y) - set(x)
    changed, reasons = {}, Counter()
    for token in sorted(shared):
        row = compare._compare_item(x[token], y[token])
        if row is not None:
            changed[token] = row
            reasons.update(row["reasons"])
    if missing:
        blockers.append("original_collected_identity_missing")
    if extra:
        blockers.append("additional_successor_collected_identity")
    if changed:
        blockers.append("shared_identity_outcome_changed")
    per_file = []
    for path in paths:
        left = {token for token, row in x.items() if row["path"] == path}
        right = {token for token, row in y.items() if row["path"] == path}
        per_file.append({"path": path, "original_collected_item_count": len(left),
                         "successor_collected_item_count": len(right),
                         "missing_original_item_count": len(left-right),
                         "additional_successor_item_count": len(right-left),
                         "changed_shared_item_count": len(set(changed) & left & right)})
        if not left:
            blockers.append("selected_file_no_original_items:" + path)
        if not right:
            blockers.append("selected_file_no_successor_items:" + path)
    result.update(shared_item_count=len(shared), missing_original_item_count=len(missing),
                  additional_successor_item_count=len(extra), changed_shared_item_count=len(changed),
                  changed_shared_observation_kind_counts=dict(sorted(reasons.items())), per_selected_file=per_file)
    return {**result, "comparison_blockers": blockers, "selected_contract_observations_match": not blockers}


def run(repository, plan, plan_pin, number, scratch, *, seconds=900, authorized=False):
    gate.require(authorized is True, "explicit trusted disposable regression execution required")
    gate.require(type(seconds) is int and 1 <= seconds <= MAX_SECONDS, "bounded per-side execution timeout required")
    p = check_plan(plan, plan_pin)
    spec = p["spec"]
    git, case, merge, before, after, overlay = _source_scope(repository, spec, number)
    parent = independent._directory(scratch)
    gate.require(not independent._overlaps(parent, Path(git.repository)),
                 "disposable scratch must be outside source repository")
    paths = [row["path"] for row in case["selected_tests"]]
    with tempfile.TemporaryDirectory(prefix="issue160-historical-contract-", dir=parent) as tmp:
        root = Path(tmp)
        a, b = root / "original", root / "successor"
        _clone(git, a, case["original_head"])
        successor = _clone(git, b, merge["commit"])
        _git_write(successor, "restore", "--source=" + case["original_head"], "--staged", "--worktree", "--", "tests_unit")
        verify_worktree(b, merge["commit"], overlay)
        plugins = _plugins(root)
        key = root / "identity.key"
        bundle._write_private(key, secrets.token_bytes(private.KEY_BYTES))
        commitment = private.key_commitment(private.read_private_key(key))
        left, right = root / "left", root / "right"
        left.mkdir(mode=0o700)
        right.mkdir(mode=0o700)
        original = _execute(a, case["original_head"], before, paths, key, commitment, plugins, left, seconds)
        current = _execute(b, merge["commit"], overlay, paths, key, commitment, plugins, right, seconds)
        comparison = compare_observations(original, current, paths)
    result = gate.seal(REPORT, {"plan_sha256": plan_pin, "spec_sha256": p["spec_sha256"], "case": case,
        "successor_merge_identity": merge, "original_complete_tree_sha256": gate._tree_digest(before),
        "successor_complete_tree_sha256": gate._tree_digest(after),
        "historical_test_tree_sha256": gate._tree_digest(_test_tree(before)),
        "successor_overlay_tree_sha256": gate._tree_digest(overlay),
        "historical_test_tree_path_count": len(_test_tree(before)),
        "selected_test_path_count": len(paths), "python_version": "%d.%d" % sys.version_info[:2],
        "comparison": comparison, "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "historical contract report exceeds budget")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--confirm-trusted-disposable-execution", action="store_true")
    for name in ("spec", "spec-sha256", "plan", "plan-sha256", "repository", "scratch"):
        parser.add_argument("--" + name)
    parser.add_argument("--dependency-pr", type=int)
    parser.add_argument("--seconds", type=int, default=900)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private rehearsal authorization required")
        protected = [value for value in (args.spec, args.plan, args.repository) if value is not None]
        target = bundle._target(args.output, *protected)
        if args.action == "freeze":
            gate.require(args.spec and args.spec_sha256 and not args.confirm_trusted_disposable_execution
                         and all(x is None for x in (args.plan, args.plan_sha256, args.repository,
                                                     args.scratch, args.dependency_pr)),
                         "freeze requires only independently retained historical scope")
            result = freeze(gate.read_json(args.spec), args.spec_sha256)
        else:
            gate.require(args.confirm_trusted_disposable_execution and args.plan and args.plan_sha256
                         and args.repository and args.scratch and args.dependency_pr is not None
                         and args.spec is None and args.spec_sha256 is None,
                         "run requires frozen scope and explicit trusted disposable execution")
            result = run(args.repository, gate.read_json(args.plan), args.plan_sha256, args.dependency_pr,
                         args.scratch, seconds=args.seconds, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private historical contract rehearsal unavailable", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
