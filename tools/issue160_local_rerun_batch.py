"""Batch scoped local-rerun responses through the canonical review batch.

All responses must refer to the same independently retained original
journal and native changed-test report. Each local inspection and
response is verified against its exact selected evidence. The common
native report is replayed once per batch. The output embeds the ordinary
canonical batch proposal; no second note schema or journal is created.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import stat
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_changed_test_rerun_plan as selection
from . import issue160_local_focused_test_rerun as rerun
from . import issue160_integration_gate as gate
from . import issue160_local_rerun_handoff as supplement
from . import issue160_local_rerun_inspection as inspect
from . import issue160_native_changed_test_evidence as changed
from . import issue160_multi_dependency_content as content
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_batch as batch
from . import issue160_private_review_handoff as handoff
from . import issue160_private_review_snapshot as snapshot

PLAN = "issue160-local-rerun-review-batch-plan/1"
REPORT = "issue160-local-rerun-review-batch/1"
PREFLIGHT = "issue160-local-rerun-review-batch-preflight/1"
MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_ITEM_BYTES = 16 * 1024 * 1024
MAX_TOTAL_ASSOCIATIONS = 1024
PIN_FIELDS = ("handoff_sha256", "response_sha256", "supplement_sha256",
              "inspection_sha256", "local_rerun_sha256", "rerun_plan_sha256",
              "response_input_sha256")
ITEM_FIELDS = ("handoff", "response", "supplement", "inspection", "receipt",
               "rerun_plan", "response_input")
FLAGS = tuple(sorted(set(supplement.FLAGS) | set(batch.FLAGS) | {
    "local_invocations_independently_authenticated",
    "batch_accepted",
    "clinical_qualification_established",
}))
LIMITATIONS = (
    "All scoped test responses refer to the same exact original journal and native changed-test report.",
    "The response order is explicitly declared by the operator, not authenticated chronology.",
    "The original native changed-test report is reproduced once; each distinct local receipt inspection is separately reproduced.",
    "A local receipt records a claimed invocation, not authenticated or independently reproduced execution.",
    "Repeated path references and multiple reviewer responses are not independent test executions.",
    "The canonical ordinary batch preserves each self-declared observation, including disagreement, without voting or automated resolution.",
    "The embedded ordinary proposal is still an unaccepted journal suffix; no journal, task, requirement or deployment is changed.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _report_header(report, pin, journal, journal_pin):
    p = gate.open_envelope(report, changed.SCHEMA, pin)
    j = handoff._note_header(journal, journal_pin)
    gate.require(all(p[key] is False for key in changed.FLAGS)
                 and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "changed-test report claims unestablished authority")
    same(p["review_journal_sha256"], journal_pin, "batch changed-test journal is stale")
    same(p["native_provider_review_sha256"], j["native_provider_review_sha256"],
         "batch changed-test native review differs")
    same(p["identity"], j["identity"], "batch changed-test identity differs")
    gate._digest(p["candidate_tree_sha256"])
    return p, j


def _roster(rows):
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= batch.MAX_RESPONSES,
                 "bounded ordered local response roster required")
    result = []
    unique = {key: set() for key in ("handoff_sha256", "response_sha256", "supplement_sha256")}
    for row in rows:
        gate.fields(row, PIN_FIELDS)
        normalized = {key: gate._digest(row[key]) for key in PIN_FIELDS}
        for key, seen in unique.items():
            ident = normalized[key]
            gate.require(ident not in seen, "duplicate local response roster commitment")
            seen.add(ident)
        result.append(normalized)
    return result


def freeze(journal, journal_pin, report, report_pin, roster, *, authorized=False):
    gate.require(authorized is True, "explicit private local batch authorization required")
    p, j = _report_header(report, report_pin, journal, journal_pin)
    rows = _roster(roster)
    ordinary = batch.freeze(journal, journal_pin, [
        {key: row[key] for key in ("handoff_sha256", "response_sha256")} for row in rows
    ], authorized=True)
    return gate.seal(PLAN, {
        "journal_sha256": journal_pin,
        "changed_test_report_sha256": report_pin,
        "native_provider_review_sha256": j["native_provider_review_sha256"],
        "identity": p["identity"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "expected_prior_event_count": j["event_count"],
        "expected_prior_head_sha256": j["last_event_sha256"],
        "ordered_local_response_roster": rows,
        "ordinary_batch_plan": ordinary,
        "ordinary_batch_plan_sha256": ordinary["sha256"],
        "private_custody_required": True,
    })


def _plan(value, pin, journal, journal_pin, report, report_pin):
    p = gate.open_envelope(value, PLAN, pin)
    expected = freeze(journal, journal_pin, report, report_pin,
                      p["ordered_local_response_roster"], authorized=True)
    same(expected, value, "local batch plan does not reproduce")
    return p


def _size(item):
    size = len(gate.canonical(item))
    gate.require(0 < size <= MAX_ITEM_BYTES, "local batch item exceeds byte budget")
    return size


def _evidence_links(p, local, local_pin, receipt, receipt_pin, plan, plan_pin):
    l = gate.open_envelope(local, inspect.SCHEMA, local_pin)
    r = gate.open_envelope(receipt, rerun.SCHEMA, receipt_pin)
    q = gate.open_envelope(plan, selection.PLAN, plan_pin)
    for obj in (l, r, q):
        same(obj["identity"], p["identity"], "local batch item candidate identity differs")
        same(obj["candidate_tree_sha256"], p["candidate_tree_sha256"], "local batch item candidate tree differs")
        same(obj["changed_test_report_sha256"], p["changed_test_report_sha256"],
             "local batch item changed-test report differs")
    same(l["local_rerun_sha256"], receipt_pin, "local batch item inspection receipt differs")
    same(l["rerun_plan_sha256"], plan_pin, "local batch item inspection plan differs")
    same(r["rerun_plan_sha256"], plan_pin, "local batch item receipt plan differs")
    for obj, flags in ((l, inspect.FLAGS), (r, rerun.FLAGS), (q, selection.FLAGS)):
        gate.require(all(obj[key] is False for key in flags)
                     and obj["private_custody_required"] is True
                     and obj["independent_review_required"] is True
                     and type(obj["closed_task_count"]) is int and obj["closed_task_count"] == 0
                     and type(obj["closed_requirement_count"]) is int and obj["closed_requirement_count"] == 0,
                     "local batch item evidence claims unestablished authority")
    return l, r, q


def _retained_item(row, item, *, journal_pin, report_pin, identity, tree_pin=None):
    """Check all retained envelope and scoped-response commitments.

    This is metadata-only. It does not read the pinned Git objects, verify
    the original native report, or establish that a test was executed.
    Both native batch preflight and directory inspection use this path.
    """
    gate.fields(item, ITEM_FIELDS)
    h, response, value = (item[key] for key in ("handoff", "response", "supplement"))
    hp, rp, sp = (row[key] for key in ("handoff_sha256", "response_sha256", "supplement_sha256"))
    p, reviewer, _ = supplement._header(value, sp, h, hp)
    same(p["journal_sha256"], journal_pin, "local batch item journal differs")
    same(p["changed_test_report_sha256"], report_pin, "local batch item report differs")
    same(p["identity"], identity, "local batch item candidate identity differs")
    if tree_pin is not None:
        same(p["candidate_tree_sha256"], tree_pin, "local batch item candidate tree differs")
    for key in ("inspection_sha256", "local_rerun_sha256", "rerun_plan_sha256"):
        same(p[key], row[key], "local batch evidence commitment differs")
    same(gate.digest(item["response_input"]), row["response_input_sha256"],
         "local batch explicit response input differs")
    local, receipt, plan = (item[key] for key in ("inspection", "receipt", "rerun_plan"))
    lp, rr, pp = (row[key] for key in ("inspection_sha256", "local_rerun_sha256", "rerun_plan_sha256"))
    _evidence_links(p, local, lp, receipt, rr, plan, pp)
    q, observed = supplement._path_rows(local, lp)
    for key in ("local_python_version", "matching_original_python_minor",
                "execution_state_reported", "process_exit_code_reported"):
        same(p[key], q[key], "local batch supplement inspection scope differs")
    gate.open_envelope(response, handoff.RESPONSE, rp)
    for association in p["associations"]:
        path = association["path"]
        gate.require(path in observed, "local batch supplement path is absent from inspection")
        source = observed[path]
        gate.require(association["task_id"] in source["review_context_task_ids"],
                     "local batch supplement task is absent from inspection context")
        same(association["inspection_path_sha256"], gate.digest(source),
             "local batch supplement does not reproduce inspection path")
        for key in ("comparison_state", "original_ci_python_version", "original_ci_report_format",
                    "original_ci_path_state", "local_path_state", "original_ci_job_required_success_observed",
                    "original_ci_reported_outcome_counts", "local_reported_outcome_counts",
                    "local_minus_original_outcome_counts"):
            same(association[key], source[key], "local batch supplement does not reproduce inspection outcomes")
    expected = supplement.seal_response(value, sp, h, hp, reviewer, item["response_input"], authorized=True)
    same(expected, response, "local batch response does not reproduce")
    return {
        "handoff": h, "response": response,
        "local_inputs": (local, lp, receipt, rr, plan, pp),
        "association_ids": [entry["association_id"] for entry in p["associations"]],
        "paths": sorted({entry["path"] for entry in p["associations"]}),
        "tasks": sorted({entry["task_id"] for entry in p["associations"]}),
    }


def _item(row, item, report, report_pin, journal_pin):
    p = report["payload"]
    result = _retained_item(row, item, journal_pin=journal_pin, report_pin=report_pin,
                            identity=p["identity"], tree_pin=p["candidate_tree_sha256"])
    value = item["supplement"]
    chosen = [{"path": entry["path"], "task_id": entry["task_id"]} for entry in value["payload"]["associations"]]
    projected = supplement._project(item["handoff"], row["handoff_sha256"], item["inspection"],
                                    row["inspection_sha256"], report, report_pin, chosen)
    same(projected, value, "local batch supplement does not reproduce")
    return result


PREFLIGHT_FLAGS = tuple(sorted(set(FLAGS) | {
    "original_native_report_reproduced", "retained_local_inspections_reproduced",
    "journal_replayed", "canonical_batch_proposal_created",
    "native_archive_contents_verified", "resolution_source_entries_verified",
    "local_test_execution_reproduced",
}))
PREFLIGHT_LIMITATIONS = (
    "This metadata preflight uses the exact same input and response binding checks as native batch capture.",
    "Archive byte digests identify supplied bytes only; archive contents and original CI execution are not verified here.",
    "A resolution document and its independent pin must match the retained changed-test report; the source entries are not replayed.",
    "Selected associations and associations cited in explicit response rows are counted separately.",
    "Repeated path references or repeated inspection pins do not establish independently executed tests.",
    "No native Git objects, original journal chain or CI evidence are replayed and no journal suffix is proposed.",
    "All review obligations remain open; the full native batch replay is still mandatory.",
)


def _resolution_scope(report, resolutions, resolutions_pin):
    gate.require((resolutions is None) == (resolutions_pin is None),
                 "resolution and independent pin required together")
    expected = report["payload"]["resolutions_sha256"]
    same(resolutions_pin, expected, "resolution pin differs from changed-test report")
    if resolutions is not None:
        gate.open_envelope(resolutions, content.RESOLUTIONS, resolutions_pin)


def _preflight(plan, plan_pin, journal, journal_pin, report, report_pin, items, archives,
               resolutions, resolutions_pin):
    p = _plan(plan, plan_pin, journal, journal_pin, report, report_pin)
    changed._archives_preflight(archives)
    _resolution_scope(report, resolutions, resolutions_pin)
    rows = p["ordered_local_response_roster"]
    gate.require(isinstance(items, list) and len(items) == len(rows),
                 "exact local batch response item roster required")
    # Preflight the complete ordered roster and all independent pins
    # before reading Git objects or replaying the native CI package.
    total = 0
    validated = []
    associations = 0
    for row, item in zip(rows, items):
        total += _size(item)
        gate.require(total <= MAX_INPUT_BYTES, "local batch input budget exceeded")
        entry = _item(row, item, report, report_pin, journal_pin)
        associations += len(entry["association_ids"])
        gate.require(associations <= MAX_TOTAL_ASSOCIATIONS, "local batch association budget exceeded")
        validated.append(entry)
    _inspection_groups(validated)
    pairs = [(entry["handoff"], entry["response"]) for entry in validated]
    batch._preflight(p["ordinary_batch_plan"], p["ordinary_batch_plan_sha256"], journal, journal_pin, pairs)
    return p, validated, pairs


def _inspection_groups(validated):
    """Deduplicate by exact inspection digest with complete input equality."""
    groups = {}
    for entry in validated:
        local, lp, receipt, rr, plan, pp = entry["local_inputs"]
        if lp in groups:
            same(groups[lp], (local, lp, receipt, rr, plan, pp),
                 "reused local inspection inputs differ")
        else:
            groups[lp] = (local, lp, receipt, rr, plan, pp)
    return groups


def _preflight_response(row, item, entry, ordinal):
    """Minimize a checked response without note bodies or reviewer labels."""
    p = item["supplement"]["payload"]
    selected = {association["association_id"]: association for association in p["associations"]}
    cited = set()
    observations = []
    for index, observed in enumerate(item["response_input"], 1):
        ids = sorted(observed["association_ids"])
        gate.require(set(ids) <= set(selected), "response cites unselected local association")
        cited.update(ids)
        observations.append({
            "observation_ordinal": index,
            "task_id": observed["task_id"],
            "action": observed["action"],
            "association_ids": ids,
            "association_reference_count": len(ids),
            "responds_to_event_sha256": observed["responds_to_event_sha256"],
            "additional_evidence_reference_count": len(observed["additional_evidence_references"]),
            "task_closed": False,
        })
    unused = sorted(set(selected) - cited)
    return {
        "response_ordinal": ordinal,
        **row,
        "selected_association_ids": entry["association_ids"],
        "cited_association_ids": sorted(cited),
        "uncited_association_ids": unused,
        "selected_paths": entry["paths"],
        "cited_paths": sorted({selected[ident]["path"] for ident in cited}),
        "selected_task_ids": entry["tasks"],
        "cited_task_ids": sorted({selected[ident]["task_id"] for ident in cited}),
        "selected_association_count": len(selected),
        "distinct_cited_association_count": len(cited),
        "uncited_association_count": len(unused),
        "observation_count": len(observations),
        "observation_association_reference_count": sum(
            observation["association_reference_count"] for observation in observations),
        "observations": observations,
        "item_canonical_size_bytes": _size(item),
    }


def _preflight_archives(report, archives):
    """Record supplied archive byte commitments without parsing ZIP members."""
    environments = report["payload"]["environments"]
    gate.require(isinstance(environments, list) and
                 [row["python_version"] for row in environments] == list(tested.VERSIONS),
                 "retained changed-test environment roster differs")
    rows = []
    for env in environments:
        version = env["python_version"]
        raw = archives.get(version)
        receipt_pin = env["receipt_sha256"]
        if receipt_pin is not None:
            gate._digest(receipt_pin)
        rows.append({
            "python_version": version,
            "archive_supplied": raw is not None,
            "archive_size_bytes": None if raw is None else len(raw),
            "archive_sha256": None if raw is None else bundle._sha(raw),
            "retained_receipt_sha256": receipt_pin,
            "retained_receipt_state": env["receipt_state"],
            "archive_contents_verified": False,
            "test_execution_reproduced": False,
        })
    return rows


def _project_preflight(p, validated, plan_pin, journal, journal_pin, report, report_pin,
                       items, archives, resolutions_pin):
    """Project one already validated roster; never repeat native or metadata replay."""
    j = handoff._note_header(journal, journal_pin)
    rows = [_preflight_response(row, item, entry, ordinal)
            for ordinal, (row, item, entry) in enumerate(
                zip(p["ordered_local_response_roster"], items, validated), 1)]
    groups = _inspection_groups(validated)
    inspections = []
    for lp, (local, _, receipt, rr, rerun_plan, pp) in groups.items():
        linked = [row for row in rows if row["inspection_sha256"] == lp]
        inspections.append({
            "inspection_sha256": lp,
            "local_rerun_sha256": rr,
            "rerun_plan_sha256": pp,
            "response_ordinals": [row["response_ordinal"] for row in linked],
            "response_reference_count": len(linked),
            "distinct_selected_association_count": len({
                ident for row in linked for ident in row["selected_association_ids"]}),
            "distinct_cited_association_count": len({
                ident for row in linked for ident in row["cited_association_ids"]}),
            "local_python_version": local["payload"]["local_python_version"],
            "execution_state_reported": local["payload"]["execution_state_reported"],
            "process_exit_code_reported": local["payload"]["process_exit_code_reported"],
            "native_source_commitments_replayed": False,
            "test_execution_reproduced": False,
        })
    archive_rows = _preflight_archives(report, archives)
    selected = {ident for row in rows for ident in row["selected_association_ids"]}
    cited = {ident for row in rows for ident in row["cited_association_ids"]}
    observations = sum(row["observation_count"] for row in rows)
    result = gate.seal(PREFLIGHT, {
        "local_batch_plan_sha256": plan_pin,
        "ordinary_batch_plan_sha256": p["ordinary_batch_plan_sha256"],
        "journal_sha256": journal_pin,
        "changed_test_report_sha256": report_pin,
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "identity": p["identity"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "resolution_sha256": resolutions_pin,
        "prior_event_count": j["event_count"],
        "prior_head_sha256": j["last_event_sha256"],
        "response_count": len(rows),
        "ordered_response_rows": rows,
        "distinct_local_inspection_count": len(inspections),
        "inspection_rows": inspections,
        "selected_association_reference_count": sum(row["selected_association_count"] for row in rows),
        "distinct_selected_association_count": len(selected),
        "distinct_cited_association_count": len(cited),
        "distinct_uncited_association_count": len(selected - cited),
        "observation_association_reference_count": sum(
            row["observation_association_reference_count"] for row in rows),
        "distinct_selected_path_count": len({path for row in rows for path in row["selected_paths"]}),
        "distinct_cited_path_count": len({path for row in rows for path in row["cited_paths"]}),
        "distinct_selected_task_count": len({task for row in rows for task in row["selected_task_ids"]}),
        "distinct_cited_task_count": len({task for row in rows for task in row["cited_task_ids"]}),
        "observation_count": observations,
        "prospective_event_count_if_native_replay_succeeds": j["event_count"] + observations,
        "total_item_canonical_size_bytes": sum(row["item_canonical_size_bytes"] for row in rows),
        "archive_rows": archive_rows,
        "supplied_archive_count": sum(row["archive_supplied"] for row in archive_rows),
        "total_supplied_archive_bytes": sum(row["archive_size_bytes"] or 0 for row in archive_rows),
        "retained_input_bindings_checked": True,
        "native_replay_required": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in PREFLIGHT_FLAGS},
        "limitations": list(PREFLIGHT_LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "local batch preflight exceeds byte budget")
    return result


def preflight(plan, plan_pin, journal, journal_pin, report, report_pin, items, archives, *,
              resolutions=None, resolutions_pin=None, authorized=False):
    """Check compact inputs and exact bindings, without Git or native replay."""
    gate.require(authorized is True, "explicit private local batch preflight authorization required")
    p, validated, _ = _preflight(plan, plan_pin, journal, journal_pin, report, report_pin,
                                 items, archives, resolutions, resolutions_pin)
    return _project_preflight(p, validated, plan_pin, journal, journal_pin, report, report_pin,
                              items, archives, resolutions_pin)


def verify_preflight(value, pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private local batch preflight authorization required")
    gate.open_envelope(value, PREFLIGHT, pin)
    result = preflight(*inputs, authorized=True, **kwargs)
    same(value, result, "local batch preflight does not reproduce")
    return result


def _expected_preflight(value, pin):
    gate.require((value is None) == (pin is None), "expected preflight and independent pin required together")
    if value is not None:
        p = gate.open_envelope(value, PREFLIGHT, pin)
        gate.require(all(p[key] is False for key in PREFLIGHT_FLAGS)
                     and p["private_custody_required"] is True
                     and p["independent_review_required"] is True
                     and p["native_replay_required"] is True
                     and p["retained_input_bindings_checked"] is True
                     and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                     and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                     "expected preflight claims unestablished authority")


def capture(plan, plan_pin, journal, journal_pin, report, report_pin, items, archives, note_inputs, *,
            resolutions=None, resolutions_pin=None, expected_preflight=None,
            expected_preflight_pin=None, authorized=False):
    gate.require(authorized is True, "explicit private local batch authorization required")
    _expected_preflight(expected_preflight, expected_preflight_pin)
    p, validated, pairs = _preflight(plan, plan_pin, journal, journal_pin, report, report_pin, items,
                                     archives, resolutions, resolutions_pin)
    if expected_preflight is not None:
        observed = _project_preflight(p, validated, plan_pin, journal, journal_pin, report, report_pin,
                                      items, archives, resolutions_pin)
        same(expected_preflight, observed, "reviewed batch preflight does not reproduce")
    repository = note_inputs[-1][0]
    # The common report has an exact frozen digest and one set of native
    # inputs. Reproduce it once, never once for every returned response.
    changed.verify(report, report_pin, archives, *note_inputs, resolutions=resolutions,
                   resolutions_pin=resolutions_pin, authorized=True)
    replayed = _inspection_groups(validated)
    for local, lp, receipt, rr, rerun_plan, pp in replayed.values():
        inspect.verify(local, lp, repository, receipt, rr, rerun_plan, pp, report, report_pin,
                       authorized=True)
    ordinary = batch.capture(p["ordinary_batch_plan"], p["ordinary_batch_plan_sha256"],
                             journal, journal_pin, pairs, note_inputs, authorized=True)
    q = ordinary["payload"]
    summaries = []
    paths, tasks, associations = set(), set(), set()
    for row, entry, summary in zip(p["ordered_local_response_roster"], validated,
                                    q["ordered_response_summaries"]):
        same(summary["handoff_sha256"], row["handoff_sha256"], "ordinary response handoff differs")
        same(summary["response_sha256"], row["response_sha256"], "ordinary response pin differs")
        paths.update(entry["paths"])
        tasks.update(entry["tasks"])
        associations.update(entry["association_ids"])
        summaries.append({
            **row,
            "selected_association_ids": entry["association_ids"],
            "selected_paths": entry["paths"],
            "selected_task_ids": entry["tasks"],
            "proposed_event_sha256": summary["proposed_event_sha256"],
        })
    result = gate.seal(REPORT, {
        "local_batch_plan_sha256": plan_pin,
        "journal_sha256": journal_pin,
        "changed_test_report_sha256": report_pin,
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "identity": p["identity"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "ordinary_batch_plan_sha256": p["ordinary_batch_plan_sha256"],
        "ordinary_batch_proposal_sha256": ordinary["sha256"],
        "ordinary_batch_proposal": ordinary,
        "response_count": len(summaries),
        "ordered_local_response_summaries": summaries,
        "selected_association_reference_count": sum(len(entry["association_ids"]) for entry in validated),
        "distinct_selected_association_count": len(associations),
        "distinct_selected_path_count": len(paths),
        "distinct_selected_task_count": len(tasks),
        "distinct_local_inspection_count": len(replayed),
        "proposed_event_count": q["proposed_event_count"],
        "proposed_event_sha256": q["proposed_event_sha256"],
        "original_native_report_reproduced": True,
        "retained_local_inspections_reproduced": True,
        "operator_must_review_before_append": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "local batch proposal exceeds byte budget")
    return result


def verify(value, pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private local batch authorization required")
    gate.open_envelope(value, REPORT, pin)
    result = capture(*inputs, authorized=True, **kwargs)
    same(value, result, "local batch proposal does not reproduce")
    return result


def prepare_snapshot(value, pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private local batch snapshot authorization required")
    verified = verify(value, pin, *inputs, authorized=True, **kwargs)
    plan, plan_pin, journal, journal_pin, report, report_pin, items, archives, note_inputs = inputs
    p = plan["payload"]
    ordinary = verified["payload"]["ordinary_batch_proposal"]
    pairs = [(item["handoff"], item["response"]) for item in items]
    return snapshot.from_batch(ordinary, ordinary["sha256"], p["ordinary_batch_plan"],
                               p["ordinary_batch_plan_sha256"], journal, journal_pin, pairs,
                               note_inputs, authorized=True)


def _exact_members(root, names, *, label, regular=True):
    """Bound directory traversal by a declared finite member roster."""
    directory = Path(root)
    gate.require(directory.is_dir() and not directory.is_symlink(),
                 "private " + label + " directory required")
    expected = set(names)
    gate.require(len(expected) == len(names), "duplicate declared " + label + " member")
    found = {}
    for entry in directory.iterdir():
        gate.require(entry.name in expected and entry.name not in found
                     and not entry.is_symlink() and (not regular or entry.is_file()),
                     "unexpected " + label + " member")
        found[entry.name] = entry
    same(sorted(found), sorted(expected), label + " directory incomplete")
    return found


def _member_identity(info):
    """Portable observed file identity; deliberately excludes read-induced atime."""
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _capture_members(root, names, *, label, regular=True):
    """Capture a bounded roster and identities without following member symlinks.

    These are before/after observations, not an atomic filesystem snapshot.
    The caller must still verify the bytes and keep the source private.
    """
    root = Path(root)
    try:
        initial = root.lstat()
        gate.require(stat.S_ISDIR(initial.st_mode),
                     "private " + label + " directory required")
        found = _exact_members(root, names, label=label, regular=regular)
        members = []
        for name, entry in sorted(found.items()):
            info = entry.lstat()
            gate.require(stat.S_ISREG(info.st_mode) or
                         (not regular and stat.S_ISDIR(info.st_mode)),
                         "unexpected " + label + " member type")
            members.append((name, _member_identity(info)))
        root_identity = _member_identity(initial)
        gate.require(_member_identity(root.lstat()) == root_identity,
                     label + " directory changed during enumeration")
        return found, (root_identity, tuple(members))
    except OSError as exc:
        raise gate.GateError(label + " directory unavailable during enumeration") from exc


def _confirm_members(root, names, expected, *, label, regular=True):
    """Refuse an observed roster or identity change before returning evidence."""
    _, observed = _capture_members(root, names, label=label, regular=regular)
    gate.require(observed == expected, label + " directory changed during read")


def _read_items(root, count):
    gate.require(type(count) is int and 1 <= count <= batch.MAX_RESPONSES,
                 "invalid local batch directory item count")
    names = ["response-%03d.json" % index for index in range(1, count + 1)]
    found, before = _capture_members(root, names, label="local batch response")
    total = 0
    values = []
    for name in names:
        # Count actual read bytes, not just a pre-read stat that can become
        # stale. Each read is separately bounded and refuses nonregular files.
        remaining = MAX_INPUT_BYTES - total
        gate.require(remaining > 0, "local batch input budget exceeded")
        raw = bundle._read_regular(found[name], min(MAX_ITEM_BYTES, remaining))
        total += len(raw)
        gate.require(total <= MAX_INPUT_BYTES, "local batch input budget exceeded")
        values.append(bundle._json(raw))
    _confirm_members(root, names, before, label="local batch response")
    return values


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("freeze", "preflight", "verify-preflight", "capture", "verify", "prepare-snapshot", "verify-snapshot"):
        cmd = sub.add_parser(action)
        for key in ("journal", "journal-sha256", "changed-test-report", "changed-test-report-sha256", "output"):
            cmd.add_argument("--" + key, required=True)
        if action == "freeze":
            cmd.add_argument("--response-roster", required=True)
        else:
            cmd.add_argument("--archives", required=True)
        if action not in ("freeze", "preflight", "verify-preflight"):
            for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                        "repository", "package", "manifest-sha256", "package-sha256",
                        "provider-plan", "provider-plan-sha256", "provider-observation",
                        "provider-observation-sha256", "provider-export", "provider-export-sha256"):
                cmd.add_argument("--" + key, required=True)
        if action != "freeze":
            for key in ("batch-plan", "batch-plan-sha256", "responses", "batch-directory", "batch-manifest-sha256"):
                cmd.add_argument("--" + key)
            cmd.add_argument("--resolutions")
            cmd.add_argument("--resolutions-sha256")
        if action in ("capture", "verify", "prepare-snapshot", "verify-snapshot"):
            cmd.add_argument("--expected-preflight")
            cmd.add_argument("--expected-preflight-sha256")
        if action == "verify-preflight":
            cmd.add_argument("--preflight", required=True)
            cmd.add_argument("--preflight-sha256", required=True)
        if action in ("verify", "prepare-snapshot", "verify-snapshot"):
            cmd.add_argument("--proposal", required=True)
            cmd.add_argument("--proposal-sha256", required=True)
        if action in ("prepare-snapshot", "verify-snapshot"):
            cmd.add_argument("--candidate-directory", required=True)
        if action == "verify-snapshot":
            cmd.add_argument("--snapshot", required=True)
            cmd.add_argument("--snapshot-sha256", required=True)
        cmd.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def _input_mode(a):
    """Require exactly one complete, explicitly pinned batch input mode."""
    loose = (a.batch_plan, a.batch_plan_sha256, a.responses)
    packaged = (a.batch_directory, a.batch_manifest_sha256)
    if any(value is not None for value in packaged):
        gate.require(all(value is not None for value in packaged)
                     and all(value is None for value in loose),
                     "complete batch directory and manifest pin required without loose inputs")
        gate._digest(a.batch_manifest_sha256)
        return "directory", (a.batch_directory,)
    gate.require(all(value is not None for value in loose),
                 "complete loose batch plan, pin and responses required")
    gate._digest(a.batch_plan_sha256)
    return "loose", (a.responses,)


def _load_batch(a, mode, common):
    if mode == "directory":
        # Import here to avoid a module-level cycle: the publisher uses
        # this module's canonical plan and item schemas.
        from . import issue160_local_rerun_batch_directory as assembly
        manifest, plan, items = assembly.read(a.batch_directory, a.batch_manifest_sha256,
                                              authorized=a.confirm_private_custody)
        pin = manifest["payload"]["batch_plan_sha256"]
        p = _plan(plan, pin, *common)
        same(len(items), len(p["ordered_local_response_roster"]), "directory batch roster differs")
        return plan, pin, items
    plan = gate.read_json(a.batch_plan)
    p = _plan(plan, a.batch_plan_sha256, *common)
    items = _read_items(a.responses, len(p["ordered_local_response_roster"]))
    return plan, a.batch_plan_sha256, items


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        mode, roots = (None, ()) if a.action == "freeze" else _input_mode(a)
        metadata_only = a.action in ("preflight", "verify-preflight")
        protected = (() if a.action == "freeze" else (a.archives, *roots) if metadata_only else
                     (a.repository, a.events, a.archives, *roots))
        target = bundle._target(a.output, *protected)
        if a.action in ("prepare-snapshot", "verify-snapshot"):
            candidate = Path(a.candidate_directory).resolve()
            output = target.resolve()
            gate.require(candidate != output and candidate not in output.parents and output not in candidate.parents,
                         "snapshot receipt must be outside candidate directory")
            if a.action == "prepare-snapshot":
                snapshot._new_directory(a.candidate_directory, *protected)
            else:
                bundle._target(target, *protected, a.candidate_directory)
        journal, report = gate.read_json(a.journal), gate.read_json(a.changed_test_report)
        common = (journal, a.journal_sha256, report, a.changed_test_report_sha256)
        if a.action == "freeze":
            result = freeze(*common, gate.read_json(a.response_roster), authorized=a.confirm_private_custody)
        else:
            plan, plan_pin, items = _load_batch(a, mode, common)
            inputs = (plan, plan_pin, *common, items, tested._read_archives(a.archives))
            kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                          resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
            if not metadata_only:
                gate.require((a.expected_preflight is None) == (a.expected_preflight_sha256 is None),
                             "expected preflight and independent pin required together")
                if a.expected_preflight is not None:
                    expected = gate.read_json(a.expected_preflight)
                    _expected_preflight(expected, a.expected_preflight_sha256)
                    kwargs.update(expected_preflight=expected, expected_preflight_pin=a.expected_preflight_sha256)
                inputs = (*inputs, view.cli_inputs(a))
            if a.action == "preflight":
                result = preflight(*inputs, **kwargs)
            elif a.action == "verify-preflight":
                result = verify_preflight(gate.read_json(a.preflight), a.preflight_sha256, *inputs, **kwargs)
            elif a.action == "capture":
                result = capture(*inputs, **kwargs)
            else:
                proposal = (gate.read_json(a.proposal), a.proposal_sha256)
                if a.action == "verify":
                    result = verify(*proposal, *inputs, **kwargs)
                else:
                    computed = prepare_snapshot(*proposal, *inputs, **kwargs)
                    result, events = computed
                    if a.action == "prepare-snapshot":
                        snapshot.write_candidate(a.candidate_directory, result, events, *protected,
                                                 authorized=a.confirm_private_custody)
                    else:
                        result = snapshot.verify_candidate(gate.read_json(a.snapshot), a.snapshot_sha256,
                                                           a.candidate_directory, computed,
                                                           authorized=a.confirm_private_custody)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local rerun batch unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
