"""Execute an explicitly selected focused rerun in a trusted local checkout.

This command executes repository Python code. It is not a sandbox and
must only run in a disposable, approved environment with no secrets or
patient data. It never fetches, checks out, installs dependencies, changes
Git refs or replaces original CI evidence. The separately pinned plan
specifies full test file paths, not arbitrary commands or node selectors.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile

from . import issue160_ci_pytest_matrix as tested
from . import issue160_changed_test_rerun_plan as selection
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_pytest_event_junit as events
from . import issue160_retained_pytest_report as junit

SCHEMA = "issue160-local-focused-test-rerun/1"
MAX_TIMEOUT = 3600
MAX_TEST_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_TEST_SOURCE_BYTES = 64 * 1024 * 1024
STATES = ("completed", "timed_out")
FLAGS = tuple(sorted(set(selection.FLAGS) - {"rerun_executed"} | {
    "runner_environment_independently_attested",
    "full_ci_reproduced",
    "sandbox_enforced",
    "original_ci_outcomes_replaced",
}))
LIMITATIONS = (
    "This receipt records a local invocation of explicitly selected test files, not a full CI attempt.",
    "The source checkout and selected regular files are verified before and after the invocation.",
    "Git cleanliness does not establish a trusted interpreter, installed dependencies or absence of ignored files.",
    "Repository test code executes with local user permissions. Environment minimization and timeout are not a sandbox.",
    "An exit status and minimized outcome events are local observations, not independent runner attestation.",
    "Unreported, out-of-selection and skipped outcomes remain distinguishable; test coverage is not established.",
    "The original CI evidence is unchanged; no requirement, review task, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _timeout(value):
    gate.require(type(value) is int and 1 <= value <= MAX_TIMEOUT, "invalid focused rerun timeout")
    return value


def _clean(git):
    raw = git._run("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none")
    gate.require(not raw, "trusted rerun checkout must be clean including untracked files")
    # Git status alone is insufficient if an index entry suppresses
    # worktree inspection. Reject those flags on every tracked path,
    # not just the selected tests: imported code can also be modified.
    raw = git._run("ls-files", "-v", "-z")
    gate.require(not raw or raw.endswith(b"\0"), "truncated Git index roster")
    entries = raw[:-1].split(b"\0") if raw else []
    gate.require(len(entries) <= gate.MAX_PATHS, "Git index roster exceeds limit")
    for entry in entries:
        gate.require(entry.startswith(b"H ") and len(entry) > 2,
                     "rerun checkout has unsupported index flags")


def _regular(root, path, entry):
    # Reject symlink components, even where an altered worktree happens
    # to point at byte-identical content. Check bytes independently of
    # Git index stat caching and skip-worktree / assume-unchanged flags.
    parts = selection._path(path).split("/")
    target = root
    for part in parts[:-1]:
        target = target / part
        gate.require(target.is_dir() and not target.is_symlink(), "test source parent is not an ordinary directory")
    target = target / parts[-1]
    gate.require(not target.is_symlink(), "test source must not be a symlink")
    fd = os.open(str(target), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as handle:
        metadata = os.fstat(handle.fileno())
        gate.require(stat.S_ISREG(metadata.st_mode) and metadata.st_size <= MAX_TEST_SOURCE_BYTES,
                     "bounded ordinary test source required")
        data = handle.read(MAX_TEST_SOURCE_BYTES + 1)
    gate.require(len(data) <= MAX_TEST_SOURCE_BYTES, "test source exceeds byte budget")
    object_id = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
    same(object_id, entry["oid"], "selected working test bytes differ from pinned Git blob")
    if os.name == "posix":
        same(bool(metadata.st_mode & stat.S_IXUSR), entry["mode"] == "100755",
             "selected working test mode differs")
    return {"path": path, "git_entry": entry, "size_bytes": len(data),
            "source_sha256": hashlib.sha256(data).hexdigest()}


def _checkout(repository, plan):
    p = plan["payload"]
    identity = p["identity"]
    root = Path(repository).resolve(strict=True)
    git = gate.Git(root)
    top = Path(os.fsdecode(git._run("rev-parse", "--show-toplevel")).rstrip("\n")).resolve(strict=True)
    same(str(root), str(top), "rerun repository must be the exact checkout root")
    independent.local_merge_identity(root, identity)
    same(git._run("rev-parse", "HEAD").decode("ascii").strip(), identity["checkout_sha"],
         "rerun HEAD differs from pinned CI checkout")
    _clean(git)
    tree = git.tree(identity["checkout_sha"])
    same(gate._tree_digest(tree), p["candidate_tree_sha256"], "rerun complete tree differs")
    sources = []
    total = 0
    for path in p["selected_paths"]:
        entry = tree.get(path)
        gate.require(entry is not None and entry["type"] == "blob" and entry["mode"] in ("100644", "100755"),
                     "selected rerun path is not a regular Git blob")
        source = _regular(root, path, entry)
        total += source["size_bytes"]
        gate.require(total <= MAX_TOTAL_TEST_SOURCE_BYTES, "aggregate selected test source budget exceeded")
        sources.append(source)
    return root, sources


def _environment(scratch):
    # Do not inherit credentials, model API keys, PYTEST_ADDOPTS,
    # PYTHONPATH, Git overrides or arbitrary application variables.
    # Executable search path and platform startup variables are still
    # trusted inputs. The operator must supply an isolated environment.
    allow = ("PATH", "SystemRoot", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "SYSTEMDRIVE")
    env = {key: os.environ[key] for key in allow if key in os.environ}
    home = str(scratch / "home")
    temp = str(scratch / "temp")
    Path(home).mkdir()
    Path(temp).mkdir()
    env.update(HOME=home, USERPROFILE=home, TMPDIR=temp, TEMP=temp, TMP=temp,
               PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", PYTHONUTF8="1")
    return env


def _command(paths, report, root):
    return [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root), "-p", "no:cacheprovider",
            "-p", "tools.issue160_pytest_event_junit",
            "--issue160-event-junit=" + str(report), "--", *paths]


def _execute(command, root, env, timeout):
    with subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          start_new_session=os.name == "posix") as process:
        try:
            return "completed", process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.wait()
            return "timed_out", None


def _summary(raw, paths, status):
    selected = dict.fromkeys(paths, "present")
    parsed = tested._projection(junit.parse(raw, selected), selected)
    kinds = events.inspect_report(raw)
    gate.require(kinds is not None, "canonical local outcome-event report required")
    tested._event_counts(kinds, parsed)
    if status == 0:
        counts = parsed["reported_outcome_counts"]
        gate.require(parsed["reported_case_count"] > 0 and not counts["failed"] and not counts["error"],
                     "successful local exit contradicts reported outcomes")
    return {
        "report_format": events.FORMAT,
        "raw_event_report_sha256": hashlib.sha256(raw).hexdigest(),
        "raw_event_report_size_bytes": len(raw),
        "event_kind_outcome_counts": kinds,
        "summary": parsed,
    }


def run(repository, plan, plan_pin, report, report_pin, *, timeout=300, authorized=False,
        trusted_test_code=False, isolated_environment=False):
    gate.require(authorized is True, "explicit private local rerun authorization required")
    gate.require(trusted_test_code is True and isolated_environment is True,
                 "explicit trusted test code and isolated environment confirmations required")
    timeout = _timeout(timeout)
    selection.verify(plan, plan_pin, report, report_pin, authorized=True)
    root, sources = _checkout(repository, plan)
    paths = plan["payload"]["selected_paths"]
    # Temp base must not live inside the reviewed checkout. Do not write
    # raw event output or temporary home inside repository source.
    base = Path(tempfile.gettempdir()).resolve(strict=True)
    gate.require(base != root and root not in base.parents, "temporary root must be outside checkout")
    with tempfile.TemporaryDirectory(prefix="issue160-rerun-", dir=str(base)) as tmp:
        scratch = Path(tmp)
        event_file = scratch / "events.xml"
        env = _environment(scratch)
        state, status = _execute(_command(paths, event_file, root), root, env, timeout)
        gate.require((state == "completed" and type(status) is int) or
                     (state == "timed_out" and status is None), "invalid local process observation")
        # Recheck source even when the subprocess timed out. A mutation
        # is a hard failure, not a successful rerun observation.
        _, after = _checkout(repository, plan)
        same(sources, after, "selected source changed during rerun")
        observed = None
        if state == "completed" and event_file.exists():
            raw = bundle._read_regular(event_file, junit.MAX_XML_BYTES)
            observed = _summary(raw, paths, status)
        if state == "completed" and status == 0:
            gate.require(observed is not None, "successful local run lacks minimized event evidence")
    gate.require(state in STATES, "unsupported local execution state")
    result = gate.seal(SCHEMA, {
        "identity": plan["payload"]["identity"],
        "candidate_tree_sha256": plan["payload"]["candidate_tree_sha256"],
        "changed_test_report_sha256": report_pin,
        "rerun_plan_sha256": plan_pin,
        "selected_paths": paths,
        "selected_path_count": len(paths),
        "selected_source_commitments": sources,
        "python_version": "%d.%d.%d" % sys.version_info[:3],
        "timeout_seconds": timeout,
        "execution_state": state,
        "process_exit_code": status,
        "local_process_invoked": True,
        "selected_checkout_rechecked_after_invocation": True,
        "event_observation": observed,
        "original_ci_evidence_unchanged": True,
        "raw_event_report_included": False,
        "stdout_stderr_retained": False,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "local rerun receipt exceeds document budget")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("repository", "plan", "plan-sha256", "report", "report-sha256", "output"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--timeout-seconds", type=int, default=300)
    p.add_argument("--confirm-private-custody", action="store_true", required=True)
    p.add_argument("--confirm-trusted-test-code", action="store_true", required=True)
    p.add_argument("--confirm-isolated-environment", action="store_true", required=True)
    a = p.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        value = run(a.repository, gate.read_json(a.plan), a.plan_sha256,
                    gate.read_json(a.report), a.report_sha256,
                    timeout=a.timeout_seconds, authorized=a.confirm_private_custody,
                    trusted_test_code=a.confirm_trusted_test_code,
                    isolated_environment=a.confirm_isolated_environment)
        gate.write_json(target, value)
        print(value["sha256"])
        q = value["payload"]
        return 0 if q["execution_state"] == "completed" and q["process_exit_code"] == 0 else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local focused rerun unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
