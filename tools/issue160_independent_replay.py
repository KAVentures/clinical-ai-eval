"""Independent local replay of selected issue #160 release payloads.

Use a trusted reviewer toolchain, independently retained evidence pins, and
stopped IT-controlled installations. No candidate code or CI is executed.
This does not authenticate the original runner or approve clinical deployment.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__:
    from . import issue160_ci_evidence as ci
    from . import issue160_integration_gate as gate
    from . import issue160_release_evidence as combined
    from . import issue160_payload_receipts as receipts
    from . import issue160_release_payload as app
    from . import issue160_dependency_payload as dep
else:
    import issue160_ci_evidence as ci
    import issue160_integration_gate as gate
    import issue160_release_evidence as combined
    import issue160_payload_receipts as receipts
    import issue160_release_payload as app
    import issue160_dependency_payload as dep

SCHEMA = "issue160-independent-release-replay/1"
PROFILES = receipts.PROFILES
KINDS = ("application", "dependencies")
EXCLUDED_STATES = frozenset(("unverified_installer_metadata", "unverified_bytecode"))
FLAGS = ("original_runner_bytes_independently_observed", "original_runner_identity_attested",
         "installed_runtime_integrity_verified", "publisher_authenticity_verified",
         "full_repository_ci_independently_reproduced", "software_supply_chain_safety_established",
         "clinical_validation", "production_approved", "merge_authorized", "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(left, right, message):
    receipts.same(left, right, message)


def local_merge_identity(repository, identity):
    """Verify the pinned commit, parent order and tree without changing HEAD."""
    git = gate.Git(repository)
    require(git.object_format == "sha1", "exact Git SHA-1 checkout required")
    commit = git.commit(identity["checkout_sha"])
    raw = git._run("cat-file", "commit", commit)
    header, separator, _ = raw.partition(b"\n\n")
    require(bool(separator), "invalid pinned merge object")
    lines = header.split(b"\n")
    trees = [line[5:].decode("ascii") for line in lines if line.startswith(b"tree ")]
    parents = [line[7:].decode("ascii") for line in lines if line.startswith(b"parent ")]
    same(trees, [identity["checkout_tree_sha"]], "local merge tree differs")
    same(parents, [identity["base_sha"], identity["head_sha"]], "local merge parents differ")
    for value in trees + parents:
        gate._oid(value, "sha1")
    # The original merge object is sufficient to bind its parent identifiers.
    # The selected source rows are separately read through the native tool.
    return {"commit": commit, "tree": trees[0], "parents": parents}


def _directory(value):
    path = Path(value).absolute()
    require(not path.is_symlink() and path.is_dir(), "existing nonlinked review directory required")
    return path.resolve(strict=True)


def _overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


def local_roots(repository, profiles):
    """Require isolated locations; no same-dir or parent/child substitution."""
    gate.fields(profiles, PROFILES)
    roots = {"repository": _directory(repository)}
    for profile in PROFILES:
        entry = gate.fields(profiles[profile], ("bundle", "installed"))
        for kind in ("bundle", "installed"):
            path = _directory(entry[kind])
            require(not any(_overlaps(path, previous) for previous in roots.values()),
                    "review roots must be distinct and nonoverlapping")
            roots[profile + "_" + kind] = path
    return roots


def _installed_projection(rows):
    if rows is None:
        return None
    # A missing required RECORD, altered stable file or unexpected file is
    # never excluded. Only the native explicitly unverified states are omitted.
    return [row for row in rows if row["state"] not in EXCLUDED_STATES]


def _root_projection(roots):
    if roots is None:
        return None
    # Bootstrap root contents are not traversed by the native comparison.
    # Keep any named startup hook regardless of bootstrap classification.
    return [row for row in roots if row["state"] != "unverified_bootstrap_root" or row["startup_hook_name"]]


def stable_projection(kind, payload):
    """Only called on receipts validated by the native consistency validator."""
    common = {"release_id": payload["release_id"], "source_commit": payload["source_commit"],
              "installed_rows": _installed_projection(payload["installed_rows"])}
    if kind == "application":
        keys = ("source_tree_sha256", "wheel_filename", "wheel_sha256", "source_rows",
                "source_payload_matches", "installed_stable_payload_matches")
    elif kind == "dependencies":
        keys = ("target", "distributions", "non_site_scheme_members", "approved_stable_site_payload_matches")
        common["installed_roots"] = _root_projection(payload["installed_roots"])
    else:
        raise gate.GateError("unsupported replay receipt kind")
    common.update({key: payload[key] for key in keys})
    return common


def _count_unverified(kind, payload):
    keys = ["unverified_installer_metadata_count", "unverified_bytecode_count"]
    if kind == "dependencies":
        keys.extend(("unverified_bootstrap_root_count", "unverified_non_site_scheme_count",
                     "observed_startup_hook_count"))
    return {key: payload[key] for key in keys}


def _positive(kind, payload):
    if kind == "application":
        return (payload["source_payload_matches"] is True and
                payload["installed_stable_payload_matches"] is True)
    return payload["approved_stable_site_payload_matches"] is True


def compare_receipt(kind, historical, local, source, release_id):
    """Classify exact replay, stable agreement, divergence or absent history."""
    require(kind in KINDS, "unknown receipt kind")
    validate = receipts.validate_application if kind == "application" else receipts.validate_dependencies
    now = validate(local, source, release_id)
    right = stable_projection(kind, now)
    result = {"historical_receipt_sha256": None, "local_receipt_sha256": local["sha256"],
              "historical_stable_projection_sha256": None, "local_stable_projection_sha256": gate.digest(right),
              "historical_selected_comparison_positive": None,
              "local_selected_comparison_positive": _positive(kind, now),
              "historical_unverified_counts": None, "local_unverified_counts": _count_unverified(kind, now),
              "changed_projection_fields": None, "state": "historical_receipt_missing"}
    if historical is None:
        return result
    before = validate(historical, source, release_id)
    left = stable_projection(kind, before)
    changed = sorted(key for key in left if gate.canonical(left[key]) != gate.canonical(right[key]))
    exact = gate.canonical(historical) == gate.canonical(local)
    result.update(historical_receipt_sha256=historical["sha256"],
                  historical_stable_projection_sha256=gate.digest(left),
                  historical_selected_comparison_positive=_positive(kind, before),
                  historical_unverified_counts=_count_unverified(kind, before),
                  changed_projection_fields=changed,
                  state="exact_receipt_reproduced" if exact else (
                      "stable_projection_reproduced" if not changed else "selected_projection_diverged"))
    return result


def reconcile(historical, local, identity, release_ids):
    """Reapply both receipt validators and compare each independently observed pair."""
    source = identity["checkout_sha"]
    old = receipts.assess(historical, source, release_ids)
    current = receipts.assess(local, source, release_ids)
    same(set(local) == set(receipts.REPORT_NAMES), True, "complete local receipt roster required")
    rows = []
    blockers = ["historical_payload:" + value for value in old["payload"]["blockers"]]
    blockers.extend("local_payload:" + value for value in current["payload"]["blockers"])
    for profile in PROFILES:
        for kind in KINDS:
            name = profile + "-" + kind + ".json"
            row = compare_receipt(kind, historical.get(name), local[name], source, release_ids[profile])
            row.update(profile=profile, kind=kind)
            rows.append(row)
            if row["state"] not in ("exact_receipt_reproduced", "stable_projection_reproduced"):
                blockers.append("receipt_replay:" + name + ":" + row["state"])
            if row["local_selected_comparison_positive"] is not True:
                blockers.append("local_selected_comparison_not_positive:" + name)
    return {"historical_consistency_sha256": old["sha256"], "local_consistency_sha256": current["sha256"],
            "receipt_comparisons": rows, "blockers": blockers,
            "all_receipts_exactly_reproduced": all(r["state"] == "exact_receipt_reproduced" for r in rows),
            "all_selected_projections_reproduced": not blockers}


def capture(repository, profiles, combined_report, combined_pin, plan, plan_pin,
            run, jobs, artifacts, installed_archive=None, payload_archive=None):
    """Replay pinned historical evidence and fresh local bytes with separate scopes."""
    roots = local_roots(repository, profiles)
    historical = combined.verify(combined_report, combined_pin, plan, plan_pin, run, jobs,
                                 artifacts, installed_archive, payload_archive)
    p = historical["payload"]
    identity = p["identity"]
    release_ids = p["release_ids"]
    merge = local_merge_identity(roots["repository"], identity)
    old_reports = {} if payload_archive is None else receipts.read_archive(
        payload_archive, p["payload_artifact"]["archive_sha256"])
    local = {}
    for profile in PROFILES:
        bundle = roots[profile + "_bundle"]
        installed = roots[profile + "_installed"]
        release = release_ids[profile]
        local[profile + "-application.json"] = app.capture(roots["repository"], bundle, release,
                                                           identity["checkout_sha"], installed)
        local[profile + "-dependencies.json"] = dep.capture(bundle, release, installed)
    comparison = reconcile(old_reports, local, identity, release_ids)
    if p["payload_consistency_report"] is not None:
        same(comparison["historical_consistency_sha256"], p["payload_consistency_report"]["sha256"],
             "historical payload assessment differs from original combined report")
    blockers = ["historical_ci:" + item for item in p["blockers"]] + comparison["blockers"]
    result = gate.seal(SCHEMA, {"combined_plan_sha256": plan_pin, "combined_report_sha256": combined_pin,
                               "identity": identity, "release_ids": release_ids, "local_merge": merge,
                               "local_source_and_selected_installed_comparisons_executed": True,
                               "historical_combined_evidence_observed": p["required_combined_evidence_observed"],
                               "comparison": comparison, "blockers": blockers,
                               "required_local_and_historical_evidence_observed": not blockers,
                               **{key: False for key in FLAGS}})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "independent replay report exceeds limit")
    return result


def verify(report, pin, *args):
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*args)
    same(report, result, "independent replay report differs")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "core-bundle", "core-installed", "signing-bundle", "signing-installed",
                 "combined-report", "combined-report-sha256", "plan", "plan-sha256", "run", "jobs", "artifacts", "output"):
        parser.add_argument("--" + name, required=True)
    for name in ("installed-archive", "payload-archive", "verify-report", "report-sha256"):
        parser.add_argument("--" + name)
    a = parser.parse_args(argv)
    try:
        require(bool(a.verify_report) == bool(a.report_sha256), "report and independent pin required together")
        profiles = {profile: {kind: getattr(a, profile + "_" + kind) for kind in ("bundle", "installed")}
                    for profile in PROFILES}
        roots = local_roots(a.repository, profiles)
        output = Path(a.output).resolve()
        require(not any(output == root or root in output.parents for root in roots.values()),
                "write replay report outside inspected roots")
        args = (a.repository, profiles, gate.read_json(a.combined_report), a.combined_report_sha256,
                gate.read_json(a.plan), a.plan_sha256, gate.read_json(a.run), gate.read_json(a.jobs),
                gate.read_json(a.artifacts), ci._archive_bytes(a.installed_archive) if a.installed_archive else None,
                receipts.archive_bytes(a.payload_archive) if a.payload_archive else None)
        result = verify(gate.read_json(a.verify_report), a.report_sha256, *args) if a.verify_report else capture(*args)
        gate.write_json(a.output, result)
        print(result["sha256"])
        return 0 if result["payload"]["required_local_and_historical_evidence_observed"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Independent release replay unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
