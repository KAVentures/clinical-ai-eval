"""Run fixed synthetic acceptance stages from an approved installed release.

This POSIX release-engineering runner reuses the native offline wheel
checker and installed acceptance entry points. It does not execute real
model calls, ingest patient data, certify installed file authenticity,
provide a network sandbox, or authorize clinical deployment. Run only
trusted approved wheels on an isolated test host with loopback allowed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile

if __package__:
    from . import issue160_integration_gate as gate
else:
    import issue160_integration_gate as gate

SCHEMA = "issue160-installed-synthetic-acceptance/1"
MAX_OUTPUT = 2 * 1024 * 1024
MAX_TIMEOUT = 1800
PRESETS = ("complete", "missing_and_revoked", "source_discrepancy", "missing_review")
STAGES = ("hospital-launch", "native-mcp", "protected-handoff", *("federation-" + p for p in PRESETS))
STATES = ("passed", "nonzero_exit", "timeout", "invalid_receipt", "execution_error")
FLAGS = ("clinical_validation", "deployment_authorized", "production_approved",
         "installed_file_authenticity_verified", "network_isolation_established",
         "actual_hospital_acceptance", "full_repository_ci_verified")
MODULES = {
    "hospital-launch": "caeval.hospital_launch_acceptance",
    "native-mcp": "caeval.evaluator_native_mcp_acceptance",
    "protected-handoff": "caeval.oversight_institution_acceptance",
    **{f"federation-{p}": "caeval.oversight_federation_acceptance" for p in PRESETS},
}
HOSPITAL = {"schema": "hospital-launch-acceptance/1", "first_run_http": "passed",
            "workbench_handoff": "passed", "comparison_route": "passed",
            "credential_separation": "passed", "disposable_layout": "passed",
            "institution_started": False, "clinical_validation_established": False,
            "production_approved": False}
MCP = {"schema": "native-remote-mcp-acceptance/1", "protocol": "2025-06-18",
       "native_grant": "passed", "request_idempotency": "passed",
       "explicit_local_approval": "passed", "mock_evaluation": "passed",
       "metadata_receipt_integrity": "passed", "grant_isolation_and_revocation": "passed",
       "real_client_tested": False, "tls_proxy_tested": False,
       "clinical_validation_established": False, "decision_grade": False}
HANDOFF_SCHEMA = "protected-native-handoff-acceptance/1"
FEDERATION_SCHEMA = "protected-federation-custody-acceptance/1"
HANDOFF_CHECKS = ("canonical-native-account-and-plan", "complete-research-job-inventory",
                  "pending-not-projected", "operator-owner-isolation", "reviewer-denied",
                  "operator-cannot-acknowledge", "independent-acknowledgement-recorded",
                  "canonical-requirements-not-satisfied-by-research", "full-package-independent-replay",
                  "wrong-event-head-rejected", "restricted-render-adapter", "browser-write-not-supported",
                  "withdrawal-preserves-history", "withdrawal-removes-related-current-projection",
                  "no-deployment-authority", "native-audit-log-reused")
FEDERATION_CHECKS = (
    "native-current-buyer-plan", "native-protocol-registration-prior-to-attachment",
    "local-original-shadow-journals-replayed", "fixed-site-roster-and-release-states",
    "terminal-coordinator-recovered", "original-site-signatures-reverified",
    "invalid-original-signature-or-pin-rejected", "buyer-package-exact-replay",
    "native-custodian-isolation", "independent-administrator-acknowledgement",
    "committee-initial-explicit-publication", "selective-delivery-proof",
    "selective-delivery-excludes-other-receipts", "local-source-review-identical-to-full-replay",
    "missing-or-adverse-review-roster-retained", "independent-native-report-admission",
    "duplicate-report-admission-rejected", "unresolved-or-favorable-sharing-semantics",
    "native-current-supplementary-projection", "agent-current-metadata-projection",
    "browser-restricted-review-status", "no-clinical-requirement-promotion",
    "distinct-withdrawal-administrator-or-favorable-rejection",
    "terminal-or-preserved-native-association-state", "original-research-history-unchanged",
    "durable-native-receipt-recovery-or-absence", "native-custody-inventory-checkpoint",
    "native-workspace-backup-and-restore", "restored-session-revocation",
    "restored-independent-inventory-equality", "restored-native-view-equality",
    "restored-evidence-linked-receipt-or-absence", "no-clinical-deployment-authority",
)


def _int(value, minimum, maximum):
    gate.require(type(value) is int and minimum <= value <= maximum, "invalid integer")
    return value


def _same(value, expected):
    # Python equality equates False with 0; canonical JSON does not.
    return gate.canonical(value) == gate.canonical(expected)


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        gate.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                     info.st_size <= MAX_OUTPUT, "invalid stage output")
        raw = handle.read(MAX_OUTPUT + 1)
    gate.require(len(raw) <= MAX_OUTPUT, "stage output exceeds limit")
    return raw


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=gate._unique,
                          parse_constant=gate._constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise gate.GateError("invalid stage receipt") from exc


def _sealed(doc, schema):
    gate.fields(doc, ("schema", "payload", "sha256"))
    gate.require(doc["schema"] == schema and isinstance(doc["payload"], dict), "wrong native receipt schema")
    expected = hashlib.sha256(schema.encode("ascii") + b"\x00" + gate.canonical(doc["payload"])).hexdigest()
    gate.require(doc["sha256"] == expected, "native receipt digest mismatch")
    return doc["payload"]


def _checks(rows, expected):
    gate.require(_same(rows, [{"check_id": name, "passed": True} for name in expected]),
                 "native acceptance check roster differs")


def receipt_digest(stage, raw):
    """Strictly validate the expected synthetic stage, retaining only a digest."""
    gate.require(stage in STAGES, "unknown acceptance stage")
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_OUTPUT, "invalid stage receipt size")
    doc = _json(raw)
    if stage == "hospital-launch":
        gate.require(_same(doc, HOSPITAL), "hospital launch receipt differs")
    elif stage == "native-mcp":
        gate.fields(doc, (*MCP, "n_verified_packages"))
        _int(doc["n_verified_packages"], 1, 100000)
        gate.require(_same({k: doc[k] for k in MCP}, MCP), "native MCP receipt differs")
    else:
        handoff = stage == "protected-handoff"
        p = _sealed(doc, HANDOFF_SCHEMA if handoff else FEDERATION_SCHEMA)
        common = {"fixture_kind": "synthetic_disposable_native_workspace", "all_checks_passed": True,
                  "native_accounts_and_database_exercised": True, "native_router_mounted_and_http_tested": False,
                  "network_model_execution_performed": False, "real_clinical_data_used": False,
                  "bytewise_deterministic_replay_claimed": False, "clinical_validation": False,
                  "decision_grade": False, "deployment_authorized": False}
        if handoff:
            common["actual_institutional_security_acceptance"] = False
            gate.fields(p, (*common, "checks"))
            _checks(p["checks"], HANDOFF_CHECKS)
        else:
            preset = stage[len("federation-"):]
            unresolved = preset != "complete"
            common.update(preset=preset, actual_hospital_it_acceptance=False, trusted_external_time_verified=False,
                          native_final_association_state="withdrawn" if unresolved else "acknowledged_metadata_only",
                          native_withdrawal_performed=unresolved, native_registrations=1,
                          native_report_admissions=1, native_withdrawals=int(unresolved))
            gate.fields(p, (*common, "checks", "site_release_counts", "custody_review_state_counts"))
            _checks(p["checks"], FEDERATION_CHECKS)
            releases = {"released_registered_frame": 1, "suppressed_small_cells": 1,
                        "withheld_unreconciled_frame": 1}
            reviews = {"site_receipt_not_received": 0, "review_missing": 0,
                       "adverse_or_unresolved_review": 0, "two_favorable_attestations": 3}
            if preset == "missing_and_revoked":
                del releases["suppressed_small_cells"]
                releases["not_received"] = 1
                reviews.update(site_receipt_not_received=1, adverse_or_unresolved_review=1,
                               two_favorable_attestations=1)
            elif preset == "source_discrepancy":
                reviews.update(adverse_or_unresolved_review=1, two_favorable_attestations=2)
            elif preset == "missing_review":
                reviews.update(review_missing=1, two_favorable_attestations=2)
            gate.require(_same(p["site_release_counts"], releases) and
                         _same(p["custody_review_state_counts"], reviews), "federation roster differs")
        gate.require(_same({k: p[k] for k in common}, common), "native receipt authority or preset differs")
    return hashlib.sha256(raw).hexdigest()


def _environment(root):
    env = {k: os.environ[k] for k in ("LANG", "LC_ALL", "TZ") if k in os.environ}
    env.update(HOME=str(root), TMPDIR=str(root), TMP=str(root), TEMP=str(root),
               PATH=os.defpath, PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def _row(stage, state, *, code=None, digest=None):
    return {"stage": stage, "state": state, "exit_code": code, "receipt_sha256": digest}


def _retain_receipt(directory, stage, raw):
    """Preserve exactly the validated bytes, without replacing an earlier file."""
    gate.require(stage in STAGES, "unknown retained receipt stage")
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_OUTPUT, "invalid receipt size")
    directory = Path(directory)
    gate.require(directory.is_dir() and not directory.is_symlink(), "private receipt directory required")
    target = directory / (stage + ".json")
    fd, temporary = tempfile.mkstemp(prefix=".stage-", dir=str(directory))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, target)
    finally:
        os.unlink(temporary)


def _execute(python, stage, timeout, root, receipt_directory=None):
    work = root / stage
    work.mkdir(mode=0o700)
    receipt = work / "receipt.json"
    args = [str(python), "-I", "-m", MODULES[stage]]
    if stage.startswith("federation-"):
        args += ["--preset", stage[len("federation-"):]]
    if stage not in ("hospital-launch", "native-mcp"):
        args += ["--output", str(receipt)]
    try:
        with (work / "stdout").open("xb") as stdout, (work / "stderr").open("xb") as stderr:
            process = subprocess.Popen(args, cwd=work, env=_environment(work), stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr, start_new_session=True)
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                return _row(stage, "timeout")
            finally:
                # POSIX-only: stop the disposable process group, including
                # a leaked local server even if its parent already exited.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
        if code:
            return _row(stage, "nonzero_exit", code=code)
        try:
            raw = _read(work / "stdout" if stage in ("hospital-launch", "native-mcp") else receipt)
        except OSError as exc:
            raise gate.GateError("stage receipt unavailable") from exc
        digest = receipt_digest(stage, raw)
        if receipt_directory is not None:
            _retain_receipt(receipt_directory, stage, raw)
        return _row(stage, "passed", code=0, digest=digest)
    except (gate.GateError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return _row(stage, "invalid_receipt", code=0)
    except OSError:
        return _row(stage, "execution_error")


def validate(report, expected):
    p = gate.open_envelope(report, SCHEMA, expected)
    gate.fields(p, ("release_id", "source_commit", "version", "stage_timeout_seconds", "stages",
                    "all_synthetic_stages_passed", "approved_bundle_rechecked", *FLAGS))
    gate._digest(p["release_id"])
    gate._oid(p["source_commit"], "sha1")
    gate.require(isinstance(p["version"], str) and 0 < len(p["version"]) <= 128 and
                 all(c.isascii() and (c.isalnum() or c in ".+-!_") for c in p["version"]), "invalid version")
    _int(p["stage_timeout_seconds"], 1, MAX_TIMEOUT)
    gate.require(p["approved_bundle_rechecked"] is True and all(p[k] is False for k in FLAGS),
                 "unsupported release authority")
    rows = p["stages"]
    gate.require(isinstance(rows, list) and len(rows) == len(STAGES), "missing acceptance stages")
    for stage, row in zip(STAGES, rows):
        gate.fields(row, ("stage", "state", "exit_code", "receipt_sha256"))
        state, code, pin = row["state"], row["exit_code"], row["receipt_sha256"]
        gate.require(row["stage"] == stage and state in STATES, "acceptance roster differs")
        if state == "passed":
            _int(code, 0, 0)
            gate._digest(pin)
        else:
            gate.require(pin is None, "failed stage cannot claim accepted receipt")
            if state == "nonzero_exit":
                _int(code, -255, 255)
                gate.require(code != 0, "nonzero exit required")
            elif state == "invalid_receipt":
                _int(code, 0, 0)
            else:
                gate.require(code is None, "unavailable process outcome required")
    gate.require(p["all_synthetic_stages_passed"] is all(r["state"] == "passed" for r in rows),
                 "inconsistent acceptance result")
    return p


def run(bundle, release_id, installed, source_commit, timeout=600, *, confirmed=False, receipt_directory=None):
    if __package__:
        from . import offline_release
    else:
        import offline_release
    gate.require(os.name == "posix", "POSIX process-group isolation required")
    gate.require(confirmed is True, "explicit trusted synthetic release execution required")
    gate._digest(release_id)
    gate._oid(source_commit, "sha1")
    _int(timeout, 1, MAX_TIMEOUT)
    # Check the source pin and optional signing wheel before invoking any
    # installed code. Reuse the canonical offline bundle verifier.
    manifest = offline_release.verify(bundle, release_id)
    gate.require(manifest["source_commit"] == source_commit, "approved source commit differs")
    gate.require(any(w["name"] == "cryptography" for w in manifest["wheels"].values()),
                 "approved federation signing wheel required")
    rechecked = offline_release.check_install(bundle, release_id, installed)
    gate.require(rechecked["source_commit"] == source_commit and rechecked["rechecked"] is True,
                 "approved install identity differs")
    python = Path(installed).resolve(strict=True) / "venv" / "bin" / "python"
    gate.require(python.is_file(), "installed interpreter required")
    if receipt_directory is not None:
        requested = Path(receipt_directory).absolute()
        gate.require(not requested.exists() and not requested.is_symlink(),
                     "new receipt directory required")
        destination = requested.resolve()
        for path in (bundle, installed):
            release_root = Path(path).resolve(strict=True)
            gate.require(destination != release_root and release_root not in destination.parents,
                         "receipt directory must be outside release directories")
        requested.mkdir(mode=0o700)
        receipt_directory = requested
    with tempfile.TemporaryDirectory(prefix="issue160-installed-acceptance-") as temp:
        root = Path(temp).resolve()
        rows = [_execute(python, stage, timeout, root, receipt_directory) for stage in STAGES]
    result = gate.seal(SCHEMA, {"release_id": release_id, "source_commit": source_commit,
        "version": manifest["version"], "stage_timeout_seconds": timeout, "stages": rows,
        "all_synthetic_stages_passed": all(r["state"] == "passed" for r in rows),
        "approved_bundle_rechecked": True, **{k: False for k in FLAGS}})
    validate(result, result["sha256"])
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--approve-release", required=True)
    p.add_argument("--installed", type=Path, required=True)
    p.add_argument("--source-commit", required=True)
    p.add_argument("--stage-timeout", type=int, default=600)
    p.add_argument("--confirm-trusted-wheels", action="store_true", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--receipt-directory", type=Path, help="new private directory for exact passing stage receipts")
    a = p.parse_args(argv)
    try:
        gate.require(not a.output.exists() and not a.output.is_symlink(), "new output required")
        target = a.output.resolve()
        for path in (a.bundle, a.installed):
            root = path.resolve(strict=True)
            gate.require(root != target and root not in target.parents, "output must be outside release directories")
        result = run(a.bundle, a.approve_release, a.installed, a.source_commit, a.stage_timeout,
                     confirmed=a.confirm_trusted_wheels, receipt_directory=a.receipt_directory)
        gate.write_json(a.output, result)
        for row in result["payload"]["stages"]:
            print(row["stage"] + ": " + row["state"])
        print(result["sha256"])
        return 0 if result["payload"]["all_synthetic_stages_passed"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError):
        print("Installed acceptance unavailable; no release or clinical conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
