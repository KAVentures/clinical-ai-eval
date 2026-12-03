"""Reconcile independently retained provider scope across native candidate PRs.

The native acceptance comparison and provider roster assessor are the
authoritative replays. This adapter joins their exact identities. Provider
observations are historical and may be inconsistent, incomplete or adverse.
Neither a vanished PR nor a closed/merged PR proves source preservation.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_cross_pr_native_acceptance as native
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_roster as provider

PLAN = "issue160-cross-pr-provider-review-plan/1"
REPORT = "issue160-cross-pr-provider-review/1"
PIN_FIELDS = ("plan_sha256", "observation_sha256", "export_sha256")
MAX_PROVIDER_BYTES = 192 * 1024 * 1024
MAX_ROWS = 2 * provider.MAX_DETAILS
ROLES = ("candidate", "declared_dependency", "unclassified_open", "not_observed")
FLAGS = tuple(sorted(set(native.FLAGS) | set(provider.FLAGS) | {
    "historical_provider_scope_transferred", "historical_provider_blocker_resolved",
    "current_provider_scope_independently_approved", "unclassified_prs_approved",
    "provider_id_authenticity_established", "historical_review_obligation_closed",
}))
LIMITATIONS = (
    "Both canonical provider exports and both native acceptance packages are independently pinned and replayed.",
    "Matching retained provider listings do not establish atomicity, live completeness or authenticity.",
    "PR numbers and consistent reported database IDs are navigation identities, not authentication.",
    "Candidate, declared dependency, unclassified open PR and not-observed roles remain separate.",
    "The same blocker label in different candidates is not necessarily the same review obligation.",
    "Omission, closure, merged metadata, or disappearance of a blocker does not establish source preservation or resolution.",
    "Refreshed provider rosters remain unapproved proposals; no notes or evidence are migrated.",
    "No review, requirement, merge, supersession, clinical or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _pins(value):
    gate.fields(value, PIN_FIELDS)
    return {name: gate._digest(value[name]) for name in PIN_FIELDS}


def freeze(native_plan_pin, acceptance_pin, previous, current):
    a, b = _pins(previous), _pins(current)
    # Provider plans and observations bind distinct candidate identity.
    # An identical export is legitimate: both candidates may be present
    # in the same complete retained listing and detail walk.
    for name in ("plan_sha256", "observation_sha256"):
        gate.require(a[name] != b[name], "distinct provider candidate commitments required")
    return gate.seal(PLAN, {
        "native_plan_sha256": gate._digest(native_plan_pin),
        "native_acceptance_sha256": gate._digest(acceptance_pin),
        "previous_provider": a, "current_provider": b,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("native_plan_sha256", "native_acceptance_sha256", "previous_provider",
                    "current_provider", "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                       p["previous_provider"], p["current_provider"]), "provider review plan differs")
    return p


def _provider_input(value, pins, desc, roster):
    gate.require(isinstance(value, (tuple, list)) and len(value) == 3,
                 "exact provider plan, observation and export required")
    plan, report, export = value
    p = provider.check_plan(plan, pins["plan_sha256"], roster, desc["dependency_roster_sha256"])
    same(p["identity"], desc["identity"], "provider and native candidate identity differ")
    r = gate.open_envelope(report, provider.REPORT, pins["observation_sha256"])
    gate.require(isinstance(r, dict) and all(key in r for key in
                 ("identity", "plan_sha256", "roster_sha256", "provider_export_sha256", *provider.FLAGS)),
                 "invalid retained provider observation header")
    same(r["identity"], desc["identity"], "provider observation identity differs")
    same(r["plan_sha256"], pins["plan_sha256"], "provider observation plan pin differs")
    same(r["roster_sha256"], desc["dependency_roster_sha256"], "provider observation roster differs")
    same(r["provider_export_sha256"], pins["export_sha256"], "provider export commitment differs")
    gate.require(all(r[key] is False for key in provider.FLAGS), "provider observation claims authority")
    return provider.verify(report, pins["observation_sha256"], plan, pins["plan_sha256"],
                           roster, desc["dependency_roster_sha256"], export, pins["export_sha256"])


def _snapshot(report):
    p = report["payload"]
    rows = {}

    def add(number, role, observation, frozen, blockers, exact):
        gate.require(number not in rows, "duplicate provider review subject")
        same(number, observation["number"], "provider observation number differs")
        rows[number] = {
            "role": role, "number": number, "frozen_dependency": frozen,
            "observation": observation, "scope_blockers": blockers,
            "exact_scope_metadata_observed": exact,
        }

    c = p["candidate"]
    add(c["number"], "candidate", c["observation"], None, c["blockers"],
        c["exact_candidate_identity_observed"])
    for dep in p["declared_dependencies"]:
        add(dep["number"], "declared_dependency", dep["observation"], dep["frozen"],
            dep["blockers"], dep["exact_open_metadata_observed"])
    for row in p["unclassified_open_prs"]:
        add(row["number"], "unclassified_open", row, None,
            row["collection_blockers"] + ["unclassified_open_pr"], False)
    gate.require(len(rows) <= provider.MAX_DETAILS, "provider review roster exceeds limit")
    same(sorted(n for n, row in rows.items() if row["role"] == "unclassified_open"),
         sorted(row["number"] for row in p["unclassified_open_prs"]), "unclassified roster differs")
    return rows


def _identities(*snapshots):
    # Canonical provider replay checks ID consistency within each export;
    # ensure the two independently replayed exports do not contradict that
    # mapping across scopes either. Missing metadata remains unavailable.
    indexes = []
    for snapshot in snapshots:
        for slot in ("before", "after", "detail"):
            index = {}
            for n, row in snapshot.items():
                metadata = row["observation"][slot]
                if metadata is not None:
                    same(n, metadata["number"], "provider metadata subject differs")
                    index[n] = metadata
            indexes.append(index)
    provider._consistent_ids(*indexes)


def _metadata_change(a, b):
    if a is None or b is None:
        return None
    return provider._differences(a, b)


def _row(number, previous, current):
    a, b = previous.get(number), current.get(number)
    old_role = a["role"] if a is not None else "not_observed"
    new_role = b["role"] if b is not None else "not_observed"
    changes = {}
    for slot in ("before", "after", "detail"):
        x = None if a is None else a["observation"][slot]
        y = None if b is None else b["observation"][slot]
        changes[slot] = {
            "previous_available": x is not None,
            "current_available": y is not None,
            "changed_fields_if_both_available": _metadata_change(x, y),
        }
    old_frozen = None if a is None else a["frozen_dependency"]
    new_frozen = None if b is None else b["frozen_dependency"]
    return {
        "number": number, "previous_role": old_role, "current_role": new_role,
        "previous": a, "current": b,
        "metadata_changes": changes,
        "frozen_dependency_fields_changed_if_both_declared": _metadata_change(old_frozen, new_frozen),
        "prior_candidate_now_dependency": old_role == "candidate" and new_role == "declared_dependency",
        "prior_dependency_now_candidate": old_role == "declared_dependency" and new_role == "candidate",
        "prior_declared_dependency_no_longer_declared": old_role == "declared_dependency"
            and new_role != "declared_dependency",
        "current_unclassified_open_pr": new_role == "unclassified_open",
        "independent_review_required": True, "historical_obligation_resolved": False,
    }


def _blockers(native_value, provider_value):
    result = ([{"origin": "combined", "label": label}
               for label in native_value["native_snapshot"]["blockers"]]
              + [{"origin": "provider_metadata", "label": label}
                 for label in provider_value["payload"]["blockers"]])
    return result


def _label_delta(old, new):
    # Labels are compared only as text, not stable tasks or resolutions.
    a = {(r["origin"], r["label"]) for r in old}
    b = {(r["origin"], r["label"]) for r in new}
    gate.require(len(a) == len(old) and len(b) == len(new), "duplicate blocker label")
    def render(values):
        return [{"origin": origin, "label": label} for origin, label in sorted(values)]
    return {"still_observed_label": render(a & b), "newly_observed_label": render(b-a),
            "no_longer_observed_label": render(a-b)}


def _scope_summary(report, pins, native_value):
    p = report["payload"]
    same(p["identity"], native_value["descriptor"]["identity"], "provider native identity differs")
    same(p["roster_sha256"], native_value["descriptor"]["dependency_roster_sha256"],
         "provider native roster differs")
    return {
        "identity": p["identity"], "provider_plan_sha256": pins["plan_sha256"],
        "provider_observation_sha256": pins["observation_sha256"],
        "provider_export_sha256": pins["export_sha256"],
        "native_replay_sha256": native_value["native_replay_sha256"],
        "native_observation_sha256": native_value["native_observation_sha256"],
        "source_roster_sha256": p["roster_sha256"],
        "listing_before": p["before"], "listing_after": p["after"],
        "listing_changes": p["listing_changes"],
        "collection_blockers": p["collection_blockers"],
        "missing_detail_numbers": p["missing_detail_numbers"],
        "unclassified_open_pr_numbers": [row["number"] for row in p["unclassified_open_prs"]],
        "refreshed_roster_proposal": p["refreshed_roster_proposal"],
        "proposal_unavailable_reason": p["proposal_unavailable_reason"],
        "declared_provider_scope_metadata_matches_export": p["declared_scope_metadata_matches_observed_export"],
        "combined_observation_complete": native_value["native_snapshot"]["observed_complete"],
        "observed_blockers": _blockers(native_value, report),
        "independent_review_required": True,
    }


def capture(repository, plan, plan_pin, native_plan, acceptance, source_handoff,
            previous_raw, current_raw, previous_provider, current_provider, *, authorized=False):
    gate.require(authorized is True, "explicit private provider comparison custody authorization required")
    p = check_plan(plan, plan_pin)
    gate.open_envelope(acceptance, native.REPORT, p["native_acceptance_sha256"])
    gate.require(isinstance(previous_provider, (tuple, list)) and len(previous_provider) == 3
                 and isinstance(current_provider, (tuple, list)) and len(current_provider) == 3,
                 "exact provider input triples required")
    gate.require(sum(len(gate.canonical(value)) for value in (*previous_provider, *current_provider))
                 <= MAX_PROVIDER_BYTES, "aggregate provider input budget exceeded")
    preflight = native._preflight(native_plan, p["native_plan_sha256"], source_handoff,
                                  previous_raw, current_raw)
    _, descriptors, rosters = preflight
    old_report = _provider_input(previous_provider, p["previous_provider"], descriptors[0], rosters[0])
    new_report = _provider_input(current_provider, p["current_provider"], descriptors[1], rosters[1])
    old, new = _snapshot(old_report), _snapshot(new_report)
    _identities(old, new)
    numbers = sorted(set(old) | set(new))
    gate.require(len(numbers) <= MAX_ROWS, "cross-PR provider review subject budget exceeded")
    # Both provider scopes are already verified. Replay original native
    # packages and exact source handoff once, using the checked preflight.
    replay = native._capture_preflight(repository, p["native_plan_sha256"], source_handoff,
                                       previous_raw, current_raw, preflight)
    same(acceptance, replay, "retained native acceptance does not reproduce")
    a, b = replay["payload"]["previous"], replay["payload"]["current"]
    previous = _scope_summary(old_report, p["previous_provider"], a)
    current = _scope_summary(new_report, p["current_provider"], b)
    rows = [_row(number, old, new) for number in numbers]
    transitions = Counter((row["previous_role"], row["current_role"]) for row in rows)
    for snapshot, key in ((old, "previous_role"), (new, "current_role")):
        same(sum(row[key] != "not_observed" for row in rows), len(snapshot), "provider union differs")
        same(sum(row[key] == "candidate" for row in rows), 1, "provider candidate denominator differs")
    report = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "native_plan_sha256": p["native_plan_sha256"],
        "native_acceptance_sha256": replay["sha256"],
        "source_handoff_sha256": replay["payload"]["handoff_sha256"],
        "previous": previous, "current": current,
        "distinct_pr_count": len(rows),
        "role_transitions": [{"previous": x, "current": y, "count": transitions[(x, y)]}
                             for x in ROLES for y in ROLES],
        "pr_subjects": rows,
        "blocker_label_delta": _label_delta(previous["observed_blockers"], current["observed_blockers"]),
        "current_blocker_count": len(current["observed_blockers"]),
        "no_reported_current_combined_or_provider_blockers": not current["observed_blockers"],
        "native_acceptance_reproduced": True, "both_provider_observations_reproduced": True,
        "cross_export_pr_id_mapping_consistent": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(report)) <= gate.MAX_DOC_BYTES, "cross-PR provider review exceeds limit")
    return report


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private provider comparison custody authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "cross-PR provider review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--native-plan", required=True)
    parser.add_argument("--native-acceptance", required=True)
    parser.add_argument("--handoff", required=True)
    parser.add_argument("--previous-package", required=True)
    parser.add_argument("--current-package", required=True)
    for side in ("previous", "current"):
        for member in ("plan", "observation", "export"):
            parser.add_argument("--" + side + "-provider-" + member, required=True)
            parser.add_argument("--" + side + "-provider-" + member + "-sha256")
    parser.add_argument("--native-plan-sha256")
    parser.add_argument("--native-acceptance-sha256")
    parser.add_argument("--plan")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private provider comparison custody authorization required")
        keys = [(side, member) for side in ("previous", "current") for member in ("plan", "observation", "export")]
        locations = [getattr(args, side + "_provider_" + member) for side, member in keys]
        protected = [args.repository, args.native_plan, args.native_acceptance, args.handoff,
                     args.previous_package, args.current_package, *locations]
        protected += [x for x in (args.plan, args.report) if x is not None]
        target = bundle._target(args.output, *protected)
        pin_values = [getattr(args, side + "_provider_" + member + "_sha256") for side, member in keys]
        if args.action == "freeze":
            gate.require(args.native_plan_sha256 and args.native_acceptance_sha256 and all(pin_values)
                         and all(x is None for x in (args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            result = freeze(args.native_plan_sha256, args.native_acceptance_sha256,
                            dict(zip(PIN_FIELDS, pin_values[:3])), dict(zip(PIN_FIELDS, pin_values[3:])))
            # The frozen document records independent pins, not proof of
            # their contents. All associations are checked during capture.
        else:
            gate.require(args.plan and args.plan_sha256 and args.native_plan_sha256 is None
                         and args.native_acceptance_sha256 is None and all(x is None for x in pin_values),
                         "capture and verify require an exact plan and no replacement pins")
            left = bundle._read_regular(args.previous_package, min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES))
            right = bundle._read_regular(args.current_package, min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES-len(left)))
            docs = [gate.read_json(path) for path in locations]
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.native_plan), gate.read_json(args.native_acceptance),
                      gate.read_json(args.handoff), left, right, docs[:3], docs[3:])
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independent report pin")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError):
        print("cross-PR provider review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
