"""Prepare an exact CI-plan candidate from retained runner archive custody.

A live merge-preview SHA is not assumed to be the SHA used by a runner.
The operator freezes the expected repository/PR/head/base/run/attempt
and independently retains the provider exports and archive bytes. Only
the canonical installed runner manifest supplies the checkout identity.
Missing archives never produce a CI plan. This is not authentication or
independent approval of the produced plan.
"""
from __future__ import annotations

import argparse
import hashlib
import sys

from . import issue160_ci_evidence as ci
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-runner-plan-preparation-scope/1"
REPORT = "issue160-runner-plan-preparation/1"
SCOPE_FIELDS = ("repository", "repository_id", "pr_number", "head_sha", "base_sha",
                "run_id", "run_attempt", "workflow_id")
PIN_FIELDS = ("run_sha256", "jobs_sha256", "artifacts_sha256")
FLAGS = (
    "provider_exports_authenticated", "runner_identity_independently_attested",
    "full_ci_independently_reproduced", "generated_ci_plan_independently_approved",
    "historical_ci_success_carried_forward", "merge_authorized", "clinical_qualification_established",
)
LIMITATIONS = (
    "The expected PR/run/attempt and independent input pins are explicitly frozen by the operator.",
    "The installed runner archive is matched to its exact attempt-specific provider artifact and independent byte pin.",
    "The canonical installed manifest supplies checkout SHA and tree; native Git verifies both ordered parents and exact tree.",
    "Provider exports and the archive can still be fabricated; internal consistency is not authentication.",
    "The generated CI plan is a review candidate, not an independently approved plan.",
    "A missing archive never generates a checkout identity from a current merge preview or a branch name.",
    "No historical success is transferred, and no integration, release or clinical gate is waived.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _scope(value):
    gate.fields(value, SCOPE_FIELDS)
    ci._repo(value["repository"])
    for key in ("repository_id", "pr_number", "run_id", "run_attempt", "workflow_id"):
        ci._id(value[key])
    for key in ("head_sha", "base_sha"):
        gate._oid(value[key], "sha1")
    gate.require(value["head_sha"] != value["base_sha"], "distinct PR head and base required")
    return dict(value)


def freeze(scope, run_pin, jobs_pin, artifacts_pin, archive_pin=None, *, authorized=False):
    gate.require(authorized is True, "explicit private runner plan preparation authorization required")
    scope = _scope(scope)
    for pin in (run_pin, jobs_pin, artifacts_pin):
        gate._digest(pin)
    if archive_pin is not None:
        gate._digest(archive_pin)
    return gate.seal(PLAN, {
        "scope": scope, "run_sha256": run_pin, "jobs_sha256": jobs_pin,
        "artifacts_sha256": artifacts_pin, "archive_sha256": archive_pin,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def _header(plan, pin):
    p = gate.open_envelope(plan, PLAN, pin)
    gate.fields(p, ("scope", *PIN_FIELDS, "archive_sha256", "private_custody_required",
                    *FLAGS, "limitations"))
    expected = freeze(p["scope"], *(p[key] for key in PIN_FIELDS), p["archive_sha256"], authorized=True)
    same(plan, expected, "runner preparation scope does not reproduce")
    return p


def _preflight(plan, pin, run, jobs, artifacts, raw):
    p = _header(plan, pin)
    for key, value in zip(PIN_FIELDS, (run, jobs, artifacts)):
        gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, "runner provider export exceeds budget")
        same(gate.digest(value), p[key], "runner provider input pin differs")
    if raw is not None:
        gate.require(type(raw) is bytes and 0 < len(raw) <= ci.MAX_ARCHIVE,
                     "bounded installed runner archive required")
    same(None if raw is None else hashlib.sha256(raw).hexdigest(),
         p["archive_sha256"], "independent runner archive byte pin differs")
    scope = p["scope"]
    execution = ci._check_run(run, scope, scope["workflow_id"])
    observed_jobs = ci._jobs(jobs, scope)
    artifact = ci._artifact(artifacts, scope)
    gate.require(raw is None or artifact is not None, "installed archive has no matching attempt artifact")
    if raw is not None:
        same(p["archive_sha256"], artifact["archive_sha256"], "independent and provider archive pins differ")
    return p, execution, observed_jobs, artifact


def capture(repository, plan, plan_pin, run, jobs, artifacts, raw=None, *, authorized=False):
    gate.require(authorized is True, "explicit private runner plan preparation authorization required")
    p, execution, observed_jobs, artifact = _preflight(plan, plan_pin, run, jobs, artifacts, raw)
    scope = p["scope"]
    candidate = binding = manifest_pin = assessment = None
    if raw is not None:
        # The independent raw-byte pin is already checked. Decode only
        # through the original bounded archive reader and let the existing
        # CI assessor reproduce every native receipt and manifest.
        docs, _ = ci._read_archive(raw, artifact["archive_sha256"])
        manifest = docs["manifest.json"]
        retained = gate.open_envelope(manifest, ci.MANIFEST, manifest.get("sha256"))
        identity = ci._identity_fields(retained["identity"])
        for field in SCOPE_FIELDS:
            if field != "workflow_id":
                same(identity[field], scope[field], "runner archive identity differs from frozen scope")
        candidate = {"schema": ci.PLAN, "identity": identity, "workflow_id": scope["workflow_id"]}
        candidate_pin = ci.pin_plan(candidate)
        assessment = ci.assess(candidate, candidate_pin, run, jobs, artifacts, raw)
        gate.require(assessment["payload"]["installed"] is not None, "installed receipt not reproduced")
        manifest_pin = assessment["payload"]["installed"]["manifest_sha256"]
        same(manifest_pin, manifest["sha256"], "runner manifest pin differs")
        git = gate.Git(repository)
        for field in ("base_sha", "head_sha", "checkout_sha"):
            git.commit(identity[field])
        binding = independent.local_merge_identity(repository, identity)
        binding.update(complete_tree_sha256=gate._tree_digest(git.tree(identity["checkout_sha"])))
    blockers = []
    if artifact is None:
        blockers.append("installed_receipt_artifact_not_observed")
    elif raw is None:
        blockers.append("installed_receipt_archive_not_supplied")
    if assessment is not None:
        blockers = list(assessment["payload"]["blockers"])
    else:
        if execution != {"status": "completed", "conclusion": "success"}:
            blockers.append("workflow_success_not_observed")
        blockers.extend("required_job_success_not_observed:" + row["name"] for row in observed_jobs
                        if not row["required_success_observed"])
    result = gate.seal(REPORT, {
        "preparation_scope_sha256": plan_pin, "scope": scope,
        "observed_workflow": execution, "observed_jobs": observed_jobs,
        "installed_artifact": artifact, "installed_archive_supplied": raw is not None,
        "installed_manifest_sha256": manifest_pin, "native_checkout_binding": binding,
        "proposed_ci_plan": candidate,
        "proposed_ci_plan_sha256": None if candidate is None else ci.pin_plan(candidate),
        "original_ci_assessment": assessment,
        "plan_preparation_state": ("runner_archive_not_supplied" if candidate is None else
                                   "runner_bound_plan_prepared_for_independent_review"),
        "observed_blockers": blockers,
        "independent_plan_review_required": True, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "runner plan preparation exceeds budget")
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private runner plan preparation authorization required")
    gate.open_envelope(value, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(result, value, "runner plan preparation does not reproduce")
    return result


def export_candidate(value, pin, *inputs, authorized=False):
    result = verify(value, pin, *inputs, authorized=authorized)
    candidate = result["payload"]["proposed_ci_plan"]
    gate.require(candidate is not None, "runner-bound CI plan not available")
    same(ci.pin_plan(candidate), result["payload"]["proposed_ci_plan_sha256"], "runner plan pin differs")
    return candidate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "capture", "verify", "export-candidate"):
        command = sub.add_parser(action)
        command.add_argument("--repository", required=True)
        command.add_argument("--output", required=True)
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
        if action == "freeze":
            command.add_argument("--scope", required=True)
            for key in ("run-sha256", "jobs-sha256", "artifacts-sha256"):
                command.add_argument("--" + key, required=True)
            command.add_argument("--archive-sha256")
        else:
            for key in ("preparation-scope", "preparation-scope-sha256", "run", "jobs", "artifacts"):
                command.add_argument("--" + key, required=True)
            command.add_argument("--archive")
        if action in ("verify", "export-candidate"):
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        auth = a.confirm_private_custody
        if a.action == "freeze":
            value = freeze(gate.read_json(a.scope), a.run_sha256, a.jobs_sha256, a.artifacts_sha256,
                           a.archive_sha256, authorized=auth)
        else:
            inputs = (a.repository, gate.read_json(a.preparation_scope), a.preparation_scope_sha256,
                      gate.read_json(a.run), gate.read_json(a.jobs), gate.read_json(a.artifacts),
                      None if a.archive is None else ci._archive_bytes(a.archive))
            if a.action == "capture":
                value = capture(*inputs, authorized=auth)
            elif a.action == "verify":
                value = verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=auth)
            else:
                value = export_candidate(gate.read_json(a.report), a.report_sha256, *inputs, authorized=auth)
        gate.write_json(target, value)
        print(ci.pin_plan(value) if a.action == "export-candidate" else value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private runner plan preparation unavailable; no checkout or CI authority inferred.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
