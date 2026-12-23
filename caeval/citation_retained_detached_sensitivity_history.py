"""Cross-artifact sensitivity history checks over pinned research metadata.

Each adjacent sensitivity receipt must bind the native pair commitment in
the original detached history checkpoint. Repeated snapshot side margins
must remain identical, even when the intervening reference differs.

Bounds on repeated changes count task-transition instances. Bounds on
tasks ever changing use only necessary union inequalities, not a joint
trajectory model. Neither denotes independent patients, actual physician
label assignments, or a statistical harm estimate.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_history as history
from . import citation_retained_detached_history_structure as history_structure
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_detached_sensitivity_structure as structure

SCHEMA = "citation-retained-detached-sensitivity-history/1"
SIDE = "citation-retained-detached-sensitivity-snapshot-side/1"
MAX_SENSITIVITY_BYTES = 192 * 1024 * 1024
LIMITATIONS = (
    "Only independently pinned history and adjacent sensitivity receipts were opened.",
    "Each adjacent receipt must bind the ordered native pair inspection commitment of its checkpoint.",
    "Revisited snapshots must preserve all disclosed side-specific reference and fixed outcome margins.",
    "Adjacent scalar intervals bound repeated task-transition instances, not independent tasks or encounters.",
    "Ever-changed bounds use necessary union inequalities and endpoint margins; no trajectory is reconstructed.",
    "Completed native transport or clinical reference replay is not established by this metadata-only inspection.",
    "Protected partitions remain separate; no confidence interval, clinical truth or deployment authority is established.",
)


def _inputs(items, count):
    rows = qual.array(items, count, count)
    for row in rows:
        qual.require(isinstance(row, (tuple, list)) and len(row) == 2,
                     "invalid sensitivity history receipt and pin pair")
        qual.digest(row[1])
    return rows


def _link(p, header, checkpoint, previous_checkpoint):
    for key in ("scope", "input_manifest_sha256", "prepared_sha256", "pre_reference_lock_sha256"):
        qual.require(p[key] == header[key], "adjacent sensitivity belongs to a different frozen study")
    qual.require(p["previous_index_sha256"] == previous_checkpoint["index_sha256"] and
                 p["current_index_sha256"] == checkpoint["index_sha256"],
                 "adjacent sensitivity index order differs from retained history")
    qual.require(p["native_pair_inspection_sha256"] == checkpoint["native_pair_inspection_sha256"],
                 "adjacent sensitivity native pair commitment differs from checkpoint")


def _preflight(receipt, pin, items, expected_checkpoint):
    inspection = history_structure.inspect(receipt, pin, expected_checkpoint=expected_checkpoint)
    p = receipt["payload"]
    count = p["snapshot_count"] - 1
    rows = _inputs(items, count)
    qual.require(count > 0, "sensitivity history requires at least two snapshots")
    headers = []
    total = 0
    checkpoints = [row["payload"] for row in p["checkpoints"]]
    for i, (value, retained_pin) in enumerate(rows):
        header = structure._header(value, retained_pin, None)
        _link(header, p, checkpoints[i + 1], checkpoints[i])
        total += len(qual.canonical(value))
        qual.require(total <= MAX_SENSITIVITY_BYTES, "aggregate sensitivity history receipt budget exceeded")
        headers.append(header)
    # Optional supplement selection is fixed by the native history,
    # even if its raw inputs are not present in the metadata package.
    selection = headers[0]["response_reference_margins_supplied"]
    qual.require(all(h["response_reference_margins_supplied"] is selection for h in headers),
                 "sensitivity history response margin availability changed")
    return p, inspection, checkpoints, headers, total


def _side_domain(value, side):
    field = side + "_reference_counts"
    return {
        "planned_task_count": value["n"],
        "reference_counts": value["marginal"][field],
        "evaluator_prediction_margins": [{
            "evaluator_id": ident,
            "identity_sha256": identity,
            "strata": [{"fixed_outcome": outcome, "reference_counts": row[field]}
                       for outcome, row in zip(structure.aggregates.ev.PREDICTIONS, rows)],
        } for ident, (identity, rows, _) in value["models"].items()],
        "policy_route_margins": [{
            "policy_id": ident,
            "rule": rule,
            "strata": [{"fixed_outcome": outcome, "reference_counts": row[field]}
                       for outcome, row in zip(structure.aggregates.routing.ROUTES, rows)],
        } for ident, (rule, rows, _) in value["policies"].items()],
    }


def _side_summary(summary, side):
    meta, domains = summary
    return {
        "planned_response_count": meta["planned_response_count"],
        "known_task_roster_response_count": meta["known_task_roster_response_count"],
        "unknown_task_roster_response_count": meta["unknown_task_roster_response_count"],
        "reference_status_counts": meta[side + "_reference_status_counts"],
        "domains": {d: _side_domain(value, side) for d, value in domains.items()},
    }


def _side_views(views, side):
    return [{
        "partition": partition,
        "overall": _side_summary(overall, side),
        "by_arm": [{"arm_id": ident, **_side_summary(value, side)}
                   for ident, value in arms.items()],
    } for partition, overall, arms in views]


def _remember(mapping, key, fingerprint, message):
    if key in mapping:
        qual.require(mapping[key] == fingerprint, message)
    else:
        mapping[key] = fingerprint


def _check_side(checkpoint, views, side, indexes, attachments):
    projection = _side_views(views, side)
    fingerprint = qual.hash_value(SIDE, projection)
    _remember(indexes, checkpoint["index_sha256"], fingerprint,
              "revisited sensitivity index has inconsistent disclosed snapshot margins")
    _remember(attachments, checkpoint["reference_attachment_sha256"], fingerprint,
              "revisited sensitivity attachment has inconsistent disclosed snapshot margins")
    return fingerprint


def _scope_index(views):
    result = {}
    for partition, overall, arms in views:
        result[partition, None] = overall
        for ident, summary in arms.items():
            result[partition, ident] = summary
    return result


def _task_range(value, event):
    return value["outer"]["event", event]


def _ever_changed(n, ranges, endpoint):
    """Necessary bounds on the union of adjacent changed-task sets."""
    # The number of tasks ever changing is at least each adjacent
    # lower bound and at least the endpoint difference lower bound.
    # It cannot exceed the sum of the adjacent upper bounds or n.
    low = max([endpoint[0]] + [x[0] for x in ranges])
    high = min(n, sum(x[1] for x in ranges))
    qual.require(0 <= low <= high <= n,
                 "sensitivity history ever-changed task bounds conflict")
    return low, high


def _endpoint(previous, current, identical):
    return bounds.bounds(
        previous["marginal"]["previous_reference_counts"],
        current["marginal"]["current_reference_counts"],
        identical_reference_commitment=identical)


def _domain(rows, identical):
    n = rows[0]["n"]
    qual.require(all(r["n"] == n for r in rows), "sensitivity history semantic task denominator changed")
    for a, b in zip(rows, rows[1:]):
        structure._same(a["marginal"]["current_reference_counts"],
                        b["marginal"]["previous_reference_counts"],
                        "consecutive sensitivity reference margins disagree")
    endpoint = _endpoint(rows[0], rows[-1], identical)
    endpoint_change = bounds.intervals(endpoint)["event", "any_label_changed"]
    changes = [_task_range(row, "any_label_changed") for row in rows]
    ever = _ever_changed(n, changes, endpoint_change)
    total = (sum(x[0] for x in changes), sum(x[1] for x in changes))
    qual.require(endpoint_change[0] <= total[1],
                 "sensitivity history endpoint changes exceed adjacent change capacity")
    # Any endpoint difference requires at least one adjacent change.
    total = (max(total[0], endpoint_change[0]), total[1])
    qual.require(total[0] <= total[1], "sensitivity history repeated change bounds conflict")
    events = {}
    for name in bounds.EVENTS:
        intervals = [_task_range(row, name) for row in rows]
        events[name] = bounds.as_json((sum(x[0] for x in intervals), sum(x[1] for x in intervals)))
    # Only the generic change count is tightened by the endpoint
    # inequality. Directional event totals have no analogous blanket rule.
    events["any_label_changed"] = bounds.as_json(total)
    return {
        "planned_task_count": n,
        "adjacent_comparison_count": len(rows),
        "task_transition_instance_count": n * len(rows),
        "adjacent_any_label_changed_ranges": [bounds.as_json(x) for x in changes],
        "endpoint_marginal_only": endpoint,
        "endpoint_reference_attachment_identical": identical,
        "repeated_transition_event_count_ranges": events,
        "tasks_ever_changing_label_necessary_outer_range": bounds.as_json(ever),
        "joint_task_trajectory_established": False,
    }


def _scope(summaries, identical):
    meta = summaries[0][0]
    for current, _ in summaries:
        for field in ("planned_response_count", "known_task_roster_response_count",
                      "unknown_task_roster_response_count"):
            structure._same(current[field], meta[field], "sensitivity history response denominator changed")
    return {
        "planned_response_count": meta["planned_response_count"],
        "known_task_roster_response_count": meta["known_task_roster_response_count"],
        "unknown_task_roster_response_count": meta["unknown_task_roster_response_count"],
        "domains": {
            d: _domain([summary[1][d] for summary in summaries], identical)
            for d in structure.aggregates.ev.DOMAINS
        },
    }


def _sum_ranges(rows):
    return sum(r["lower"] for r in rows), sum(r["upper"] for r in rows)


def _tighten_overall(overall, arms):
    # Unique tasks in disjoint target arms can be summed. Repeated
    # transition-instance counts also sum across the same fixed arms.
    for domain, row in overall["domains"].items():
        parts = [a["domains"][domain] for a in arms]
        qual.require(sum(r["planned_task_count"] for r in parts) == row["planned_task_count"],
                     "sensitivity history arm task denominator differs")
        qual.require(sum(r["task_transition_instance_count"] for r in parts) == row["task_transition_instance_count"],
                     "sensitivity history arm transition denominator differs")
        own = row["tasks_ever_changing_label_necessary_outer_range"]
        arm_range = _sum_ranges([r["tasks_ever_changing_label_necessary_outer_range"] for r in parts])
        lo, hi = max(own["lower"], arm_range[0]), min(own["upper"], arm_range[1])
        qual.require(lo <= hi, "sensitivity history disjoint ever-changed constraints conflict")
        row["tasks_ever_changing_label_necessary_outer_range"] = bounds.as_json((lo, hi))
        for name, value in row["repeated_transition_event_count_ranges"].items():
            low, high = _sum_ranges([r["repeated_transition_event_count_ranges"][name] for r in parts])
            lo, hi = max(value["lower"], low), min(value["upper"], high)
            qual.require(lo <= hi, "sensitivity history disjoint repeated event constraints conflict")
            row["repeated_transition_event_count_ranges"][name] = bounds.as_json((lo, hi))


def _history_views(sequence, identical):
    first = sequence[0]
    indexes = [_scope_index(views) for views in sequence]
    roster = set(indexes[0])
    qual.require(all(set(x) == roster for x in indexes), "sensitivity history partition or arm roster differs")
    output = []
    for partition, _, arms in first:
        overall = _scope([x[partition, None] for x in indexes], identical)
        by_arm = [{"arm_id": ident, **_scope([x[partition, ident] for x in indexes], identical)}
                  for ident in arms]
        _tighten_overall(overall, by_arm)
        output.append({"partition": partition, "overall": overall, "by_arm": by_arm})
    return output


def inspect(receipt, pin, items, *, expected_checkpoint=None):
    """Inspect an ordered sensitivity receipt for every adjacent history pair."""
    p, inspection, checkpoints, headers, size = _preflight(receipt, pin, items, expected_checkpoint)
    indexes, attachments, pair_pins = {}, {}, {}
    sequence = []
    sides = []
    for i, header in enumerate(headers):
        views = structure._views(header)
        first = _check_side(checkpoints[i], views, "previous", indexes, attachments)
        second = _check_side(checkpoints[i + 1], views, "current", indexes, attachments)
        # Repeated ordered native pairs should replay the same deterministic
        # sensitivity receipt, not merely have the same marginal counts.
        key = (header["previous_index_sha256"], header["current_index_sha256"])
        _remember(pair_pins, key, items[i][1], "revisited native pair has inconsistent sensitivity receipt")
        sides.append({"position": i + 2, "previous_side_sha256": first,
                      "current_side_sha256": second, "sensitivity_sha256": items[i][1]})
        sequence.append(views)
    identical = checkpoints[0]["reference_attachment_sha256"] == checkpoints[-1]["reference_attachment_sha256"]
    return qual.seal(SCHEMA, {
        "history_sha256": pin,
        "history_structure_sha256": inspection["sha256"],
        "scope": p["scope"],
        "input_manifest_sha256": p["input_manifest_sha256"],
        "prepared_sha256": p["prepared_sha256"],
        "pre_reference_lock_sha256": p["pre_reference_lock_sha256"],
        "latest_checkpoint_sha256": p["latest_checkpoint_sha256"],
        "snapshot_count": p["snapshot_count"],
        "adjacent_sensitivity_count": len(headers),
        "distinct_ordered_sensitivity_pair_count": len(pair_pins),
        "distinct_index_count": len(indexes),
        "distinct_reference_attachment_count": len(attachments),
        "aggregate_canonical_sensitivity_receipt_bytes": size,
        "independently_supplied_checkpoint_matched": expected_checkpoint is not None,
        "sensitivity_sha256s": [item[1] for item in items],
        "snapshot_side_commitments": sides,
        "views": _history_views(sequence, identical),
        "adjacent_native_pair_commitments_matched": True,
        "revisited_disclosed_snapshot_margins_consistent": True,
        "native_transports_independently_inspected": False,
        "joint_task_trajectory_established": False,
        "statistical_confidence_intervals_computed": False,
        **{flag: False for flag in history.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def verify(receipt, pin, items, inspection, inspection_pin, *, expected_checkpoint=None):
    p = qual.open_envelope(inspection, SCHEMA, inspection_pin)
    qual.require(p["history_sha256"] == qual.digest(pin),
                 "sensitivity history diagnostic belongs to a different history")
    for flag in history.FALSE_FLAGS + ("native_transports_independently_inspected",
                                       "joint_task_trajectory_established",
                                       "statistical_confidence_intervals_computed"):
        qual.require(p[flag] is False, "sensitivity history diagnostic claims unestablished authority")
    rebuilt = inspect(receipt, pin, items, expected_checkpoint=expected_checkpoint)
    structure._same(rebuilt, inspection, "sensitivity history diagnostic does not replay")
    return rebuilt
