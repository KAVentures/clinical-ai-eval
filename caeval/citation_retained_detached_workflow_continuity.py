"""Compare two independently retained integrated research dossiers.

The comparison replays both complete selected metadata pipelines, checks
the entire declared historical prefix and reconciles every previously
selected adjacent-pair analysis. A changed selection is an explicit
operator review item, not an authorized correction or scientific change.

No native transports or original clinical study inputs are opened.
Append-only order is a declared sequence, not authenticated chronology.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_history_structure as history_structure
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_workflow as workflow
from . import citation_retained_detached_workflow_plan as plan

SCHEMA = "citation-retained-detached-workflow-continuity/1"
LIMIT = 2 * workflow.LIMIT
SELECTION_MODES = ("preserve", "disclose_changes")
FLAGS = (*plan.FALSE_FLAGS, "original_scientific_replay_established",
         "native_transports_independently_inspected",
         "prior_clinical_claims_transferred",
         "prior_reference_superseded",
         "clinical_requalification_completed",
         "actual_new_clinical_encounters_established")
LIMITATIONS = (
    "Both independently pinned dossiers were replayed through the original metadata workflow.",
    "The earlier ordered snapshot and sensitivity sequence and every historical checkpoint must be preserved.",
    "Optional native exact comparison and joint diagnostic selections are compared explicitly.",
    "A disclosed selection change is not a correction, scientific improvement, or approval to replace prior evidence.",
    "Appending positions or revisiting an existing index does not establish additional independent encounters.",
    "No original scientific replay, authenticated chronology, clinical claim transfer, or authorization is established.",
)


def _mode(value):
    qual.require(isinstance(value, str) and value in SELECTION_MODES,
                 "invalid dossier continuity selection mode")
    return value


def _selection(previous, current):
    if previous is None and current is None:
        return "not_selected_in_either"
    if previous == current:
        return "same_selection"
    if previous is None:
        return "newly_selected"
    if current is None:
        return "no_longer_selected"
    return "different_selection"


def _preserved(value):
    return value in ("not_selected_in_either", "same_selection")


def preflight_plans(previous, previous_pin, current, current_pin, *, selection_mode="preserve"):
    """Cheap independent plan comparison before accessing dossier directories."""
    mode = _mode(selection_mode)
    old = plan.open_plan(previous, previous_pin)
    new = plan.open_plan(current, current_pin)
    n = len(old["snapshot_index_sha256s"])
    m = len(new["snapshot_index_sha256s"])
    qual.require(n <= m, "current dossier plan is shorter than retained prefix")
    structure._same(old["snapshot_index_sha256s"], new["snapshot_index_sha256s"][:n],
                    "current dossier does not preserve snapshot prefix")
    structure._same(old["sensitivity_sha256s"], new["sensitivity_sha256s"][:n - 1],
                    "current dossier does not preserve adjacent sensitivity prefix")
    joint = _selection(old["joint_spec_sha256"], new["joint_spec_sha256"])
    changes = [_selection(a, b) for a, b in zip(old["native_change_sha256s"],
                                                new["native_change_sha256s"][:n - 1])]
    if mode == "preserve":
        qual.require(_preserved(joint) and all(_preserved(x) for x in changes),
                     "current dossier changes a retained optional analysis selection")
    return old, new, joint, changes


def preflight_indexes(previous_index, previous_pin, previous_plan, previous_plan_pin,
                      current_index, current_pin, current_plan, current_plan_pin,
                      *, selection_mode="preserve"):
    old, new, joint, changes = preflight_plans(
        previous_plan, previous_plan_pin, current_plan, current_plan_pin, selection_mode=selection_mode)
    _, a, ae = workflow.index_header(previous_index, previous_pin, previous_plan, previous_plan_pin)
    _, b, be = workflow.index_header(current_index, current_pin, current_plan, current_plan_pin)
    qual.require(a["scope"] == b["scope"], "dossier continuity scope differs")
    total = sum(v["aggregate_canonical_member_bytes"] + len(qual.canonical(index))
                for v, index in ((a, previous_index), (b, current_index)))
    qual.require(total <= LIMIT, "aggregate dossier continuity byte budget exceeded")
    # These role commitments are deterministic for a frozen prefix.
    # History receipts differ after extension; their checkpoint prefix
    # will be checked against the actual retained history members.
    n = len(old["snapshot_index_sha256s"])
    for i in range(1, n + 1):
        role = plan._position_role("snapshot", i)
        structure._same(ae[role], be[role], "retained dossier snapshot member commitment differs")
    for i in range(1, n):
        for kind in ("sensitivity", "sensitivity_structure"):
            role = plan._position_role(kind, i)
            structure._same(ae[role], be[role], "retained dossier prefix member commitment differs")
        if changes[i - 1] == "same_selection":
            for kind in ("native_change", "native_comparison"):
                role = plan._position_role(kind, i)
                structure._same(ae[role], be[role], "retained native exact analysis member commitment differs")
        if joint == "same_selection":
            role = plan._position_role("joint", i)
            structure._same(ae[role], be[role], "retained joint analysis member commitment differs")
    if joint == "same_selection":
        structure._same(ae["joint_spec"], be["joint_spec"], "retained joint specification member commitment differs")
    return old, new, joint, changes, total


def _report_row(value, i):
    return value["report"]["payload"]["by_adjacent_pair"][i - 1]


def _selected_result(old, new, selection, kind, i):
    role = plan._position_role(kind, i)
    a = old.get(role)
    b = new.get(role)
    expected_a = selection in ("same_selection", "no_longer_selected", "different_selection")
    expected_b = selection in ("same_selection", "newly_selected", "different_selection")
    qual.require((a is not None) is expected_a and (b is not None) is expected_b,
                 "dossier continuity analysis selection and role presence differ")
    if selection == "same_selection":
        structure._same(a, b, "dossier continuity retained selected result differs")
    return {
        "selection_status": selection,
        "previous_analysis_sha256": None if a is None else a["sha256"],
        "current_analysis_sha256": None if b is None else b["sha256"],
        "same_selected_analysis_reproduced": selection == "same_selection",
    }


def _prefix_pairs(old, new, old_plan, new_plan, joint_selection, native_selections):
    rows = []
    for i, status in enumerate(native_selections, 1):
        a, b = _report_row(old, i), _report_row(new, i)
        for key in ("position", "first_ordered_pair_position", "previous_index_sha256",
                    "current_index_sha256", "sensitivity_sha256", "sensitivity_structure_sha256"):
            structure._same(a[key], b[key], "retained dossier pair report association differs")
        structure._same(old[plan._position_role("sensitivity_structure", i)],
                        new[plan._position_role("sensitivity_structure", i)],
                        "retained dossier sensitivity structure differs")
        rows.append({
            "position": i,
            "previous_index_sha256": a["previous_index_sha256"],
            "current_index_sha256": a["current_index_sha256"],
            "first_ordered_pair_position": a["first_ordered_pair_position"],
            "sensitivity_sha256": a["sensitivity_sha256"],
            "sensitivity_structure_sha256": a["sensitivity_structure_sha256"],
            "native_exact_comparison": _selected_result(old, new, status, "native_comparison", i),
            "joint_diagnostic": _selected_result(old, new, joint_selection, "joint", i),
            "previous_joint_diagnostic_status": a["joint_diagnostic_status"],
            "current_joint_diagnostic_status": b["joint_diagnostic_status"],
        })
    return rows


def _appended_pairs(files, previous_count, current_count):
    result = []
    for i in range(previous_count, current_count):
        row = _report_row(files, i)
        result.append({
            "position": i,
            "previous_index_sha256": row["previous_index_sha256"],
            "current_index_sha256": row["current_index_sha256"],
            "first_ordered_pair_position": row["first_ordered_pair_position"],
            "ordered_pair_previously_in_retained_prefix": row["first_ordered_pair_position"] < previous_count,
            "sensitivity_sha256": row["sensitivity_sha256"],
            "joint_diagnostic_status": row["joint_diagnostic_status"],
            "native_exact_comparison_status": row["native_exact_comparison_status"],
        })
    return result


def compare(previous_index, previous_pin, previous_plan, previous_plan_pin, previous_files,
            current_index, current_pin, current_plan, current_plan_pin, current_files,
            *, selection_mode="preserve"):
    old, new, joint_selection, native_selections, total = preflight_indexes(
        previous_index, previous_pin, previous_plan, previous_plan_pin,
        current_index, current_pin, current_plan, current_plan_pin,
        selection_mode=selection_mode)
    previous_verified = workflow.verify(previous_index, previous_pin, previous_plan,
                                        previous_plan_pin, previous_files)
    current_verified = workflow.verify(current_index, current_pin, current_plan,
                                       current_plan_pin, current_files)
    prefix = history_structure.prefix_compare(
        previous_files["history"], old["history_sha256"],
        current_files["history"], new["history_sha256"])
    history = prefix["payload"]
    n, m = history["retained_prefix_count"], history["current_snapshot_count"]
    qual.require(n == len(old["snapshot_index_sha256s"]) and m == len(new["snapshot_index_sha256s"]),
                 "dossier continuity history and plan counts differ")
    rows = _prefix_pairs(previous_files, current_files, old, new, joint_selection, native_selections)
    appended = _appended_pairs(current_files, n, m)
    selection_counts = Counter(native_selections)
    all_preserved = _preserved(joint_selection) and all(_preserved(status) for status in native_selections)
    seen_indexes = set(old["snapshot_index_sha256s"])
    new_index_count = 0
    appended_index_rows = []
    for i, pin in enumerate(new["snapshot_index_sha256s"][n:], n + 1):
        repeated = pin in seen_indexes
        new_index_count += int(not repeated)
        appended_index_rows.append({"snapshot_position": i, "index_sha256": pin,
                                    "index_commitment_previously_seen": repeated})
        seen_indexes.add(pin)
    return qual.seal(SCHEMA, {
        "previous_workflow_index_sha256": previous_pin,
        "current_workflow_index_sha256": current_pin,
        "previous_plan_sha256": previous_plan_pin,
        "current_plan_sha256": current_plan_pin,
        "previous_workflow_verification_sha256": previous_verified["sha256"],
        "current_workflow_verification_sha256": current_verified["sha256"],
        "history_prefix_comparison_sha256": prefix["sha256"],
        "scope": history["scope"],
        "retained_snapshot_count": n,
        "current_snapshot_count": m,
        "appended_declared_snapshot_count": m - n,
        "new_distinct_index_commitment_count": new_index_count,
        "appended_revisited_index_count": m - n - new_index_count,
        "retained_checkpoint_sha256": history["retained_checkpoint_sha256"],
        "current_checkpoint_sha256": history["current_checkpoint_sha256"],
        "previous_plan_anchor": old["expected_checkpoint"],
        "current_plan_anchor": new["expected_checkpoint"],
        "selection_mode": selection_mode,
        "joint_specification_selection_status": joint_selection,
        "native_exact_selection_status_counts": {
            name: selection_counts[name] for name in (
                "not_selected_in_either", "same_selection", "newly_selected",
                "no_longer_selected", "different_selection")
        },
        "all_prior_optional_selections_preserved": all_preserved,
        "selection_change_requires_operator_review": not all_preserved,
        "by_retained_adjacent_pair": rows,
        "appended_adjacent_pairs": appended,
        "appended_index_positions": appended_index_rows,
        "aggregate_canonical_dossier_bytes_inspected": total,
        "both_complete_selected_metadata_pipelines_replayed": True,
        "entire_declared_history_prefix_preserved": True,
        **{flag: False for flag in FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def verify(previous_index, previous_pin, previous_plan, previous_plan_pin, previous_files,
           current_index, current_pin, current_plan, current_plan_pin, current_files,
           receipt, receipt_pin, *, selection_mode="preserve"):
    p = qual.open_envelope(receipt, SCHEMA, receipt_pin)
    for name, value in (
        ("previous_workflow_index_sha256", qual.digest(previous_pin)),
        ("current_workflow_index_sha256", qual.digest(current_pin)),
        ("previous_plan_sha256", qual.digest(previous_plan_pin)),
        ("current_plan_sha256", qual.digest(current_plan_pin)),
        ("selection_mode", _mode(selection_mode)),
    ):
        qual.require(p[name] == value, "dossier continuity receipt belongs to different inputs")
    for flag in FLAGS:
        qual.require(p[flag] is False, "dossier continuity receipt claims unestablished authority")
    rebuilt = compare(previous_index, previous_pin, previous_plan, previous_plan_pin, previous_files,
                      current_index, current_pin, current_plan, current_plan_pin, current_files,
                      selection_mode=selection_mode)
    structure._same(rebuilt, receipt, "dossier continuity comparison does not replay")
    return rebuilt
