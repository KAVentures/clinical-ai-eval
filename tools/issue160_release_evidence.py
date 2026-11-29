"""Combined issue #160 release evidence: exact CI attempt plus payload receipts.

This extends the earlier CI evidence assessor without changing its historical
report schema. Provider exports and original artifact ZIP bytes must be
obtained and independently retained by an authorized release reviewer. It
recomputes receipt consistency; it does not independently execute the
candidate, authenticate GitHub, or authorize merge, deployment or clinical use.
"""
from __future__ import annotations

import argparse
import hashlib
import sys

if __package__:
    from . import issue160_ci_evidence as ci
    from . import issue160_integration_gate as gate
    from . import issue160_payload_receipts as payload
else:
    import issue160_ci_evidence as ci
    import issue160_integration_gate as gate
    import issue160_payload_receipts as payload

PLAN = "issue160-combined-release-evidence-plan/1"
REPORT = "issue160-combined-release-evidence/1"
STEPS = ("Compare approved core application and dependency payloads",
         "Compare approved signing application and dependency payloads",
         "Upload approved payload comparison evidence")
FLAGS = ("github_export_authenticity_established", "runner_identity_independently_attested",
         "independent_source_bytes_replayed", "independent_installed_bytes_replayed",
         "full_repository_ci_independently_reproduced", "installed_runtime_integrity_verified",
         "software_supply_chain_safety_established", "clinical_validation", "production_approved",
         "merge_authorized", "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(a, b, message):
    payload.same(a, b, message)


def freeze(ci_plan, ci_pin, release_ids):
    """Record independent exact CI and release scope; never infer it from artifacts."""
    ci._pinned(ci_plan, ci_pin)
    gate.fields(release_ids, payload.PROFILES)
    for value in release_ids.values():
        gate._digest(value)
    require(release_ids["core"] != release_ids["signing"], "distinct approved release IDs required")
    return gate.seal(PLAN, {"ci_plan": ci_plan, "ci_plan_sha256": ci_pin,
                            "release_ids": dict(release_ids)})


def _plan(plan, pin):
    p = gate.open_envelope(plan, PLAN, pin)
    gate.fields(p, ("ci_plan", "ci_plan_sha256", "release_ids"))
    same(plan, freeze(p["ci_plan"], p["ci_plan_sha256"], p["release_ids"]), "combined plan differs")
    return p


def artifact_name(identity):
    return "issue160-payload-comparison-" + str(identity["run_id"]) + "-" + str(identity["run_attempt"])


def artifact_metadata(artifacts, identity):
    rows = ci._records(artifacts, "artifacts")
    found = [row for row in rows if row.get("name") == artifact_name(identity)]
    require(len(found) <= 1, "duplicate payload comparison artifact")
    if not found:
        return None
    row = found[0]
    same(row.get("expired"), False, "payload artifact expiration unavailable or expired")
    linked = ci._object(row.get("workflow_run"))
    for actual, expected in ((linked.get("id"), identity["run_id"]),
                             (linked.get("repository_id"), identity["repository_id"]),
                             (linked.get("head_sha"), identity["head_sha"])):
        same(actual, expected, "payload artifact workflow identity differs")
    digest = row.get("digest")
    require(isinstance(digest, str) and digest.startswith("sha256:"), "provider payload archive digest required")
    return {"artifact_id": row["id"], "name": row["name"], "archive_sha256": gate._digest(digest[7:])}


def additional_steps(jobs, identity):
    """Explicitly require the newer wheel step roster and execution order.

    This is separate from the historical CI report schema. Missing, skipped,
    cancelled, or unfinished required steps never count as successful.
    """
    records = ci._records(jobs, "jobs")
    wheel = [row for row in records if row.get("name") == "wheel"]
    require(len(wheel) <= 1, "duplicate wheel job")
    found = {}
    last_legacy = None
    if wheel:
        row = wheel[0]
        for actual, expected in ((row.get("run_id"), identity["run_id"]),
                                 (row.get("run_attempt"), identity["run_attempt"]),
                                 (row.get("head_sha"), identity["head_sha"])):
            same(actual, expected, "payload comparison job identity differs")
        numbers = set()
        for step in ci._array(row.get("steps")):
            step = ci._object(step)
            n = ci._id(step.get("number"))
            require(n not in numbers, "duplicate wheel step number")
            numbers.add(n)
            name = step.get("name")
            state, conclusion = ci._status(step)
            if name == "Upload installed acceptance evidence":
                require(last_legacy is None, "duplicate preceding acceptance step")
                last_legacy = n
            if name in STEPS:
                require(name not in found, "duplicate required payload comparison step")
                found[name] = {"name": name, "number": n, "status": state, "conclusion": conclusion}
    result = [found.get(name, {"name": name, "number": None, "status": "not_observed", "conclusion": None})
              for name in STEPS]
    observed = [r["number"] for r in result if r["number"] is not None]
    require(observed == sorted(observed), "payload comparison step order differs")
    if last_legacy is not None:
        require(all(n > last_legacy for n in observed), "payload steps precede original acceptance")
    return result


def assess(plan, plan_pin, run, jobs, artifacts, installed_archive=None, payload_archive=None):
    """Replay original CI receipts and reconcile both retained payload pairs."""
    p = _plan(plan, plan_pin)
    original = ci.assess(p["ci_plan"], p["ci_plan_sha256"], run, jobs, artifacts, installed_archive)
    previous = original["payload"]
    identity = previous["identity"]
    steps = additional_steps(jobs, identity)
    artifact = artifact_metadata(artifacts, identity)
    blockers = ["original_ci:" + b for b in previous["blockers"]]
    blockers.extend("payload_step_success_not_observed:" + row["name"] for row in steps
                    if row["status"] != "completed" or row["conclusion"] != "success")
    if previous["installed"] is not None:
        same(previous["installed"]["release_id"], p["release_ids"]["signing"],
             "installed acceptance signing release differs from independent plan")
    require(payload_archive is None or artifact is not None, "payload archive lacks matching provider artifact")
    consistency = None
    if artifact is None:
        blockers.append("payload_comparison_artifact_not_observed")
    elif payload_archive is None:
        blockers.append("payload_comparison_archive_not_supplied")
    else:
        documents = payload.read_archive(payload_archive, artifact["archive_sha256"])
        consistency = payload.assess(documents, identity["checkout_sha"], p["release_ids"])
        blockers.extend("payload:" + b for b in consistency["payload"]["blockers"])
    return gate.seal(REPORT, {"combined_plan_sha256": plan_pin, "identity": identity,
                              "release_ids": p["release_ids"], "original_ci_report": original,
                              "required_payload_steps": steps, "payload_artifact": artifact,
                              "payload_consistency_report": consistency,
                              "input_sha256": {"run": gate.digest(run), "jobs": gate.digest(jobs),
                                               "artifacts": gate.digest(artifacts),
                                               "installed_archive": hashlib.sha256(installed_archive).hexdigest()
                                               if installed_archive is not None else None,
                                               "payload_archive": hashlib.sha256(payload_archive).hexdigest()
                                               if payload_archive is not None else None},
                              "blockers": blockers, "required_combined_evidence_observed": not blockers,
                              **{k: False for k in FLAGS}})


def verify(report, report_pin, plan, plan_pin, run, jobs, artifacts, installed_archive=None, payload_archive=None):
    gate.open_envelope(report, REPORT, report_pin)
    reproduced = assess(plan, plan_pin, run, jobs, artifacts, installed_archive, payload_archive)
    same(report, reproduced, "combined release evidence differs from replay")
    return reproduced


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("freeze-plan")
    for key in ("ci-plan", "ci-plan-sha256", "core-release", "signing-release", "output"):
        init.add_argument("--" + key, required=True)
    for action in ("assess", "verify"):
        command = commands.add_parser(action)
        for key in ("plan", "plan-sha256", "run", "jobs", "artifacts", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--installed-archive")
        command.add_argument("--payload-archive")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "freeze-plan":
            plan = freeze(gate.read_json(args.ci_plan), args.ci_plan_sha256,
                          {"core": args.core_release, "signing": args.signing_release})
            gate.write_json(args.output, plan)
            print(plan["sha256"])
            return 0
        inputs = (gate.read_json(args.plan), args.plan_sha256, gate.read_json(args.run),
                  gate.read_json(args.jobs), gate.read_json(args.artifacts),
                  ci._archive_bytes(args.installed_archive) if args.installed_archive else None,
                  payload.archive_bytes(args.payload_archive) if args.payload_archive else None)
        report = (verify(gate.read_json(args.report), args.report_sha256, *inputs)
                  if args.action == "verify" else assess(*inputs))
        gate.write_json(args.output, report)
        print(report["sha256"])
        return 0 if report["payload"]["required_combined_evidence_observed"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Combined release evidence unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
