"""One integrated, independently replayable detached research dossier.

The workflow composes existing canonical receipt inspectors; it creates
no new clinical scoring engine, scientific estimator or authorization
decision. Every selected output is present or the operation refuses.
Only metadata receipts and native index headers are included. They are
restricted research material, not anonymized public evidence.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_detached_workflow_plan as plan
from . import citation_retained_detached_history_structure as history_structure
from . import citation_retained_detached_sensitivity_history as sequence
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_joint_diagnostic as joint
from . import citation_retained_detached_native_revision_comparison as comparison

REPORT = "citation-retained-detached-workflow-report/1"
INDEX = "citation-retained-detached-workflow-index/1"
MEMBER = "citation-retained-detached-workflow-member/1"
INSPECTION = "citation-retained-detached-workflow-inspection/1"
LIMIT = plan.LIMIT
LIMITATIONS = (
    "This dossier contains only independently pinned restricted metadata and deterministic derivative receipts.",
    "All selected metadata checks must reproduce; omitted optional analyses remain explicitly unassessed.",
    "Revisited ordered pairs reuse deterministic diagnostic results, not additional independent encounters.",
    "Exact native transition comparisons check disclosed matrices, not raw physician evidence.",
    "A completed aggregate search does not reconstruct task assignments, clinical truth or population risk.",
    "No native transport, provider execution, authenticated chronology, clinical qualification or authorization is established.",
)


def _entry(role, value, schema, pin):
    qual.open_envelope(value, schema, pin)
    raw = qual.canonical(value)
    return {
        "role": role, "schema": schema, "native_sha256": pin,
        "canonical_bytes": len(raw),
        "role_bound_sha256": qual.hash_value(MEMBER, [role, value]),
    }


def _index_roles(p):
    return {"plan": plan.SCHEMA, "report": REPORT,
            **{role: schema for role, (schema, _) in plan.input_roles(p).items()},
            **plan.output_roles(p)}


def _pin_roles(p, plan_pin):
    return {"plan": plan_pin,
            **{role: pin for role, (_, pin) in plan.input_roles(p).items()}}


def _expected_indexes(p, i):
    return {"previous_index_sha256": p["snapshot_index_sha256s"][i - 1],
            "current_index_sha256": p["snapshot_index_sha256s"][i]}


def _make_outputs(p, inputs):
    h = inputs["history"]
    hp = p["history_sha256"]
    anchor = p["expected_checkpoint"]
    items = [(inputs[plan._position_role("sensitivity", i)], pin)
             for i, pin in enumerate(p["sensitivity_sha256s"], 1)]
    outputs = {
        "history_structure": history_structure.inspect(h, hp, expected_checkpoint=anchor),
        "sensitivity_history": sequence.inspect(h, hp, items, expected_checkpoint=anchor),
    }
    cache = {}
    rows = []
    for i, first in enumerate(plan.pair_positions(p), 1):
        value, pin = items[i - 1]
        indexes = _expected_indexes(p, i)
        if first not in cache:
            checks = {"sensitivity_structure": structure.inspect(value, pin, expected_indexes=indexes)}
            if p["joint_spec_sha256"] is not None:
                checks["joint"] = joint.report(value, pin, inputs["joint_spec"],
                                               p["joint_spec_sha256"], expected_indexes=indexes)
            cp = p["native_change_sha256s"][i - 1]
            if cp is not None:
                checks["native_comparison"] = comparison.inspect(
                    value, pin, inputs[plan._position_role("native_change", i)], cp,
                    inputs[plan._position_role("snapshot", i)], indexes["previous_index_sha256"],
                    inputs[plan._position_role("snapshot", i + 1)], indexes["current_index_sha256"])
            cache[first] = checks
        checks = cache[first]
        pins = {}
        for kind, receipt in checks.items():
            role = plan._position_role(kind, i)
            outputs[role] = receipt
            pins[kind] = receipt["sha256"]
        rows.append({
            "position": i,
            "first_ordered_pair_position": first,
            **indexes,
            "sensitivity_sha256": pin,
            "sensitivity_structure_sha256": pins["sensitivity_structure"],
            "joint_diagnostic_status": ("not_selected" if "joint" not in pins else
                "all_aggregate_searches_completed" if checks["joint"]["payload"]["all_aggregate_searches_completed"]
                else "necessary_bounds_with_incomplete_or_unrequested_search"),
            "joint_diagnostic_sha256": pins.get("joint"),
            "native_exact_comparison_status": "checked_disclosed_matrices" if "native_comparison" in pins else "not_supplied",
            "native_exact_comparison_sha256": pins.get("native_comparison"),
        })
    qual.require(set(outputs) == set(plan.output_roles(p)), "workflow output roster differs")
    return outputs, rows, cache


def _report(p, plan_pin, inputs, outputs, rows, cache):
    h = inputs["history"]["payload"]
    unique = list(cache.values())
    joint_rows = [item["joint"]["payload"] for item in unique if "joint" in item]
    native_rows = [item["native_comparison"]["payload"] for item in unique if "native_comparison" in item]
    consumed = sum(row["enumeration_nodes_consumed"] for row in joint_rows)
    qual.require(consumed <= plan.MAX_JOINT_NODES, "workflow joint node budget exceeded")
    return qual.seal(REPORT, {
        "plan_sha256": plan_pin,
        "history_sha256": p["history_sha256"],
        "scope": h["scope"],
        "input_manifest_sha256": h["input_manifest_sha256"],
        "prepared_sha256": h["prepared_sha256"],
        "pre_reference_lock_sha256": h["pre_reference_lock_sha256"],
        "snapshot_count": h["snapshot_count"],
        "latest_checkpoint_sha256": h["latest_checkpoint_sha256"],
        "adjacent_pair_count": len(rows),
        "distinct_ordered_pair_count": len(cache),
        "joint_selected_pair_occurrences": sum(r["joint_diagnostic_sha256"] is not None for r in rows),
        "distinct_joint_diagnostics_computed": len(joint_rows),
        "native_comparison_selected_pair_occurrences": sum(r["native_exact_comparison_sha256"] is not None for r in rows),
        "distinct_native_exact_comparisons_computed": len(native_rows),
        "native_exact_comparison_missing_pair_occurrences": sum(r["native_exact_comparison_sha256"] is None for r in rows),
        "distinct_joint_enumeration_nodes_consumed": consumed,
        "distinct_native_scalar_range_checks": sum(r["exact_scalar_range_checks"] for r in native_rows),
        "history_structure_sha256": outputs["history_structure"]["sha256"],
        "sensitivity_history_sha256": outputs["sensitivity_history"]["sha256"],
        "by_adjacent_pair": rows,
        "all_selected_metadata_analyses_reproduced": True,
        "native_transports_independently_inspected": False,
        "original_scientific_replay_established": False,
        "individual_task_assignments_reconstructed": False,
        "statistical_confidence_intervals_computed": False,
        **{flag: False for flag in plan.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def _index(p, plan_pin, files):
    schemas = _index_roles(p)
    pins = _pin_roles(p, plan_pin)
    qual.require(set(files) == set(schemas), "workflow publication role roster differs")
    entries = []
    total = 0
    for role in sorted(schemas):
        value = files[role]
        pin = pins.get(role, value["sha256"])
        row = _entry(role, value, schemas[role], pin)
        total += row["canonical_bytes"]
        qual.require(total <= LIMIT, "aggregate workflow publication budget exceeded")
        entries.append(row)
    index = qual.seal(INDEX, {
        "plan_sha256": plan_pin,
        "report_sha256": files["report"]["sha256"],
        "scope": files["history"]["payload"]["scope"],
        "entries": entries,
        "aggregate_canonical_member_bytes": total,
        "all_selected_metadata_analyses_reproduced": True,
        "original_scientific_replay_established": False,
        **{flag: False for flag in plan.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })
    qual.require(total + len(qual.canonical(index)) <= LIMIT, "workflow index and members exceed publication budget")
    return index


def build(plan_receipt, plan_pin, inputs):
    """Build the complete dossier using the frozen independently pinned plan."""
    p = plan.open_plan(plan_receipt, plan_pin)
    inputs = plan.preflight(p, inputs)
    outputs, rows, cache = _make_outputs(p, inputs)
    result = _report(p, plan_pin, inputs, outputs, rows, cache)
    files = {"plan": plan_receipt, **inputs, **outputs, "report": result}
    return _index(p, plan_pin, files), files


def index_header(index, pin, plan_receipt, plan_pin):
    """Authenticate and strictly validate every member commitment before IO."""
    p = plan.open_plan(plan_receipt, plan_pin)
    value = qual.open_envelope(index, INDEX, pin)
    qual.fields(value, ("plan_sha256", "report_sha256", "scope", "entries",
                        "aggregate_canonical_member_bytes", "all_selected_metadata_analyses_reproduced",
                        "original_scientific_replay_established", *plan.FALSE_FLAGS, "classification", "limitations"),
                "workflow index field roster differs")
    qual.require(value["plan_sha256"] == plan_pin, "workflow index belongs to different plan")
    qual.digest(value["report_sha256"])
    qual.require(value["scope"] in ("matched", "protected"), "invalid workflow scope")
    qual.require(value["all_selected_metadata_analyses_reproduced"] is True,
                 "workflow index omits selected-analysis declaration")
    for flag in (*plan.FALSE_FLAGS, "original_scientific_replay_established"):
        qual.require(value[flag] is False, "workflow index claims unestablished authority")
    qual.require(value["classification"] == "restricted_research_metadata", "invalid workflow classification")
    structure._same(value["limitations"], list(LIMITATIONS), "workflow index limitations differ")
    schemas = _index_roles(p)
    pins = _pin_roles(p, plan_pin)
    pins["report"] = value["report_sha256"]
    entries = {}
    total = 0
    rows = qual.array(value["entries"], len(schemas), len(schemas))
    for role, row in zip(sorted(schemas), rows):
        qual.fields(row, ("role", "schema", "native_sha256", "canonical_bytes", "role_bound_sha256"),
                    "workflow member entry fields differ")
        qual.require(row["role"] == role and row["schema"] == schemas[role],
                     "workflow member role or schema differs")
        native_pin = qual.digest(row["native_sha256"])
        qual.digest(row["role_bound_sha256"])
        if role in pins:
            qual.require(native_pin == pins[role], "workflow member differs from independently retained plan pin")
        total += qual.integer(row["canonical_bytes"], 1, qual.MAX_JSON)
        qual.require(total <= LIMIT, "aggregate workflow member budget exceeded")
        entries[role] = row
    qual.require(qual.integer(value["aggregate_canonical_member_bytes"], 1, LIMIT) == total,
                 "workflow member byte denominator differs")
    qual.require(total + len(qual.canonical(index)) <= LIMIT, "workflow index and members exceed publication budget")
    return p, value, entries


def check_member(role, value, entries):
    qual.require(role in entries, "unknown workflow member role")
    expected = entries[role]
    actual = _entry(role, value, expected["schema"], expected["native_sha256"])
    structure._same(actual, expected, "workflow member differs from authenticated index")


def member_order(p):
    return ["plan", *plan.input_order(p), *sorted(plan.output_roles(p)), "report"]


def verify(index, pin, plan_receipt, plan_pin, files):
    """Replay the complete selected metadata pipeline against the retained index.

    A receipt cannot prove that the declared native inspections happened.
    Here metadata calculations are replayed; original scientific evidence
    is explicitly outside the scope of the operation.
    """
    p, header, entries = index_header(index, pin, plan_receipt, plan_pin)
    qual.require(isinstance(files, dict) and set(files) == set(entries),
                 "workflow dossier member roster differs")
    for role in member_order(p):
        check_member(role, files[role], entries)
    structure._same(files["plan"], plan_receipt, "workflow packaged plan differs from retained plan")
    inputs = {role: files[role] for role in plan.input_roles(p)}
    rebuilt, expected = build(plan_receipt, plan_pin, inputs)
    structure._same(rebuilt, index, "workflow dossier index does not reproduce")
    for role in member_order(p):
        structure._same(files[role], expected[role], "workflow dossier metadata calculation does not replay")
    return qual.seal(INSPECTION, {
        "workflow_index_sha256": pin,
        "plan_sha256": plan_pin,
        "report_sha256": header["report_sha256"],
        "scope": header["scope"],
        "member_count": len(entries),
        "aggregate_canonical_member_bytes": header["aggregate_canonical_member_bytes"],
        "all_selected_metadata_calculations_independently_replayed": True,
        "native_transports_independently_inspected": False,
        "original_scientific_replay_established": False,
        **{flag: False for flag in plan.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })
