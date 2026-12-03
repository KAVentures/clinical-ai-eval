"""Bind the clean-wheel citation rehearsal to the canonical PR CI identity.

This companion uses the existing issue160_ci_evidence plan, run identity,
job validation, and source checkout binding. Its separate artifact is
supplementary: older installed acceptance evidence is not replaced.
It validates exported metadata and exact archive bytes, not GitHub
authenticity, actual execution independently, or clinical qualification.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import zipfile

from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate
from . import issue160_citation_wheel_acceptance as acceptance

MANIFEST = "issue160-citation-ci-custody/1"
PLAN = "issue160-citation-ci-evidence-plan/1"
REPORT = "issue160-citation-ci-evidence/1"
STEPS = (
    "Clean installed citation workflow acceptance",
    "Retain citation acceptance evidence",
    "Upload citation acceptance evidence",
)
MAX_ENTRY = 512 * 1024
MAX_ARCHIVE = 2 * (MAX_ENTRY + 1024)
AUTHORITY = {
    **ci.AUTHORITY,
    "installed_file_authenticity_verified": False,
    "source_checkout_independently_reviewed": False,
    "synthetic_execution_independently_replayed": False,
    "actual_hospital_acceptance": False,
    "full_repository_ci_independently_replayed": False,
    "deployment_authorized": False,
}


def artifact_name(identity):
    identity = ci._identity_fields(identity)
    return "issue160-citation-" + str(identity["run_id"]) + "-" + str(identity["run_attempt"])


def pin_plan(plan):
    gate.fields(plan, ("schema", "ci_plan", "core_release_id", "signing_release_id"))
    gate.require(plan["schema"] == PLAN, "incorrect citation CI plan schema")
    ci.pin_plan(plan["ci_plan"])
    gate._digest(plan["core_release_id"])
    gate._digest(plan["signing_release_id"])
    gate.require(plan["core_release_id"] != plan["signing_release_id"], "distinct approved release IDs required")
    return gate.digest(plan)


def _pinned(plan, pin):
    gate.require(pin_plan(plan) == gate._digest(pin), "independent citation CI plan pin differs")
    return plan["ci_plan"]["identity"]


def make_manifest(identity, report):
    identity = ci._identity_fields(identity)
    payload = acceptance.validate(report, report["sha256"])
    gate.require(payload["source_commit"] == identity["checkout_sha"],
                 "citation receipt source differs from checkout")
    return gate.seal(MANIFEST, {
        "identity": identity,
        "artifact_name": artifact_name(identity),
        "report_sha256": report["sha256"],
        "release_id": payload["release_id"],
        "runner_job": "wheel",
        "all_synthetic_stages_passed": payload["all_synthetic_stages_passed"],
        "runner_identity_independently_attested": False,
        "clinical_validation": False,
    })


def _step_records(jobs, identity):
    # Reuse canonical complete job and identity validation first. This
    # accepts older jobs with no citation steps as incomplete evidence,
    # never as a successful citation acceptance.
    all_jobs = ci._jobs(jobs, identity)
    wheel = next(row for row in all_jobs if row["name"] == "wheel")
    raw = next((row for row in ci._records(jobs, "jobs") if row["name"] == "wheel"), None)
    if raw is None:
        return all_jobs, [{"name": title, "number": None, "status": "not_observed", "conclusion": None}
                          for title in STEPS]
    observed = {}
    for step in raw["steps"]:
        title = step["name"]
        if title not in STEPS:
            continue
        gate.require(title not in observed, "duplicate citation CI step")
        state, conclusion = ci._status(step)
        observed[title] = {"name": title, "number": ci._id(step["number"]),
                           "status": state, "conclusion": conclusion}
    numbers = [observed[name]["number"] for name in STEPS if name in observed]
    gate.require(numbers == sorted(numbers), "citation CI step order differs")
    original_numbers = [step["number"] for step in wheel["required_steps"] if step["number"] is not None]
    gate.require(not numbers or not original_numbers or min(numbers) > max(original_numbers),
                 "citation acceptance must follow original installed acceptance steps")
    return all_jobs, [observed.get(name, {"name": name, "number": None,
                                          "status": "not_observed", "conclusion": None}) for name in STEPS]


def _artifact(artifacts, identity):
    rows = [row for row in ci._records(artifacts, "artifacts") if row.get("name") == artifact_name(identity)]
    gate.require(len(rows) <= 1, "duplicate citation acceptance artifact")
    if not rows:
        return None
    row = rows[0]
    ci._same(row.get("expired"), False, "citation artifact expired or expiration unknown")
    linked = ci._object(row.get("workflow_run"))
    for name in ("id", "repository_id", "head_sha"):
        expected = identity["run_id" if name == "id" else name]
        ci._same(linked.get(name), expected, "citation artifact run identity differs")
    checksum = row.get("digest")
    gate.require(isinstance(checksum, str) and checksum.startswith("sha256:"),
                 "citation provider archive digest required")
    return {"artifact_id": ci._id(row["id"]), "name": row["name"],
            "archive_sha256": gate._digest(checksum[7:])}


def _archive(raw, expected):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ARCHIVE,
                 "bounded citation artifact archive required")
    gate.require(hashlib.sha256(raw).hexdigest() == gate._digest(expected),
                 "citation artifact archive digest differs")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            gate.require(len(entries) == 2 and {entry.filename for entry in entries} == {"manifest.json", "report.json"},
                         "exact citation archive roster required")
            docs = {}
            for entry in entries:
                gate.require(entry.orig_filename == entry.filename and not entry.is_dir() and
                             not (entry.flag_bits & 1) and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG) and
                             entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
                             0 < entry.file_size <= MAX_ENTRY, "unsupported citation archive member")
                with archive.open(entry) as handle:
                    data = handle.read(MAX_ENTRY + 1)
                gate.require(len(data) == entry.file_size, "citation archive member length differs")
                docs[entry.filename] = json.loads(data.decode("utf-8"), object_pairs_hook=gate._unique,
                                                  parse_constant=gate._constant)
            return docs
    except (OSError, ValueError, UnicodeError, RuntimeError, EOFError, RecursionError, zipfile.BadZipFile) as exc:
        raise gate.GateError("invalid citation receipt archive") from exc


def archive_bytes(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        gate.require(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_ARCHIVE,
                     "regular bounded citation archive required")
        data = handle.read(MAX_ARCHIVE + 1)
    gate.require(len(data) <= MAX_ARCHIVE, "citation archive too large")
    return data


def assess(plan, plan_pin, run, jobs, artifacts, original_archive=None, citation_archive=None):
    """Observe the original and citation evidence for exactly one CI attempt."""
    identity = _pinned(plan, plan_pin)
    old_plan = plan["ci_plan"]
    base = ci.assess(old_plan, ci.pin_plan(old_plan), run, jobs, artifacts, original_archive)
    original = base["payload"]["installed"]
    original_version = None
    if original is not None:
        gate.require(original["release_id"] == plan["signing_release_id"],
                     "original installed signing release pin differs")
        # The canonical original validator has already checked the full
        # archive. Reopen its bounded bytes to retain the version even
        # when the supplementary acceptance archive is not available.
        old_docs, _ = ci._read_archive(original_archive, base["payload"]["artifact"]["archive_sha256"])
        original_version = ci._report_payload(old_docs["report.json"], identity)["version"]
    _, steps = _step_records(jobs, identity)
    artifact = _artifact(artifacts, identity)
    observed = None
    gate.require(citation_archive is None or artifact is not None, "citation archive has no provider artifact")
    if artifact is not None and citation_archive is not None:
        docs = _archive(citation_archive, artifact["archive_sha256"])
        report = docs["report.json"]
        expected = make_manifest(identity, report)
        ci._same(docs["manifest.json"], expected, "citation custody manifest differs")
        payload = acceptance.validate(report, report["sha256"])
        gate.require(payload["release_id"] == plan["core_release_id"], "citation core release pin differs")
        if original_version is not None:
            gate.require(payload["version"] == original_version,
                         "citation and original installed versions differ")
        observed = {
            "manifest_sha256": expected["sha256"], "report_sha256": report["sha256"],
            "release_id": payload["release_id"], "version": payload["version"],
            "interface_inventory_sha256": payload["interface_inventory_sha256"],
            "installed_module_names": payload["installed_module_names"],
            "scopes": payload["scopes"],
            "all_synthetic_stages_passed": payload["all_synthetic_stages_passed"],
        }
    blockers = list(base["payload"]["blockers"])
    blockers.extend("citation_step_success_not_observed:" + step["name"] for step in steps
                    if step["status"] != "completed" or step["conclusion"] != "success")
    if artifact is None:
        blockers.append("citation_receipt_artifact_not_observed")
    elif observed is None:
        blockers.append("citation_receipt_archive_not_supplied")
    return gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "identity": identity,
        "core_release_id": plan["core_release_id"],
        "signing_release_id": plan["signing_release_id"],
        "original_ci_evidence_sha256": base["sha256"],
        "original_ci_evidence": base,
        "original_installed_version": original_version,
        "citation_archive_sha256": hashlib.sha256(citation_archive).hexdigest() if citation_archive is not None else None,
        "citation_steps": steps,
        "citation_artifact": artifact,
        "citation_acceptance": observed,
        "blockers": blockers,
        "required_success_evidence_observed": not blockers,
        **AUTHORITY,
    })


def verify(report, report_pin, plan, plan_pin, run, jobs, artifacts, original_archive=None, citation_archive=None):
    payload = gate.open_envelope(report, REPORT, report_pin)
    gate.require(all(payload[key] is value for key, value in AUTHORITY.items()),
                 "citation CI report claims unestablished authority")
    rebuilt = assess(plan, plan_pin, run, jobs, artifacts, original_archive, citation_archive)
    ci._same(rebuilt, report, "citation CI evidence does not reproduce")
    return rebuilt


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    capture = sub.add_parser("capture")
    capture.add_argument("--repository", default=".")
    capture.add_argument("--report", required=True)
    capture.add_argument("--output", required=True)
    pin = sub.add_parser("pin-plan")
    pin.add_argument("--plan", required=True)
    for action in ("assess", "verify"):
        command = sub.add_parser(action)
        for key in ("plan", "plan-sha256", "run", "jobs", "artifacts", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--original-archive")
        command.add_argument("--citation-archive")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.action == "pin-plan":
            print(pin_plan(gate.read_json(args.plan)))
            return 0
        target = Path(args.output)
        gate.require(not target.exists() and not target.is_symlink(), "new citation output required")
        if args.action == "capture":
            event = gate.read_json(os.environ["GITHUB_EVENT_PATH"])
            identity = ci.capture_identity(args.repository, os.environ, event)
            manifest = make_manifest(identity, gate.read_json(args.report))
            gate.write_json(target, manifest)
            print(manifest["sha256"])
            return 0
        plan = gate.read_json(args.plan)
        _pinned(plan, args.plan_sha256)
        inputs = (plan, args.plan_sha256, gate.read_json(args.run), gate.read_json(args.jobs),
                  gate.read_json(args.artifacts), ci._archive_bytes(args.original_archive) if args.original_archive else None,
                  archive_bytes(args.citation_archive) if args.citation_archive else None)
        result = (verify(gate.read_json(args.report), args.report_sha256, *inputs)
                  if args.action == "verify" else assess(*inputs))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["required_success_evidence_observed"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError,
            RecursionError, subprocess.SubprocessError):
        print("Citation CI evidence unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
