"""Cross-job comparison of pinned build toolchain and application wheel bytes.

A controlled runner report binds its declared workflow identity and local
observations to the same frozen source and exact build-tool wheel lock.
Comparing two reports does not independently authenticate the provider,
runner labels, executions, or the complete interpreter/toolchain.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_build_toolchain_lock as toolchain
from . import issue160_controlled_application_build as controlled
from . import issue160_fresh_release_rehearsal as fresh
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_release_payload as app

PLAN = "issue160-cross-runner-build-plan/1"
RUNNER = "issue160-pinned-build-runner-observation/1"
REPORT = "issue160-cross-runner-build-comparison/1"
SIDES = ("first", "second")
FLAGS = tuple(sorted(set(controlled.FLAGS) | set(toolchain.FLAGS) | {
    "runner_identity_independently_authenticated", "complete_runtime_equivalence_established",
    "historical_original_wheelhouse_available", "independent_review_completed",
}))
LIMITATIONS = (
    "Each runner independently reacquires exact hash-restricted build wheels, then installs into its disposable local environment.",
    "Runner labels, workflow run identifiers and prebuild observations are supplied commitments, not independent execution attestations.",
    "The verifier checks exact native Git source, wheel archive and selected installed build-tool payload; it does not execute build tools.",
    "Pre/post build tool observations do not prove that the build environment was immutable during execution.",
    "Matching source, toolchain wheel and output archive commitments establish only the selected observed comparison.",
    "No historical release, full interpreter, platform independence, publisher authenticity or clinical qualification is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _positive_id(value):
    gate.require(type(value) is int and 0 < value <= (1 << 63)-1, "invalid declared workflow identifier")
    return value


def freeze(spec, spec_pin, lock, lock_pin, epoch, run_id, attempt):
    s = fresh.normalize(spec)
    same(gate.digest(s), gate._digest(spec_pin), "native source specification differs")
    t = toolchain.check_lock(lock, lock_pin)
    return gate.seal(PLAN, {"spec": s, "spec_sha256": spec_pin, "build_lock_sha256": lock_pin,
        "build_lock_target": t["target"], "build_wheel_roster_sha256": gate.digest(t["wheels"]),
        "build_version_roster": t["spec"]["versions"], "source_date_epoch": controlled._epoch(epoch),
        "declared_run_id": _positive_id(run_id), "declared_run_attempt": _positive_id(attempt),
        "expected_sides": list(SIDES), **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(plan, pin, lock, lock_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, freeze(p["spec"], p["spec_sha256"], lock, lock_pin,
                      p["source_date_epoch"], p["declared_run_id"], p["declared_run_attempt"]),
         "cross-runner build plan differs")
    return p


def _environment(value, plan):
    observed = controlled.normalize_environment(value)
    target = plan["build_lock_target"]
    same({r["name"]: r["version"] for r in observed["distributions"]}, plan["build_version_roster"],
         "actual build interpreter distribution versions differ from lock")
    for key in ("python_version", "implementation", "platform", "soabi"):
        want = target[key] or "none"
        same(observed[key], want, "actual build interpreter target differs from lock")
    same(observed["variables"]["SOURCE_DATE_EPOCH"], str(plan["source_date_epoch"]),
         "actual build environment epoch differs")
    return observed


def _tool_summary(report, pin, plan):
    p = gate.open_envelope(report, toolchain.REPORT, pin)
    same(p["lock_sha256"], plan["build_lock_sha256"], "toolchain observation lock differs")
    same(p["target"], plan["build_lock_target"], "toolchain observation target differs")
    same(p["wheel_roster_sha256"], plan["build_wheel_roster_sha256"], "toolchain observation wheel roster differs")
    gate.require(all(p[key] is False for key in toolchain.FLAGS), "unestablished toolchain authority")
    gate.require(p["exact_wheelhouse_bytes_observed"] is True and p["selected_stopped_build_tool_bytes_match"] is True
                 and p["selected_stable_site_payload_matches"] is True and p["build_toolchain_blockers"] == [],
                 "selected stopped build tool bytes not established")
    gate.require(p["unverified_bootstrap_root_count"] == 0, "unowned bootstrap root in build tool environment")
    return {"report_sha256": pin, "wheel_count": p["wheel_count"],
            "wheel_distribution_inventory_sha256": gate._digest(p["wheel_distribution_inventory_sha256"]),
            "installed_member_roster_sha256": gate._digest(p["installed_member_roster_sha256"]),
            "expected_site_member_count": p["expected_site_member_count"],
            "installed_member_state_counts": p["installed_member_state_counts"],
            "installed_root_state_counts": p["installed_root_state_counts"],
            "unverified_installer_metadata_count": p["unverified_installer_metadata_count"],
            "unverified_bytecode_count": p["unverified_bytecode_count"],
            "unverified_non_site_scheme_count": p["unverified_non_site_scheme_count"],
            "observed_startup_hook_count": p["observed_startup_hook_count"]}


def _wheel_summary(value):
    return {"filename": value["name"], "archive": value["archive"], "logical_member_count": len(value["members"]),
            "logical_member_roster_sha256": gate.digest(value["members"]),
            "selected_zip_metadata_sha256": gate.digest(value["metadata"]),
            "selected_source_state_counts": value["source_counts"], "source_payload_matches": value["source_payload_matches"]}


def capture(repository, plan, plan_pin, lock, lock_pin, side, declared_run_id, declared_attempt,
            wheelhouse, installed, before_tool_report, before_tool_pin, before_env, after_env, wheel, wheel_pin,
            *, authorized=False):
    gate.require(authorized is True, "explicit private runner observation required")
    p = check_plan(plan, plan_pin, lock, lock_pin)
    gate.require(side in SIDES, "unexpected runner side")
    same(_positive_id(declared_run_id), p["declared_run_id"], "declared workflow run differs")
    same(_positive_id(declared_attempt), p["declared_run_attempt"], "declared workflow attempt differs")
    s = p["spec"]
    identity = s["ci_plan"]["identity"]
    merge = independent.local_merge_identity(repository, identity)
    reader = gate.Git(repository)
    tree = reader.tree(merge["commit"])
    same(gate._tree_digest(tree), s["checkout_complete_tree_sha256"], "native runner source tree differs")
    epoch = int(reader._run("show", "-s", "--format=%ct", merge["commit"]).decode("ascii").strip())
    same(epoch, p["source_date_epoch"], "runner source timestamp differs")
    b_env, a_env = _environment(before_env, p), _environment(after_env, p)
    same(b_env, a_env, "build interpreter environment changed at observation boundaries")
    before = _tool_summary(before_tool_report, before_tool_pin, p)
    after_report = toolchain.observe(wheelhouse, lock, lock_pin, installed, authorized=True)
    after = _tool_summary(after_report, after_report["sha256"], p)
    same(before, after, "selected build tool observation changed across build boundaries")
    observed = controlled._wheel(wheel, wheel_pin, app.expected_sources(tree))
    result = gate.seal(RUNNER, {
        "plan_sha256": plan_pin, "side": side, "declared_run_id": declared_run_id,
        "declared_run_attempt": declared_attempt, "native_merge_identity": merge,
        "source_tree_sha256": s["checkout_complete_tree_sha256"], "source_date_epoch": epoch,
        "build_lock_sha256": lock_pin, "build_wheel_roster_sha256": p["build_wheel_roster_sha256"],
        "build_environment_sha256": gate.digest(b_env), "build_toolchain_boundary": before,
        "selected_build_tool_boundary_observations_exact": True, "application_wheel": _wheel_summary(observed),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= 64 * 1024, "runner observation exceeds summary budget")
    return result


def _summary_counts(value, states):
    gate.require(isinstance(value, dict) and set(value) <= set(states), "unsupported observation state count")
    for n in value.values():
        gate.require(type(n) is int and 0 <= n <= 200_000, "invalid observation denominator")
    return value


def _nonnegative(value):
    gate.require(type(value) is int and 0 <= value <= 200_000, "invalid observation denominator")
    return value


def validate_runner(value, pin, plan, plan_pin, side):
    gate.require(len(gate.canonical(value)) <= 64 * 1024, "runner observation exceeds summary budget")
    p = gate.open_envelope(value, RUNNER, pin)
    gate.fields(p, ("plan_sha256", "side", "declared_run_id", "declared_run_attempt", "native_merge_identity",
                    "source_tree_sha256", "source_date_epoch", "build_lock_sha256", "build_wheel_roster_sha256",
                    "build_environment_sha256", "build_toolchain_boundary", "selected_build_tool_boundary_observations_exact",
                    "application_wheel", "private_custody_required", *FLAGS, "limitations"))
    same(p["side"], side, "runner side differs")
    same(p["plan_sha256"], plan_pin, "runner plan pin differs")
    for key in ("declared_run_id", "declared_run_attempt", "source_date_epoch",
                "build_lock_sha256", "build_wheel_roster_sha256"):
        same(p[key], plan[key], "runner scope differs: " + key)
    s = plan["spec"]
    identity = s["ci_plan"]["identity"]
    same(p["native_merge_identity"], {"commit": identity["checkout_sha"], "tree": identity["checkout_tree_sha"],
                                       "parents": [identity["base_sha"], identity["head_sha"]]}, "runner merge differs")
    same(p["source_tree_sha256"], s["checkout_complete_tree_sha256"], "runner native source tree differs")
    gate._digest(p["build_environment_sha256"])
    gate.require(p["selected_build_tool_boundary_observations_exact"] is True and p["private_custody_required"] is True
                 and all(p[k] is False for k in FLAGS), "runner claims unestablished authority or observations")
    same(p["limitations"], list(LIMITATIONS), "runner limitations differ")
    t = gate.fields(p["build_toolchain_boundary"], ("report_sha256", "wheel_count", "wheel_distribution_inventory_sha256",
        "installed_member_roster_sha256", "expected_site_member_count", "installed_member_state_counts",
        "installed_root_state_counts", "unverified_installer_metadata_count", "unverified_bytecode_count",
        "unverified_non_site_scheme_count", "observed_startup_hook_count"))
    for key in ("report_sha256", "wheel_distribution_inventory_sha256", "installed_member_roster_sha256"):
        gate._digest(t[key])
    for key in ("wheel_count", "expected_site_member_count", "unverified_installer_metadata_count",
                "unverified_bytecode_count", "unverified_non_site_scheme_count", "observed_startup_hook_count"):
        _nonnegative(t[key])
    same(t["wheel_count"], len(plan["build_version_roster"]), "runner tool wheel denominator differs")
    states = _summary_counts(t["installed_member_state_counts"], ("exact_wheel_bytes", "unverified_installer_metadata",
                                                                   "unverified_bytecode"))
    roots = _summary_counts(t["installed_root_state_counts"], ("approved_namespace",))
    gate.require(states.get("exact_wheel_bytes", 0) > 0 and roots.get("approved_namespace", 0) > 0,
                 "runner selected build tool payload empty")
    same(states.get("unverified_installer_metadata", 0), t["unverified_installer_metadata_count"],
         "runner installer metadata denominator differs")
    same(states.get("unverified_bytecode", 0), t["unverified_bytecode_count"], "runner bytecode denominator differs")
    w = gate.fields(p["application_wheel"], ("filename", "archive", "logical_member_count", "logical_member_roster_sha256",
                                            "selected_zip_metadata_sha256", "selected_source_state_counts",
                                            "source_payload_matches"))
    name = app._path(w["filename"])
    gate.require("/" not in name and name.startswith("clinical_ai_eval-") and name.endswith(".whl"),
                 "runner application wheel identity differs")
    archive = gate.fields(w["archive"], ("sha256", "bytes"))
    gate._digest(archive["sha256"])
    gate.require(type(archive["bytes"]) is int and 0 < archive["bytes"] <= app.MAX_TOTAL_BYTES,
                 "invalid runner application archive length")
    for key in ("logical_member_roster_sha256", "selected_zip_metadata_sha256"):
        gate._digest(w[key])
    gate.require(0 < _nonnegative(w["logical_member_count"]) <= app.MAX_FILES, "invalid logical member count")
    counts = _summary_counts(w["selected_source_state_counts"], ("exact_source_blob", "changed_wheel_file",
                                                                 "missing_wheel_file", "unexpected_wheel_file"))
    gate.require(counts and sum(counts.values()) <= 2 * app.MAX_FILES, "invalid source observation denominator")
    expected = all(state == "exact_source_blob" or not count for state, count in counts.items())
    same(w["source_payload_matches"], expected, "runner application source summary differs")
    gate.require(counts.get("exact_source_blob", 0) <= w["logical_member_count"], "runner source count exceeds wheel members")
    return p


def compare(plan, plan_pin, lock, lock_pin, first, first_pin, second, second_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private cross-runner comparison required")
    p = check_plan(plan, plan_pin, lock, lock_pin)
    gate.require(first_pin != second_pin, "distinct runner observations required")
    a, b = (validate_runner(value, pin, p, plan_pin, side)
            for value, pin, side in ((first, first_pin, "first"), (second, second_pin, "second")))
    fields = ("build_environment_sha256", "build_toolchain_boundary", "application_wheel")
    differences = [key for key in fields if gate.canonical(a[key]) != gate.canonical(b[key])]
    left, right = a["application_wheel"], b["application_wheel"]
    archive = left["archive"] == right["archive"] and left["filename"] == right["filename"]
    logical = left["logical_member_roster_sha256"] == right["logical_member_roster_sha256"]
    metadata = left["selected_zip_metadata_sha256"] == right["selected_zip_metadata_sha256"]
    gate.require(not archive or (logical and metadata and left["logical_member_count"] == right["logical_member_count"]),
                 "identical archive commitment has contradictory member or metadata commitments")
    both_sources = left["source_payload_matches"] is True and right["source_payload_matches"] is True
    return gate.seal(REPORT, {"plan_sha256": plan_pin, "build_lock_sha256": lock_pin,
        "declared_run_id": p["declared_run_id"], "declared_run_attempt": p["declared_run_attempt"],
        "source_tree_sha256": p["spec"]["checkout_complete_tree_sha256"],
        "runner_report_pins": {"first": first_pin, "second": second_pin},
        "differences": differences, "observed_build_environments_exact": a["build_environment_sha256"] == b["build_environment_sha256"],
        "selected_toolchain_boundary_observations_exact": a["build_toolchain_boundary"] == b["build_toolchain_boundary"],
        "application_archive_commitments_exact": archive, "logical_member_commitments_exact": logical,
        "selected_zip_metadata_commitments_exact": metadata, "both_selected_source_observations_positive": both_sources,
        "first_application_wheel": left, "second_application_wheel": right,
        "selected_cross_runner_reproduction_observed": not differences and both_sources,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "compare"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("spec", "spec-sha256", "lock", "lock-sha256", "plan", "plan-sha256", "repository", "side",
                 "wheelhouse", "installed", "before-tool-report", "before-tool-sha256", "before-environment",
                 "after-environment", "wheel", "wheel-sha256", "first", "first-sha256", "second", "second-sha256"):
        parser.add_argument("--" + name)
    for name in ("source-date-epoch", "run-id", "run-attempt"):
        parser.add_argument("--" + name, type=int)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody and args.lock and args.lock_sha256,
                     "exact private lock and explicit authorization required")
        locations = (args.spec, args.lock, args.plan, args.repository, args.wheelhouse, args.installed,
                     args.before_tool_report, args.before_environment, args.after_environment,
                     args.wheel, args.first, args.second)
        out = private._target(args.output, *[x for x in locations if x is not None])
        lock = gate.read_json(args.lock)
        if args.action == "freeze":
            gate.require(args.spec and args.spec_sha256 and args.source_date_epoch is not None
                         and args.run_id is not None and args.run_attempt is not None
                         and all(x is None for x in locations[2:]), "freeze requires only pinned source, lock and run scope")
            result = freeze(gate.read_json(args.spec), args.spec_sha256, lock, args.lock_sha256,
                            args.source_date_epoch, args.run_id, args.run_attempt)
        elif args.action == "capture":
            gate.require(all(locations[2:10]) and args.plan_sha256 and args.side and args.before_tool_sha256
                         and args.wheel_sha256 and args.run_id is not None and args.run_attempt is not None
                         and args.spec is None and args.first is None and args.second is None,
                         "capture requires exact stopped build inputs")
            result = capture(args.repository, gate.read_json(args.plan), args.plan_sha256, lock, args.lock_sha256,
                args.side, args.run_id, args.run_attempt, args.wheelhouse, args.installed,
                gate.read_json(args.before_tool_report), args.before_tool_sha256,
                gate.read_json(args.before_environment), gate.read_json(args.after_environment),
                args.wheel, args.wheel_sha256, authorized=True)
        else:
            gate.require(args.plan and args.plan_sha256 and args.first and args.first_sha256 and args.second
                         and args.second_sha256 and args.spec is None and all(x is None for x in locations[3:10]),
                         "comparison requires distinct pinned runner reports")
            result = compare(gate.read_json(args.plan), args.plan_sha256, lock, args.lock_sha256,
                             gate.read_json(args.first), args.first_sha256, gate.read_json(args.second),
                             args.second_sha256, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private pinned cross-runner observation refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
