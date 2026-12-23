"""Replay the native evidence behind a bounded, explicitly ordered candidate history.

The existing history tool compares pinned summaries. This operator wrapper
requires the private native input package for every summary, replays the
canonical combined assessor, and only then computes the same history and
manual worklist. It does not authenticate provider exports or perform
independent clinical studies. Every earlier result remains historical.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_candidate_history as history
from . import issue160_candidate_review_worklist as worklist
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-native-replay-history-plan/1"
REPORT = "issue160-native-replay-history/1"
EXTENSION = "issue160-native-replay-history-extension/1"
MAX_PACKAGES = 12
MAX_TOTAL_PACKAGE_BYTES = 768 * 1024 * 1024
FLAGS = tuple(sorted(set(history.FLAGS) | set(worklist.FLAGS) | set(bundle.FLAGS) | {
    "provider_chronology_authenticated",
    "full_ci_execution_independently_reproduced",
    "independent_review_completed",
    "requirements_closed",
}))
LIMITATIONS = (
    "The declared order is independently pinned by the operator, not provider chronology.",
    "All native combined assessments are recomputed from their retained private packages.",
    "This replays software evidence receipts and local Git identity, not original runner execution or clinical studies.",
    "The newest declared observation alone determines reported completeness.",
    "No review, supersession, merge, or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _records(rows):
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_PACKAGES,
                 "bounded ordered private package roster required")
    result, packages, observations, manifests = [], set(), set(), set()
    for row in rows:
        gate.fields(row, ("manifest_sha256", "package_sha256", "combined_observation_sha256"))
        for key in row:
            gate._digest(row[key])
        pp, op, mp = row["package_sha256"], row["combined_observation_sha256"], row["manifest_sha256"]
        gate.require(pp not in packages and op not in observations and mp not in manifests,
                     "duplicate package, manifest or combined observation pin")
        packages.add(pp)
        observations.add(op)
        manifests.add(mp)
        result.append(dict(row))
    return result


def freeze(scope, rows):
    """Pin ordered exact package bytes, manifest and native observation commitments."""
    rows = _records(rows)
    scope = history._scope(scope)
    native = history.freeze(scope, [row["combined_observation_sha256"] for row in rows])
    return gate.seal(PLAN, {
        "scope": scope,
        "package_roster": rows,
        "canonical_history_plan": native,
        "canonical_history_plan_sha256": native["sha256"],
        "private_custody_required": True,
    })


def _plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("scope", "package_roster", "canonical_history_plan",
                    "canonical_history_plan_sha256", "private_custody_required"))
    gate.require(p["private_custody_required"] is True, "private custody plan required")
    same(value, freeze(p["scope"], p["package_roster"]), "native history plan does not reproduce")
    return p


def _directory_reader(directory, rows):
    """Stream exact package bytes under one bounded roster observation.

    Retain only identities and paths between reads, never the full
    collection. The native preflight and replay still check every pin.
    """
    root = Path(directory)
    expected = ["package-%03d.zip" % i for i in range(1, len(rows) + 1)]
    entries, before = bundle._capture_directory(root, expected, label="history package")
    gate._preflight_directory_bytes(before, dict.fromkeys(expected, bundle.MAX_PACKAGE),
                                    MAX_TOTAL_PACKAGE_BYTES)
    sizes = {name: info[4] for name, info in before[1]}

    def read(index):
        gate.require(type(index) is int and 0 <= index < len(expected),
                     "private history package index differs")
        name = expected[index]
        raw = bundle._read_regular(entries[name], sizes[name])
        gate.require(len(raw) == sizes[name], "private history package size changed")
        return raw

    def confirm():
        bundle._confirm_directory(root, expected, before, label="history package")

    return read, confirm


def _preflight(read_package, rows):
    """Check all independent byte commitments before any local Git replay.

    Read sequentially; do not retain all private packages in memory.
    Recheck the exact byte commitment again when performing native replay
    to prevent a changed file being used after preflight.
    """
    total = 0
    sizes = []
    for index, row in enumerate(rows):
        raw = read_package(index)
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= bundle.MAX_PACKAGE,
                     "invalid private history package")
        total += len(raw)
        gate.require(total <= MAX_TOTAL_PACKAGE_BYTES, "aggregate native history package limit exceeded")
        same(bundle._sha(raw), row["package_sha256"], "private history package digest differs")
        sizes.append(len(raw))
    return total, tuple(sizes)


def capture(repository, plan, plan_pin, read_package, *, authorized=False):
    gate.require(authorized is True, "explicit private history replay authorization required")
    p = _plan(plan, plan_pin)
    roster = p["package_roster"]
    total, sizes = _preflight(read_package, roster)
    observations = []
    summaries = []
    total_observation_bytes = 0
    for position, row in enumerate(roster, 1):
        raw = read_package(position - 1)
        # A caller-supplied reader is invoked twice. Enforce the observed
        # type and exact per-package length before hashing the second read.
        gate.require(isinstance(raw, bytes) and len(raw) == sizes[position - 1],
                     "private history package changed after preflight")
        same(bundle._sha(raw), row["package_sha256"], "private history package changed after preflight")
        receipt = bundle.replay(repository, raw, row["manifest_sha256"], authorized=True,
                                expected_package_sha256=row["package_sha256"])
        q = gate.open_envelope(receipt, bundle.REPORT, receipt["sha256"])
        gate.require(q["native_assessment_recomputed"] is True and
                     all(q[key] is False for key in bundle.FLAGS), "native replay authority or state differs")
        history._same_scope(p["scope"], q["identity"])
        # A previous observation is an input commitment, not a caller's
        # assertion. Require its exact native replay, not an after-the-fact
        # digest calculated from an uncommitted newly generated assessment.
        gate.require(q["retained_observation_reproduced"] is True,
                     "native history requires a retained independently pinned observation")
        same(q["previous_combined_observation_sha256"], row["combined_observation_sha256"],
             "history package retained observation pin differs")
        same(q["native_combined_observation_sha256"], row["combined_observation_sha256"],
             "history native replay output pin differs")
        observation = q["native_combined_observation"]
        same(observation["sha256"], row["combined_observation_sha256"],
             "native observation envelope pin differs")
        total_observation_bytes += len(gate.canonical(observation))
        gate.require(total_observation_bytes <= history.MAX_TOTAL_INPUT_BYTES,
                     "native history observation budget exceeded")
        observations.append(observation)
        summaries.append({
            "position": position,
            "package_sha256": row["package_sha256"],
            "manifest_sha256": row["manifest_sha256"],
            "native_combined_observation_sha256": row["combined_observation_sha256"],
            "native_replay_report_sha256": receipt["sha256"],
            "identity": q["identity"],
            "native_assessment_recomputed": True,
            "retained_observation_reproduced": True,
            "ci_export_provenance_replayed": q["ci_export_provenance_replayed"],
            "supplied_archives": q["supplied_archives"],
            "reported_observation_complete": q["reported_observation_complete"],
        })
        # Keep only the small native observation and projected receipt
        # summary, not the package bytes or entire replay wrapper.
        del raw, receipt, q
    native = history.capture(repository, p["canonical_history_plan"],
                             p["canonical_history_plan_sha256"], observations)
    manual = worklist._project(native)
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "scope": p["scope"],
        "package_count": len(roster),
        "aggregate_package_bytes": total,
        "native_replay_observations": summaries,
        "all_declared_native_assessments_recomputed": True,
        "all_declared_retained_observations_reproduced": True,
        "canonical_history_sha256": native["sha256"],
        "canonical_history": native,
        "manual_worklist_sha256": manual["sha256"],
        "manual_worklist": manual,
        "latest_observation_complete": native["payload"]["latest_observation_complete"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "native history report exceeds limit")
    return result


def capture_directory(repository, plan, plan_pin, directory, *, authorized=False):
    gate.require(authorized is True, "explicit private history replay authorization required")
    p = _plan(plan, plan_pin)
    read, confirm = _directory_reader(directory, p["package_roster"])
    result = capture(repository, plan, plan_pin, read, authorized=True)
    confirm()
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private history replay authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture_directory(*inputs, authorized=True)
    same(report, result, "native replay history does not reproduce")
    return result


def _extension_plans(prior_plan, prior_plan_pin, current_plan, current_plan_pin):
    old = _plan(prior_plan, prior_plan_pin)
    new = _plan(current_plan, current_plan_pin)
    same(old["scope"], new["scope"], "native history extension scope differs")
    count = len(old["package_roster"])
    gate.require(len(new["package_roster"]) > count, "native history extension must append packages")
    same(old["package_roster"], new["package_roster"][:count],
         "native history extension changes retained package prefix")
    old_canonical = old["canonical_history_plan"]["payload"]
    new_canonical = new["canonical_history_plan"]["payload"]
    same(old_canonical["scope"], new_canonical["scope"], "canonical history extension scope differs")
    same(old_canonical["observation_sha256"], new_canonical["observation_sha256"][:count],
         "canonical history extension changes retained observation prefix")
    return old, new, count


def extend(repository, prior, prior_pin, prior_plan, prior_plan_pin,
           current_plan, current_plan_pin, read_package, *, authorized=False):
    """Replay the whole historical prefix and prove the append is exact.

    A retained package commitment includes bytes, manifest, and prior
    native observation. A matching summary is insufficient if any of those
    commitments changed. Do not silently rewrite corrected historical
    inputs; create and independently review a separate history instead.
    """
    gate.require(authorized is True, "explicit private history replay authorization required")
    old, new, count = _extension_plans(prior_plan, prior_plan_pin, current_plan, current_plan_pin)
    retained = gate.open_envelope(prior, REPORT, prior_pin)
    same(retained["plan_sha256"], prior_plan_pin, "retained native history belongs to different plan")
    same(retained["scope"], old["scope"], "retained native history scope differs")
    same(retained["package_count"], count, "retained native history package count differs")
    gate.require(all(retained[key] is False for key in FLAGS), "retained native history claims unestablished authority")
    # Check every byte commitment before replaying either the old history
    # or the expanded one. The new capture also checks the bytes again.
    _preflight(read_package, new["package_roster"])
    replayed = capture(repository, prior_plan, prior_plan_pin, read_package, authorized=True)
    same(replayed, prior, "retained native history does not reproduce")
    current = capture(repository, current_plan, current_plan_pin, read_package, authorized=True)
    now = current["payload"]
    before = retained["native_replay_observations"]
    after = now["native_replay_observations"]
    same(before, after[:count], "native replay extension changes earlier replay receipts")
    # The canonical history is already recomputed from native observations
    # by capture. Check its ordered prefix, not its aggregate blocker
    # history, which correctly changes as more observations arrive.
    prior_native = retained["canonical_history"]["payload"]
    next_native = now["canonical_history"]["payload"]
    same(prior_native["observation_sha256"], next_native["observation_sha256"][:count],
         "canonical observation history prefix differs")
    same(prior_native["observations"], next_native["observations"][:count],
         "canonical observation rows differ in preserved prefix")
    same(prior_native["transitions"], next_native["transitions"][:count - 1],
         "canonical transition rows differ in preserved prefix")
    result = gate.seal(EXTENSION, {
        "prior_plan_sha256": prior_plan_pin,
        "prior_history_sha256": prior_pin,
        "current_plan_sha256": current_plan_pin,
        "current_history_sha256": current["sha256"],
        "prior_canonical_history_sha256": retained["canonical_history_sha256"],
        "current_canonical_history_sha256": now["canonical_history_sha256"],
        "prior_package_count": count,
        "appended_package_count": len(new["package_roster"]) - count,
        "preserved_native_replay_receipt_sha256": [row["native_replay_report_sha256"] for row in before],
        "retained_prefix_independently_recomputed": True,
        "current_history": current,
        "latest_observation_complete": now["latest_observation_complete"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "native history extension exceeds limit")
    return result


def extend_directory(repository, prior, prior_pin, prior_plan, prior_plan_pin,
                     current_plan, current_plan_pin, directory, *, authorized=False):
    gate.require(authorized is True, "explicit private history replay authorization required")
    _, new, _ = _extension_plans(prior_plan, prior_plan_pin, current_plan, current_plan_pin)
    read, confirm = _directory_reader(directory, new["package_roster"])
    result = extend(repository, prior, prior_pin, prior_plan, prior_plan_pin,
                    current_plan, current_plan_pin, read, authorized=True)
    confirm()
    return result


def verify_extension(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private history replay authorization required")
    gate.open_envelope(report, EXTENSION, pin)
    result = extend_directory(*inputs, authorized=True)
    same(report, result, "native replay history extension does not reproduce")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("freeze")
    for key in ("scope", "roster", "output"):
        init.add_argument("--" + key, required=True)
    for action in ("capture", "verify", "extend", "verify-extension"):
        command = sub.add_parser(action)
        for key in ("repository", "plan", "plan-sha256", "packages", "output"):
            command.add_argument("--" + key, required=True)
        if action in ("extend", "verify-extension"):
            for key in ("prior", "prior-sha256", "prior-plan", "prior-plan-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("verify", "verify-extension"):
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for cmd in sub.choices.values():
        cmd.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "freeze":
            target = bundle._target(a.output)
            result = freeze(gate.read_json(a.scope), gate.read_json(a.roster))
        else:
            target = bundle._target(a.output, a.repository, a.packages)
            plan = gate.read_json(a.plan)
            inputs = (a.repository, plan, a.plan_sha256, a.packages)
            if a.action == "capture":
                result = capture_directory(*inputs, authorized=a.confirm_private_custody)
            elif a.action == "verify":
                result = verify(gate.read_json(a.report), a.report_sha256, *inputs,
                                authorized=a.confirm_private_custody)
            else:
                extension = (a.repository, gate.read_json(a.prior), a.prior_sha256,
                             gate.read_json(a.prior_plan), a.prior_plan_sha256,
                             plan, a.plan_sha256, a.packages)
                result = (extend_directory(*extension, authorized=a.confirm_private_custody)
                          if a.action == "extend" else
                          verify_extension(gate.read_json(a.report), a.report_sha256, *extension,
                                           authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        if a.action == "freeze":
            return 0
        return 0 if result["payload"]["latest_observation_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Native replay history unavailable; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
