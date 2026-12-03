"""Offline release evidence for issue 160, bound to one PR merge checkout.

This tool does not contact GitHub, execute the candidate, authenticate exported
API responses, verify every installed file, or approve merge or clinical use.
An independent operator must retain the plan and obtain the API exports and
artifact archive from trusted sources. A hash is not an identity signature.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import zipfile

if __package__:
    from . import issue160_integration_gate as gate
    from . import issue160_installed_acceptance as acceptance
else:
    import issue160_integration_gate as gate
    import issue160_installed_acceptance as acceptance

PLAN = "issue160-ci-evidence-plan/1"
MANIFEST = "issue160-ci-receipt-custody/1"
REPORT = "issue160-ci-evidence-report/1"
WORKFLOW = ".github/workflows/ci.yml"
MAX_ENTRY = 2 * 1024 * 1024
MAX_ARCHIVE = (len(acceptance.STAGES) + 2) * (MAX_ENTRY + 1024)
MAX_EXPANDED = (len(acceptance.STAGES) + 2) * MAX_ENTRY
MAX_RECORDS = 100
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
REQUIRED_STEPS = {
    "test (3.9)": ("Run the full self-test suite",),
    "test (3.11)": ("Run the full self-test suite",),
    "test (3.12)": ("Run the full self-test suite",),
    "capabilities": ("Check capability registry and integration",),
    "fixtures": ("Check README generated fixtures are current",),
    "smoke": ("Documented CLI stages", "Documented self-service path, end to end over local HTTP (no network, no keys)",
              "Self-service path (no source edits)"),
    "wheel": ("Build wheel", "Install into a clean environment and run the CLI outside the checkout",
              "Documented self-service path from the installed wheel (no network, no keys)",
              "Four-module experimental research release acceptance from installed wheel",
              "Combined installed institutional and federation acceptance",
              "Retain installed acceptance receipt", "Upload installed acceptance evidence"),
}
STATES = ("queued", "in_progress", "completed", "requested", "waiting", "pending")
CONCLUSIONS = ("success", "failure", "cancelled", "skipped", "timed_out",
               "action_required", "neutral", "stale", "startup_failure")
AUTHORITY = {
    "github_export_authenticity_established": False,
    "runner_identity_independently_attested": False,
    "workflow_semantics_independently_reviewed": False,
    "installed_files_authenticity_established": False,
    "full_repository_ci_independently_reproduced": False,
    "clinical_validation": False,
    "production_approved": False,
    "merge_authorized": False,
    "deployment_authorized": False,
}


def _id(value):
    gate.require(type(value) is int and 0 < value < 2**63, "positive numeric identifier required")
    return value


def _oid(value):
    return gate._oid(value, "sha1")


def _repo(value):
    gate.require(isinstance(value, str) and len(value) <= 200 and REPOSITORY.fullmatch(value),
                 "repository owner/name required")
    gate.require(all(x not in (".", "..") for x in value.split("/")), "invalid repository name")
    return value


def _object(value):
    gate.require(isinstance(value, dict), "JSON object required")
    return value


def _array(value, maximum=MAX_RECORDS):
    gate.require(isinstance(value, list) and len(value) <= maximum, "bounded JSON array required")
    return value


def _same(actual, expected, message):
    gate.require(gate.canonical(actual) == gate.canonical(expected), message)


def _identity_fields(value):
    gate.fields(value, ("repository", "repository_id", "pr_number", "head_sha", "base_sha",
                        "checkout_sha", "checkout_tree_sha", "run_id", "run_attempt"))
    _repo(value["repository"])
    for k in ("repository_id", "pr_number", "run_id", "run_attempt"):
        _id(value[k])
    for k in ("head_sha", "base_sha", "checkout_sha", "checkout_tree_sha"):
        _oid(value[k])
    gate.require(len({value["head_sha"], value["base_sha"], value["checkout_sha"]}) == 3,
                 "distinct base, head and synthetic merge required")
    return dict(value)


def pin_plan(plan):
    gate.fields(plan, ("schema", "identity", "workflow_id"))
    gate.require(plan["schema"] == PLAN, "wrong CI plan schema")
    _identity_fields(plan["identity"])
    _id(plan["workflow_id"])
    return gate.digest(plan)


def _pinned(plan, expected):
    gate.require(pin_plan(plan) == gate._digest(expected), "independent CI plan pin differs")
    return plan["identity"]


def artifact_name(identity):
    return "issue160-installed-" + str(identity["run_id"]) + "-" + str(identity["run_attempt"])


def _report_payload(report, identity):
    _object(report)
    payload = acceptance.validate(report, report.get("sha256"))
    gate.require(payload["source_commit"] == identity["checkout_sha"],
                 "installed acceptance source differs from checkout")
    return payload


def _receipt_inventory(payload, receipts):
    receipts = _object(receipts)
    passed = {row["stage"]: row["receipt_sha256"] for row in payload["stages"]
              if row["state"] == "passed"}
    gate.require(set(receipts) == set(passed), "exact passing native receipt roster required")
    inventory = []
    for stage in acceptance.STAGES:
        if stage not in passed:
            continue
        actual = acceptance.receipt_digest(stage, receipts[stage])
        _same(actual, passed[stage], "original native stage receipt digest differs")
        inventory.append({"stage": stage, "receipt_sha256": actual})
    return inventory


def read_receipt_directory(directory, report, identity):
    """Read only the exact passing-stage files, using the native bounded reader."""
    payload = _report_payload(report, identity)
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private receipt directory required")
    passed = {row["stage"] + ".json": row["stage"] for row in payload["stages"]
              if row["state"] == "passed"}
    actual = set()
    for path in root.iterdir():
        gate.require(path.name in passed and path.name not in actual,
                     "unexpected retained receipt directory member")
        actual.add(path.name)
    gate.require(actual == set(passed), "exact retained receipt directory roster required")
    return {stage: acceptance._read(root / name) for name, stage in passed.items()}


def make_manifest(identity, report, receipts):
    identity = _identity_fields(identity)
    payload = _report_payload(report, identity)
    inventory = _receipt_inventory(payload, receipts)
    return gate.seal(MANIFEST, {
        "identity": identity,
        "artifact_name": artifact_name(identity),
        "report_sha256": report["sha256"],
        "release_id": payload["release_id"],
        "all_synthetic_stages_passed": payload["all_synthetic_stages_passed"],
        "native_receipts": inventory,
        "runner_job": "wheel",
        "runner_identity_independently_attested": False,
        "clinical_validation": False,
    })


def _git_headers(repository, checkout):
    # Read the object directly: shallow checkout need not contain the parents.
    git = gate.Git(repository)
    _same(git.object_format, "sha1", "GitHub checkout requires SHA-1 object format")
    actual = git._run("rev-parse", "HEAD").decode("ascii").strip()
    _same(actual, checkout, "runner checkout differs from GITHUB_SHA")
    raw = git._run("cat-file", "commit", git.commit(checkout))
    headers = raw.split(b"\n\n", 1)[0].split(b"\n")
    trees = [x[5:].decode("ascii") for x in headers if x.startswith(b"tree ")]
    parents = [x[7:].decode("ascii") for x in headers if x.startswith(b"parent ")]
    gate.require(len(trees) == 1 and len(parents) == 2, "two-parent PR merge commit required")
    return _oid(trees[0]), [_oid(x) for x in parents]


def capture_identity(repository, environ, event, *, runner_job="wheel"):
    """Bind a runner receipt to its actual checked-out PR merge object.

    The default preserves the installed-wheel evidence contract. A
    separate explicit test-job caller may reuse the same PR identity
    checks; it cannot change the event, parent or checkout binding.
    """
    gate.require(runner_job in ("wheel", "test"), "unsupported PR receipt runner job")
    gate.require(environ.get("GITHUB_EVENT_NAME") == "pull_request" and
                 environ.get("GITHUB_JOB") == runner_job, "PR " + runner_job + " runner required")
    event = _object(event)
    pr = _object(event.get("pull_request"))
    head = _object(pr.get("head"))
    base = _object(pr.get("base"))
    repo = _object(event.get("repository"))
    try:
        run_id = int(environ["GITHUB_RUN_ID"])
        attempt = int(environ["GITHUB_RUN_ATTEMPT"])
        repo_id = int(environ["GITHUB_REPOSITORY_ID"])
    except (ValueError, KeyError) as exc:
        raise gate.GateError("runner identifiers missing") from exc
    identity = {
        "repository": _repo(environ.get("GITHUB_REPOSITORY")),
        "repository_id": _id(repo_id), "pr_number": _id(pr.get("number")),
        "head_sha": _oid(head.get("sha")), "base_sha": _oid(base.get("sha")),
        "checkout_sha": _oid(environ.get("GITHUB_SHA")),
        "run_id": _id(run_id), "run_attempt": _id(attempt),
    }
    _same(repo.get("id"), repo_id, "runner repository ID differs")
    _same(repo.get("full_name"), identity["repository"], "runner repository name differs")
    _same(_object(base.get("repo")).get("id"), repo_id, "PR base repository differs")
    _same(base.get("ref"), "main", "PR must target main")
    _same(event.get("number"), identity["pr_number"], "PR event number differs")
    tree, parents = _git_headers(repository, identity["checkout_sha"])
    _same(parents[0], identity["base_sha"], "PR merge base parent differs from event base; refresh the PR against main")
    _same(parents[1], identity["head_sha"], "PR merge head parent differs from event head")
    identity["checkout_tree_sha"] = tree
    return _identity_fields(identity)


def _status(record):
    state, conclusion = record.get("status"), record.get("conclusion")
    gate.require(state in STATES, "unsupported CI execution state")
    if state == "completed":
        gate.require(conclusion in CONCLUSIONS, "terminal CI conclusion required")
    else:
        gate.require(conclusion is None, "unfinished CI cannot claim a conclusion")
    return state, conclusion


def _check_run(run, identity, workflow_id):
    run = _object(run)
    repo = _object(run.get("repository"))
    for actual, expected in (
        (run.get("id"), identity["run_id"]),
        (run.get("run_attempt"), identity["run_attempt"]),
        (run.get("workflow_id"), workflow_id),
        (run.get("head_sha"), identity["head_sha"]),
        (repo.get("id"), identity["repository_id"]),
        (repo.get("full_name"), identity["repository"]),
        (run.get("path"), WORKFLOW),
        (run.get("event"), "pull_request"),
    ):
        _same(actual, expected, "workflow run identity differs")
    prs = _array(run.get("pull_requests"))
    # Missing associations are not inferred from a branch name or title.
    gate.require(len(prs) == 1, "one exact PR association required")
    pr = _object(prs[0])
    head, base = (_object(pr.get(k)) for k in ("head", "base"))
    for actual, expected in (
        (pr.get("number"), identity["pr_number"]),
        (head.get("sha"), identity["head_sha"]),
        (base.get("sha"), identity["base_sha"]),
        (base.get("ref"), "main"),
        (_object(base.get("repo")).get("id"), identity["repository_id"]),
    ):
        _same(actual, expected, "workflow PR association differs")
    state, conclusion = _status(run)
    return {"status": state, "conclusion": conclusion}


def _records(doc, key):
    """Require a complete single page. Never silently accept truncation."""
    doc = _object(doc)
    rows = _array(doc.get(key))
    _same(doc.get("total_count"), len(rows), "incomplete paginated CI export")
    seen = set()
    for row in rows:
        number = _id(_object(row).get("id"))
        gate.require(number not in seen, "duplicate CI record ID")
        seen.add(number)
    return rows


def _job_steps(job, name):
    steps = _array(job.get("steps"))
    numbers, by_name = set(), {}
    for step in steps:
        step = _object(step)
        n = _id(step.get("number"))
        title = step.get("name")
        gate.require(n not in numbers and isinstance(title, str) and 0 < len(title) <= 500,
                     "invalid or duplicate CI step number")
        numbers.add(n)
        state, conclusion = _status(step)
        by_name.setdefault(title, []).append((n, state, conclusion))
    result = []
    observed_numbers = []
    for title in REQUIRED_STEPS[name]:
        matches = by_name.get(title, [])
        gate.require(len(matches) <= 1, "duplicate required CI step")
        number, state, conclusion = matches[0] if matches else (None, "not_observed", None)
        if number is not None:
            observed_numbers.append(number)
        result.append({"name": title, "number": number, "status": state, "conclusion": conclusion})
    gate.require(observed_numbers == sorted(observed_numbers), "required CI step order differs")
    bad = sum(state != "completed" or conclusion not in ("success", "skipped")
              for rows in by_name.values() for _, state, conclusion in rows)
    return result, bad


def _jobs(doc, identity):
    result = {}
    for job in _records(doc, "jobs"):
        name = job.get("name")
        gate.require(isinstance(name, str) and name in REQUIRED_STEPS and name not in result,
                     "unexpected or duplicate CI job")
        _same(job.get("run_id"), identity["run_id"], "job belongs to another run")
        _same(job.get("run_attempt"), identity["run_attempt"], "job belongs to another attempt")
        _same(job.get("head_sha"), identity["head_sha"], "job belongs to another PR head")
        status, conclusion = _status(job)
        steps, adverse = _job_steps(job, name)
        passed = (status == "completed" and conclusion == "success" and adverse == 0 and
                  all(x["status"] == "completed" and x["conclusion"] == "success" for x in steps))
        result[name] = {"name": name, "job_id": job["id"], "status": status, "conclusion": conclusion,
                        "required_steps": steps, "adverse_step_count": adverse,
                        "required_success_observed": passed}
    return [result.get(name, {"name": name, "job_id": None, "status": "not_observed", "conclusion": None,
        "required_steps": [{"name": s, "number": None, "status": "not_observed", "conclusion": None}
                           for s in REQUIRED_STEPS[name]], "adverse_step_count": None,
        "required_success_observed": False}) for name in sorted(REQUIRED_STEPS)]


def _artifact(doc, identity):
    candidates = [row for row in _records(doc, "artifacts") if row.get("name") == artifact_name(identity)]
    gate.require(len(candidates) <= 1, "duplicate installed acceptance artifact")
    if not candidates:
        return None
    item = candidates[0]
    _same(item.get("expired"), False, "artifact expired or expiration unknown")
    linked = _object(item.get("workflow_run"))
    for actual, expected in (
        (linked.get("id"), identity["run_id"]),
        (linked.get("repository_id"), identity["repository_id"]),
        (linked.get("head_sha"), identity["head_sha"]),
    ):
        _same(actual, expected, "artifact workflow identity differs")
    checksum = item.get("digest")
    gate.require(isinstance(checksum, str) and checksum.startswith("sha256:"),
                 "provider archive digest required")
    return {"artifact_id": item["id"], "name": item["name"],
            "archive_sha256": gate._digest(checksum[7:])}


def _read_archive(raw, expected):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ARCHIVE, "bounded artifact archive required")
    gate.require(hashlib.sha256(raw).hexdigest() == expected, "artifact archive digest differs")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            names = {x.filename for x in entries}
            required = {"manifest.json", "report.json"}
            allowed = required | {"receipts/" + stage + ".json" for stage in acceptance.STAGES}
            gate.require(2 <= len(entries) <= len(allowed) and len(names) == len(entries) and
                         required <= names <= allowed, "bounded receipt archive roster required")
            gate.require(sum(x.file_size for x in entries) <= MAX_EXPANDED, "expanded archive exceeds limit")
            docs, receipts = {}, {}
            for entry in entries:
                mode = entry.external_attr >> 16
                gate.require(entry.orig_filename == entry.filename and not entry.is_dir() and
                             not (entry.flag_bits & 1) and
                             stat.S_IFMT(mode) in (0, stat.S_IFREG) and
                             entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
                             0 < entry.file_size <= MAX_ENTRY, "unsupported receipt archive member")
                with archive.open(entry) as handle:
                    data = handle.read(MAX_ENTRY + 1)
                gate.require(len(data) == entry.file_size and len(data) <= MAX_ENTRY,
                             "receipt archive member length differs")
                if entry.filename in required:
                    docs[entry.filename] = json.loads(data.decode("utf-8"), object_pairs_hook=gate._unique,
                                                      parse_constant=gate._constant)
                else:
                    stage = entry.filename[len("receipts/"):-len(".json")]
                    receipts[stage] = data
            return docs, receipts
    except (OSError, ValueError, UnicodeError, RuntimeError, EOFError, RecursionError, zipfile.BadZipFile) as exc:
        raise gate.GateError("invalid receipt archive") from exc


def _archive_bytes(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        gate.require(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_ARCHIVE,
                     "regular bounded receipt archive required")
        data = handle.read(MAX_ARCHIVE + 1)
    gate.require(len(data) <= MAX_ARCHIVE, "receipt archive too large")
    return data


def assess(plan, plan_pin, run, jobs, artifacts, raw=None):
    """Reconcile complete attempt metadata and the exact installed receipt."""
    identity = _pinned(plan, plan_pin)
    execution = _check_run(run, identity, plan["workflow_id"])
    rows = _jobs(jobs, identity)
    artifact = _artifact(artifacts, identity)
    installed = None
    gate.require(raw is None or artifact is not None, "archive has no matching provider artifact")
    if artifact is not None and raw is not None:
        docs, receipts = _read_archive(raw, artifact["archive_sha256"])
        report = docs["report.json"]
        expected = make_manifest(identity, report, receipts)
        _same(docs["manifest.json"], expected, "installed custody manifest differs")
        payload = _report_payload(report, identity)
        installed = {"manifest_sha256": expected["sha256"], "report_sha256": report["sha256"],
                     "release_id": payload["release_id"],
                     "all_synthetic_stages_passed": payload["all_synthetic_stages_passed"],
                     "stages": payload["stages"],
                     "native_receipts_revalidated": expected["payload"]["native_receipts"]}
    blockers = []
    if execution != {"status": "completed", "conclusion": "success"}:
        blockers.append("workflow_success_not_observed")
    blockers.extend("required_job_success_not_observed:" + row["name"] for row in rows
                    if not row["required_success_observed"])
    if artifact is None:
        blockers.append("installed_receipt_artifact_not_observed")
    elif installed is None:
        blockers.append("installed_receipt_archive_not_supplied")
    elif not installed["all_synthetic_stages_passed"]:
        blockers.append("installed_synthetic_stage_failure")
    return gate.seal(REPORT, {
        "plan_sha256": plan_pin, "identity": identity, "workflow_id": plan["workflow_id"],
        "input_sha256": {"run": gate.digest(run), "jobs": gate.digest(jobs),
                         "artifacts": gate.digest(artifacts),
                         "archive": hashlib.sha256(raw).hexdigest() if raw is not None else None},
        "workflow": execution, "jobs": rows, "artifact": artifact, "installed": installed,
        "blockers": blockers, "required_success_evidence_observed": not blockers, **AUTHORITY,
    })


def verify(report, report_pin, plan, plan_pin, run, jobs, artifacts, raw=None):
    gate.open_envelope(report, REPORT, report_pin)
    replayed = assess(plan, plan_pin, run, jobs, artifacts, raw)
    _same(report, replayed, "CI evidence report differs from replay")
    return replayed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    capture = commands.add_parser("capture")
    capture.add_argument("--repository", default=".")
    capture.add_argument("--report", required=True)
    capture.add_argument("--receipt-directory", required=True)
    capture.add_argument("--output", required=True)
    pin = commands.add_parser("pin-plan")
    pin.add_argument("--plan", required=True)
    for action in ("assess", "verify"):
        command = commands.add_parser(action)
        for key in ("plan", "plan-sha256", "run", "jobs", "artifacts", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--archive")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "capture":
            event = gate.read_json(os.environ["GITHUB_EVENT_PATH"])
            identity = capture_identity(args.repository, os.environ, event)
            report = gate.read_json(args.report)
            receipts = read_receipt_directory(args.receipt_directory, report, identity)
            manifest = make_manifest(identity, report, receipts)
            gate.write_json(args.output, manifest)
            print(manifest["sha256"])
            return 0
        plan = gate.read_json(args.plan)
        if args.action == "pin-plan":
            print(pin_plan(plan))
            return 0
        inputs = (plan, args.plan_sha256, gate.read_json(args.run), gate.read_json(args.jobs),
                  gate.read_json(args.artifacts), _archive_bytes(args.archive) if args.archive else None)
        result = (verify(gate.read_json(args.report), args.report_sha256, *inputs)
                  if args.action == "verify" else assess(*inputs))
        gate.write_json(args.output, result)
        print(result["sha256"])
        return 0 if result["payload"]["required_success_evidence_observed"] else 3
    except gate.GateError as exc:
        # Only fixed validation diagnostics, never the event or receipt contents.
        if args.action == "capture":
            known = (
                "PR merge base parent differs from event base; refresh the PR against main",
                "PR merge head parent differs from event head",
                "PR wheel runner required", "runner identifiers missing",
                "runner repository ID differs", "runner repository name differs",
                "PR base repository differs", "PR must target main", "PR event number differs",
                "runner checkout differs from GITHUB_SHA", "two-parent PR merge commit required",
                "pinned Git object unavailable", "installed acceptance source differs from checkout",
                "unexpected retained receipt directory member", "exact retained receipt directory roster required",
                "original native stage receipt digest differs", "new output file required",
            )
            reason = str(exc) if str(exc) in known else "validation rejected input"
            print("CI evidence capture failed: " + reason, file=sys.stderr)
        print("CI evidence unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError):
        print("CI evidence unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
