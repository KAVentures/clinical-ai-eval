"""Disposable native-workspace synthetic acceptance of replay handoff.

Exercises actual native account creation, session authentication, buyer
planning, protected probability audit and reference-error replay, scope
binding, immutable metadata association, independent acknowledgement,
restricted browser adapter, reverification and withdrawal. No external
model, patient data, network credential, hospital user or clinical
claim is involved. The shared router is deliberately not mounted here.
"""
import argparse
import hashlib
from pathlib import Path
import secrets
import sys
import tempfile

from . import buyer_agent as buyer, buyer_plan, intake
from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_replay_batch as batch
from . import oversight_replay_package as replay
from . import oversight_replay_rehearsal as fixture
from . import oversight_institution_store as store
from . import oversight_institution_web as web
from . import oversight_replay_io as io

SCHEMA = "protected-native-handoff-acceptance/1"


def _digest(name):
    return hashlib.sha256(("protected-native-handoff-fixture/1:" + name).encode("ascii")).hexdigest()


def _package(scope):
    plan, old = fixture.fixture(complete=True)
    spec = {k: plan["payload"][k] for k in (
        "batch_id", "programme_protocol_sha256", "runtime_basis_sha256",
        "source_custody_basis_sha256", "jobs", "research_only")}
    spec["jobs"] = [dict(row, scope_basis_sha256=scope["sha256"])
                    for row in spec["jobs"]]
    plan = batch.freeze(spec)
    p = old["payload"]
    objects = {row["sha256"]: row["value"] for row in p["objects"]}
    rows = []
    for row in p["bindings"]:
        args = row["arguments"]
        rows.append({
            "job_id": row["job_id"], "arguments": None if args is None else {
                name: objects[digest] for name, digest in args.items()},
            "pending_reason_sha256": row["pending_reason_sha256"],
        })
    bound = batch.prepare_inputs(plan, plan["sha256"], rows)
    package = replay.build(plan, plan["sha256"], bound, bound["sha256"])
    suite = scope["payload"]["native_required_suites"][0]["suite"]
    mappings = [{"job_id": row["job_id"], "related_suites": [suite]
                 if row["job_id"] != "challenge-pending" else [],
                 "association_basis_sha256": _digest("mapping:" + row["job_id"])}
                for row in plan["payload"]["jobs"]]
    return package, mappings


def _denied(call):
    try:
        call()
    except (ValueError, RuntimeError):
        return True
    return False


def _check(checks, key, condition):
    audit._require(condition is True, "native synthetic handoff acceptance failed: " + key)
    checks.append({"check_id": key, "passed": True})


def run():
    """Run on a disposable actual native workspace; return sanitized receipt.

    Random password material is only used inside the temporary workspace.
    Native plan creation time and native audit time may differ between
    runs. Therefore this is a fresh acceptance execution, not a bytewise
    deterministic scientific replay or a signed external attestation.
    """
    checks = []
    with tempfile.TemporaryDirectory(prefix="protected-native-acceptance-") as tmp:
        directory = Path(tmp) / "workspace"
        buyer.init(directory, "Synthetic protected acceptance", "Decision support", "ED", "SE")
        buyer.add_vendor(directory, "fixture", "Synthetic vendor")
        actors = {}
        for name, role in (("operator", "operator"), ("other", "operator"),
                           ("admin", "admin"), ("reviewer", "reviewer")):
            password = secrets.token_urlsafe(32)
            access.provision(directory, name, role, password)
            token = access.login(directory, name, password)
            actors[name] = access.session(directory, token)
        plan = buyer_plan.preview(directory, {
            "vendor_id": "fixture", "target_name": "Synthetic target",
            "target_version": "fixture-1", "profiles": ["clinician_decision_support"],
            "answers": {q: "Synthetic approved scope fixture for " + q
                        for q in intake.INTAKE_QUESTIONS},
        })
        plan_id = plan["plan_id"]
        target = _digest("target-identity")
        scope = store.scope(directory, actors["operator"], plan_id, target)
        package, mappings = _package(scope)
        baseline = store.overview(directory, actors["operator"], plan_id)["payload"]
        result = store.attach(directory, actors["operator"], plan_id, target, package,
                              package["sha256"], mappings, _digest("custody"), confirmed=True)
        ident = result["association_sha256"]
        pending = store.overview(directory, actors["operator"], plan_id)["payload"]
        _check(checks, "canonical-native-account-and-plan",
               baseline["native_plan_current"] and baseline["associations"] == [])
        _check(checks, "complete-research-job-inventory",
               pending["associations"][0]["handoff"]["payload"]["job_status_counts"] ==
               {"recomputed": 2, "inputs_pending": 1, "dependency_not_recomputed": 1})
        _check(checks, "pending-not-projected",
               not any(row["supplementary_research_jobs"] for row in pending["native_suites"]))
        _check(checks, "operator-owner-isolation",
               store.overview(directory, actors["other"], plan_id)["payload"]["associations"] == [])
        _check(checks, "reviewer-denied", _denied(
            lambda: store.overview(directory, actors["reviewer"], plan_id)))
        _check(checks, "operator-cannot-acknowledge", _denied(
            lambda: store.acknowledge(directory, actors["operator"], ident, store.ZERO,
                package, package["sha256"], _digest("invalid"), confirmed=True)))
        ack = store.acknowledge(directory, actors["admin"], ident, store.ZERO,
                               package, package["sha256"], _digest("review"), confirmed=True)
        head = ack["event_head_sha256"]
        current = store.overview(directory, actors["operator"], plan_id)["payload"]
        _check(checks, "independent-acknowledgement-recorded",
               current["associations"][0]["association_status"] == "acknowledged_metadata_only")
        _check(checks, "canonical-requirements-not-satisfied-by-research",
               current["native_required_but_not_run"] == baseline["native_required_but_not_run"] and
               all(row["canonical_requirement_satisfied"] is False for row in current["native_suites"]))
        _check(checks, "full-package-independent-replay",
               store.reverify(directory, actors["operator"], ident, head,
                              package, package["sha256"])["payload"]["package_recomputed"] is True)
        _check(checks, "wrong-event-head-rejected", _denied(
            lambda: store.history(directory, actors["operator"], ident, store.ZERO)))
        html = web.dispatch(directory, actors["operator"], "GET", web.PATH,
                            {"plan_id": plan_id}).decode("utf-8")
        _check(checks, "restricted-render-adapter",
               "Acknowledged supplementary metadata" in html and "Inputs pending" in html and
               "unit-00" not in html and "duration_seconds" not in html)
        _check(checks, "browser-write-not-supported", _denied(
            lambda: web.dispatch(directory, actors["operator"], "POST", web.PATH,
                                 {"plan_id": plan_id})))
        terminal = store.withdraw(directory, actors["admin"], ident, head,
                                  "institutional_withdrawal", _digest("withdraw"), confirmed=True)
        history = store.history(directory, actors["operator"], ident,
                                terminal["event_head_sha256"])["payload"]
        final = store.overview(directory, actors["operator"], plan_id)["payload"]
        _check(checks, "withdrawal-preserves-history",
               len(history["events"]) == 2 and
               history["events"][1]["payload"]["previous_event_sha256"] == head)
        _check(checks, "withdrawal-removes-related-current-projection",
               final["associations"][0]["association_status"] == "withdrawn" and
               not any(row["supplementary_research_jobs"] for row in final["native_suites"]))
        _check(checks, "no-deployment-authority",
               final["deployment_authorized"] is False and final["decision_grade"] is False)
        logged = access.audit(directory, actors["admin"])
        _check(checks, "native-audit-log-reused",
               any(row["action"] == "protected-replay-associated" and row["actor"] == "operator"
                   for row in logged) and any(row["action"] == "protected-replay-acknowledge" and
                   row["actor"] == "admin" for row in logged))
    return audit._seal(SCHEMA, {
        "fixture_kind": "synthetic_disposable_native_workspace",
        "checks": checks, "all_checks_passed": True,
        "native_accounts_and_database_exercised": True,
        "native_router_mounted_and_http_tested": False,
        "actual_institutional_security_acceptance": False,
        "network_model_execution_performed": False,
        "real_clinical_data_used": False,
        "bytewise_deterministic_replay_claimed": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = run()
        io.write(args.output, result)
        print(result["sha256"])
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ArithmeticError):
        print("Native handoff synthetic acceptance failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
