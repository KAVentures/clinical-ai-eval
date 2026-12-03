"""Run a bounded, explicitly authorized local serial/partition rehearsal.

Only execute reviewed, trusted source in an approved dedicated checkout.
This is not a sandbox, and does not authorize full CI replacement.
The baseline and each partition execute sequentially using the same
interpreter. All retained observations are private and no upload occurs.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from . import issue160_advisory_test_balance as balance
from . import issue160_advisory_test_observation as observation
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_profile_reconciliation as reconcile
from . import issue160_private_test_comparison as compare
from . import issue160_pytest_event_junit as events
from . import issue160_pytest_private_identity as private
from . import issue160_pytest_timing as timing
from . import issue160_rehearsal_checkout as checkout

SCHEMA = "issue160-local-rehearsal/1"
MANIFEST = "rehearsal.json"
MAX_SECONDS = 12 * 60 * 60
MAX_BYTES = 256 * 1024 * 1024
PROFILE_NAMES = ("timing.json", "identities.json", "events.xml", "reconciliation.json")
FLAGS = (
    "parallel_execution_performed", "measured_parallel_speedup",
    "full_ci_replacement_authorized", "runtime_execution_attested",
    "test_semantics_equivalent", "clinical_qualification_established",
)
LIMITATIONS = (
    "The baseline and advisory partitions execute sequentially in a trusted dedicated local checkout.",
    "Raw tracked bytes, executable modes, index flags, clean status and exact HEAD are checked at execution boundaries.",
    "Boundary checks do not prove source or environment immutability during execution; this is not a sandbox.",
    "The private retained identities are linkable pseudonyms; the operator key is never copied into the workspace.",
    "Each process exit status, timing profile, identity observation and canonical event XML is reconciled.",
    "Matching ordinary test identities and outcomes or subtest outcome totals do not establish equivalent test semantics.",
    "No parallel wall time or speedup is measured, no CI requirement is waived, and no clinical qualification is established.",
    "Timeouts limit subprocess waits; trusted subprocesses can still spawn children or alter the environment. Scratch cleanup is not secure erasure.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _seconds(value):
    gate.require(type(value) is int and 1 <= value <= MAX_SECONDS,
                 "invalid total rehearsal timeout")
    return value


def _output(value, repository, key_path):
    target = bundle._target(value, repository)
    resolved = target.resolve()
    key = Path(key_path).resolve(strict=True)
    gate.require(resolved != key and resolved not in key.parents,
                 "rehearsal output overlaps private key")
    return target.absolute()


def _external_key(repository, path):
    key_path = Path(path).absolute()
    root = Path(repository).resolve(strict=True)
    resolved = key_path.resolve(strict=True)
    gate.require(root != resolved and root not in resolved.parents,
                 "rehearsal key must be outside source checkout")
    return key_path, private.key_commitment(private.read_private_key(key_path))


def _environment(scratch):
    # Preserve the approved operator environment except for implicit
    # pytest/Python injection paths. This is not credential isolation.
    # Trusted tests still have the same user's machine permissions.
    env = {key: value for key, value in os.environ.items()
           if key not in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTHONHOME")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    # Provide an external scratch location for standard tempfile users.
    env.update(TMPDIR=str(scratch), TEMP=str(scratch), TMP=str(scratch))
    return env


def _command(repository, source, key, out, paths):
    gate.require(isinstance(paths, list) and paths, "nonempty approved test selection required")
    if paths != ["tests_unit"]:
        for path in paths:
            gate.require(gate._path(path) == path and path.startswith("tests_unit/")
                         and path.endswith(".py"), "unsupported rehearsal test path")
        same(paths, sorted(set(paths)), "rehearsal test path roster differs")
    return [
        sys.executable, "-B", "-m", "pytest", "-q",
        "--rootdir", str(repository), "-p", "no:cacheprovider",
        "-p", "tools.issue160_pytest_timing",
        "--issue160-timing-profile", str(out / "timing.json"),
        "--issue160-timing-source", source,
        "-p", "tools.issue160_pytest_private_identity",
        "--issue160-identity-profile", str(out / "identities.json"),
        "--issue160-identity-key-file", str(key),
        "--issue160-identity-source", source,
        "-p", "tools.issue160_pytest_event_junit",
        "--issue160-event-junit", str(out / "events.xml"),
        "--", *paths,
    ]


def _run(command, repository, env, seconds):
    # Deliberately discard raw stdout/stderr. Test names, parameters and
    # failure details can contain private information. The retained
    # minimized artifacts and process result are the supported diagnostic.
    with subprocess.Popen(command, cwd=repository, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          start_new_session=os.name == "posix") as process:
        try:
            return "completed", process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.wait()
            return "timeout", None


def _json(raw):
    value = bundle._json(raw)
    same(raw.decode("utf-8"), (gate.canonical(value) + b"\n").decode("utf-8"),
         "noncanonical rehearsal JSON")
    return value


def _read_profiles(root, source, commitment, status, version):
    raw_t = bundle._read_regular(root / "timing.json", timing.MAX_PROFILE_BYTES + 1)
    raw_i = bundle._read_regular(root / "identities.json", gate.MAX_DOC_BYTES + 1)
    raw_e = bundle._read_regular(root / "events.xml", events.MAX_XML_BYTES)
    gate.require(len(raw_t) + len(raw_i) + len(raw_e) <= MAX_BYTES,
                 "rehearsal profiles exceed byte budget")
    t, i = _json(raw_t), _json(raw_i)
    p, q = timing.validate(t, t["sha256"]), private.validate(i, i["sha256"])
    same(p["source_commit_label"], source, "rehearsal timing source differs")
    same(q["source_commit_label"], source, "rehearsal identity source differs")
    same(q["key_commitment"], commitment, "rehearsal identity key differs")
    same(p["python_version"], version, "rehearsal timing environment differs")
    same(q["python_version"], version, "rehearsal identity environment differs")
    same(p["pytest_exit_status"], status, "rehearsal process/timing status differs")
    same(q["pytest_exit_status"], status, "rehearsal process/identity status differs")
    raw_pin = hashlib.sha256(raw_e).hexdigest()
    receipt = reconcile.capture(i, i["sha256"], t, t["sha256"], raw_e, raw_pin, authorized=True)
    return t, i, receipt, raw_e


def _member(root, name, maximum):
    path = root / name
    gate.require(path.parent.is_dir() and not path.parent.is_symlink(),
                 "invalid rehearsal member directory")
    raw = bundle._read_regular(path, maximum)
    return {"path": name, "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _budget(root, allowed):
    gate.require(len(allowed) == len(set(allowed)), "duplicate rehearsal member name")
    total = 0
    rows = []
    for name in sorted(allowed):
        entry = _member(root, name, gate.MAX_DOC_BYTES + 1)
        total += entry["size_bytes"]
        gate.require(total <= MAX_BYTES, "rehearsal workspace exceeds aggregate byte budget")
        rows.append(entry)
    return rows


def _run_one(repository, source, before, key, commitment, root, label, paths,
             env, remaining, *, runner=None, max_retained_bytes=None):
    runner = _run if runner is None else runner
    same(checkout.verify(repository, source), before, "rehearsal source boundary differs")
    same(private.key_commitment(private.read_private_key(key)), commitment,
         "rehearsal key changed before execution")
    seconds = remaining()
    if seconds <= 0:
        return {"label": label, "state": "not_started_timeout", "exit_status": None,
                "profiles_reconciled": False}, None
    # Never retain unchecked subprocess outputs or pytest temporary
    # fixture files in the published evidence directory. Stage each run
    # in an external private temporary directory and copy only validated
    # canonical artifacts. Scratch cleanup is not secure erasure.
    with tempfile.TemporaryDirectory(prefix="issue160-run-", dir=env["TMPDIR"]) as temporary:
        stage = Path(temporary)
        state, status = runner(_command(repository, source, key, stage, paths), repository, env, seconds)
        same(checkout.verify(repository, source), before, "rehearsal source changed during execution")
        same(private.key_commitment(private.read_private_key(key)), commitment,
             "rehearsal key changed during execution")
        if state == "timeout":
            return {"label": label, "state": state, "exit_status": None,
                    "profiles_reconciled": False}, None
        try:
            t, i, receipt, raw_e = _read_profiles(stage, source, commitment, status,
                                                   "%d.%d" % sys.version_info[:2])
        except (OSError, ValueError, TypeError, KeyError, RuntimeError):
            return {"label": label, "state": "profiles_unavailable", "exit_status": status,
                    "profiles_reconciled": False}, None
        if max_retained_bytes is not None:
            total = len(raw_e) + sum(len(gate.canonical(value)) + 1 for value in (t, i, receipt))
            gate.require(total <= max_retained_bytes, "rehearsal retained run exceeds allocated byte budget")
        out = root / label
        out.mkdir(mode=0o700)
        gate.write_json(out / "timing.json", t)
        gate.write_json(out / "identities.json", i)
        bundle._write_private(out / "events.xml", raw_e)
        gate.write_json(out / "reconciliation.json", receipt)
        members = [label + "/" + name for name in PROFILE_NAMES]
        _budget(root, members)
    matched = receipt["payload"]["observed_profile_counts_reconcile"]
    return {
        "label": label, "state": "completed", "exit_status": status,
        "profiles_reconciled": matched,
        "timing_sha256": t["sha256"], "identity_sha256": i["sha256"],
        "reconciliation_sha256": receipt["sha256"],
    }, (t, i, receipt)


def capture(repository, source_commit, key_path, directory, shard_count, timeout_seconds,
            *, authorized=False):
    gate.require(authorized is True, "explicit trusted local test execution authorization required")
    count, seconds = balance._shard_count(shard_count), _seconds(timeout_seconds)
    repository = Path(repository).resolve(strict=True)
    source = timing._source(source_commit)
    gate.require(source is not None, "exact rehearsal source required")
    key, commitment = _external_key(repository, key_path)
    root = _output(directory, repository, key)
    before = checkout.verify(repository, source)
    root.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="issue160-scratch-", dir=str(root.parent)) as scratch:
        return _capture_in_workspace(repository, source, key, commitment, root, count, seconds,
                                     before, _environment(Path(scratch)))


def _capture_in_workspace(repository, source, key, commitment, root, count, seconds, before, env):
    deadline = time.monotonic() + seconds

    def remaining():
        return deadline - time.monotonic()

    # Publish a manifest for bounded observed results, including explicit
    # unavailable or unsuccessful runs. Unverified temporary files are
    # not retained in the evidence directory.
    baseline_row, baseline = _run_one(repository, source, before, key, commitment, root,
                                      "baseline", ["tests_unit"], env, remaining)
    rows = [baseline_row]
    names = []
    plan = timing_result = identity_result = None
    planning_state = "baseline_profiles_unavailable" if baseline is None else "baseline_not_reconciled"
    if baseline is not None:
        names.extend("baseline/" + name for name in PROFILE_NAMES)
    if baseline is not None and baseline_row["profiles_reconciled"]:
        t, i, _ = baseline
        # Too many requested partitions is an explicit planning refusal,
        # rather than an incomplete workspace with no manifest.
        if count > len(t["payload"]["files"]):
            planning_state = "partition_count_exceeds_observed_files"
        else:
            plan = balance.capture(repository, source, t, t["sha256"], count, authorized=True)
            planning_state = "planned"
    if plan is not None:
        t, i, _ = baseline
        gate.write_json(root / "plan.json", plan)
        names.append("plan.json")
        timed, identities = [], []
        for group in plan["payload"]["partitions"]:
            index = group["shard"]
            label = "partition-%02d" % index
            row, values = _run_one(repository, source, before, key, commitment, root,
                                   label, group["paths"], env, remaining)
            rows.append(row)
            if values is not None:
                st, si, _ = values
                timed.append((index, st, st["sha256"]))
                identities.append((index, si, si["sha256"]))
                names.extend(label + "/" + name for name in PROFILE_NAMES)
            _budget(root, names)
            if row["state"] in ("timeout", "not_started_timeout"):
                break
        timing_result = observation.capture(repository, source, t, t["sha256"], count,
                                            plan, plan["sha256"], timed, authorized=True)
        identity_result = compare.capture(repository, source, t, t["sha256"], count,
                                          plan, plan["sha256"], i, i["sha256"], identities,
                                          authorized=True)
        gate.write_json(root / "timing-observation.json", timing_result)
        gate.write_json(root / "identity-comparison.json", identity_result)
        names.extend(("timing-observation.json", "identity-comparison.json"))
    all_match = (
        timing_result is not None and identity_result is not None
        and len(rows) == count + 1 and all(row["profiles_reconciled"] for row in rows)
        and timing_result["payload"]["all_observed_file_and_phase_denominators_match"]
        and identity_result["payload"]["all_observed_item_and_phase_comparisons_match"]
    )
    same(checkout.verify(repository, source), before, "rehearsal final source boundary differs")
    result = gate.seal(SCHEMA, {
        "checkout": before, "python_version": "%d.%d" % sys.version_info[:2],
        "key_commitment": commitment, "requested_partition_count": count,
        "requested_process_timeout_seconds": seconds,
        "plugin_autoload_disabled": True, "runs": rows, "planning_state": planning_state,
        "plan_sha256": None if plan is None else plan["sha256"],
        "timing_observation_sha256": None if timing_result is None else timing_result["sha256"],
        "identity_comparison_sha256": None if identity_result is None else identity_result["sha256"],
        "all_observed_rehearsal_profiles_match": bool(all_match),
        "members": _budget(root, names),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "rehearsal manifest exceeds budget")
    gate.require(sum(row["size_bytes"] for row in result["payload"]["members"]) +
                 len(gate.canonical(result)) + 1 <= MAX_BYTES, "rehearsal manifest exceeds aggregate budget")
    gate.write_json(root / MANIFEST, result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("repository", "source-commit", "key-file", "directory"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--shards", required=True, type=int)
    parser.add_argument("--timeout-seconds", required=True, type=int)
    parser.add_argument("--confirm-trusted-local-test-execution", required=True, action="store_true")
    a = parser.parse_args(argv)
    try:
        result = capture(a.repository, a.source_commit, a.key_file, a.directory, a.shards,
                         a.timeout_seconds, authorized=a.confirm_trusted_local_test_execution)
        print(result["sha256"])
        return 0 if result["payload"]["all_observed_rehearsal_profiles_match"] else 2
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local rehearsal unavailable; no CI equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
