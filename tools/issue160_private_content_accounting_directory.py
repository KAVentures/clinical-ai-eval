"""Publish a complete private whole-tree accounting review directory.

One canonical component replay produces the plan, exact comparison,
native reconciliation, accounting view and every navigation export.
The manifest is published last and independently pinned. Original
inputs are never overwritten. Recipient-side inspection checks retained
bytes and internal commitments, not native replay or reviewer authority.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_multi_dependency_content as content
from . import issue160_native_content_accounting_view as accounting
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_private_content_accounting_export as export
from . import issue160_private_review_directory as directory

SCHEMA = "issue160-private-content-accounting-directory/1"
CUSTODY = "issue160-private-content-accounting-directory-custody/1"
MANIFEST = "accounting-manifest.json"
RECONCILIATION = "source-reconciliation.json"
PLAN = "content-plan.json"
CHECK = "content-check.json"
ACCOUNTING = "accounting-view.json"
RESOLUTIONS = "content-resolutions.json"
FORMATS = {fmt: ("accounting.html" if fmt == "html" else fmt + ".csv") for fmt in export.FORMATS}
REQUIRED = (RECONCILIATION, PLAN, CHECK, ACCOUNTING, *FORMATS.values())
MAX_DIRECTORY_BYTES = directory.MAX_DIRECTORY_BYTES
LIMITS = {name: gate.MAX_DOC_BYTES for name in (MANIFEST, RECONCILIATION, PLAN, CHECK, ACCOUNTING, RESOLUTIONS)}
LIMITS.update({name: export.MAX_HTML_BYTES if fmt == "html" else directory.MAX_CSV_BYTES
               for fmt, name in FORMATS.items()})
FLAGS = tuple(sorted(set(accounting.FLAGS) | {
    "manifest_author_authenticated", "clinical_qualification_established",
    "directory_safe_to_share", "encrypted_by_tool",
}))
LIMITATIONS = (
    "The directory is a deterministic convenience export of native source and review observations.",
    "The plan and check account for exact Git entries; semantic equivalence and test execution are not established.",
    "Derived HTML and CSV are private navigation views, not independent evidence.",
    "A manifest digest is not a signature, author authentication or approval.",
    "Retain the original native inputs and optional explicit resolution document independently.",
    "The output contains private metadata and is not encrypted by the tool.",
    "All requirements and review tasks remain open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _names(include):
    return sorted((*REQUIRED, *((RESOLUTIONS,) if include else ())))


def _members(files, include):
    same(sorted(files), _names(include), "accounting directory member roster differs")
    rows, total = [], 0
    for name in sorted(files):
        raw = files[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= LIMITS[name],
                     "invalid accounting member size")
        total += len(raw)
        gate.require(total <= MAX_DIRECTORY_BYTES, "accounting directory byte budget exceeded")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": directory._sha(raw)})
    return rows


def build(*note_inputs, resolutions=None, resolutions_pin=None, authorized=False):
    gate.require(authorized is True, "explicit private accounting directory authorization required")
    reconciled, plan, checked, value = accounting.capture_components(
        *note_inputs, resolutions=resolutions, resolutions_pin=resolutions_pin, authorized=True)
    p = value["payload"]
    files = {RECONCILIATION: directory._json(reconciled), PLAN: directory._json(plan),
             CHECK: directory._json(checked), ACCOUNTING: directory._json(value)}
    for fmt, name in FORMATS.items():
        files[name] = export._render(value, fmt)
    if resolutions is not None:
        files[RESOLUTIONS] = directory._json(resolutions)
    manifest = gate.seal(SCHEMA, {
        "identity": p["identity"],
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "review_journal_sha256": p["review_journal_sha256"],
        "dependency_audit_sha256": p["dependency_audit_sha256"],
        "reconciliation_sha256": reconciled["sha256"],
        "content_plan_sha256": plan["sha256"],
        "content_check_sha256": checked["sha256"],
        "accounting_view_sha256": value["sha256"],
        "resolutions_sha256": p["resolutions_sha256"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "expected_tree_sha256": p["expected_tree_sha256"],
        "candidate_difference_count": p["candidate_difference_count"],
        "remaining_required_resolution_count": p["remaining_required_resolution_count"],
        "exact_candidate_content_accounted_for": p["exact_candidate_content_accounted_for"],
        "all_declared_dependency_heads_ancestors": p["all_declared_dependency_heads_ancestors"],
        "members": _members(files, resolutions is not None),
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    files[MANIFEST] = directory._json(manifest)
    gate.require(len(files[MANIFEST]) <= LIMITS[MANIFEST] and
                 sum(map(len, files.values())) <= MAX_DIRECTORY_BYTES, "accounting directory byte budget exceeded")
    return manifest, files


def _manifest(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("identity", "native_provider_review_sha256", "review_journal_sha256",
                    "dependency_audit_sha256", "reconciliation_sha256", "content_plan_sha256",
                    "content_check_sha256", "accounting_view_sha256", "resolutions_sha256",
                    "candidate_tree_sha256", "expected_tree_sha256", "candidate_difference_count",
                    "remaining_required_resolution_count", "exact_candidate_content_accounted_for",
                    "all_declared_dependency_heads_ancestors", "members", "private_custody_required",
                    "independent_review_required", "closed_requirement_count", "closed_task_count",
                    *FLAGS, "limitations"))
    for key in ("native_provider_review_sha256", "review_journal_sha256", "dependency_audit_sha256",
                "reconciliation_sha256", "content_plan_sha256", "content_check_sha256",
                "accounting_view_sha256", "candidate_tree_sha256"):
        gate._digest(p[key])
    for key in ("resolutions_sha256", "expected_tree_sha256"):
        if p[key] is not None:
            gate._digest(p[key])
    for key in ("candidate_difference_count", "remaining_required_resolution_count", "closed_requirement_count", "closed_task_count"):
        gate.require(type(p[key]) is int and p[key] >= 0, "invalid manifest denominator")
    for key in ("exact_candidate_content_accounted_for", "all_declared_dependency_heads_ancestors"):
        gate.require(type(p[key]) is bool, "invalid manifest observation")
    same(p["exact_candidate_content_accounted_for"],
         p["candidate_difference_count"] == p["remaining_required_resolution_count"] == 0,
         "manifest content observation differs")
    if p["exact_candidate_content_accounted_for"]:
        same(p["expected_tree_sha256"], p["candidate_tree_sha256"], "manifest exact tree observation differs")
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and p["closed_requirement_count"] == p["closed_task_count"] == 0
                 and all(p[key] is False for key in FLAGS), "manifest claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "manifest limitations differ")
    members = p["members"]
    gate.require(isinstance(members, list), "invalid accounting member roster")
    names = _names(p["resolutions_sha256"] is not None)
    same([row["name"] for row in members], names, "accounting directory member roster differs")
    index, total = {}, 0
    for row in members:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(type(size) is int and 0 < size <= LIMITS[name], "invalid accounting member size")
        gate._digest(row["sha256"])
        total += size
        gate.require(total <= MAX_DIRECTORY_BYTES, "accounting directory byte budget exceeded")
        index[name] = row
    return p, index


def _read(root, pin):
    root = Path(root)
    entries, before = bundle._capture_directory(
        root, label="accounting", maximum_members=len(LIMITS))
    gate.require(MANIFEST in entries and set(entries) <= set(LIMITS),
                 "accounting directory roster differs")
    limits = {name: LIMITS[name] for name in entries}
    gate._preflight_directory_bytes(before, limits, MAX_DIRECTORY_BYTES)
    raw = bundle._read_regular(entries[MANIFEST], LIMITS[MANIFEST])
    value = bundle._json(raw)
    p, index = _manifest(value, pin)
    gate.require(raw == directory._json(value), "noncanonical accounting manifest bytes")
    names = [*index, MANIFEST]
    same(sorted(entries), sorted(names), "accounting directory roster differs")
    sizes = {name: row["size_bytes"] for name, row in index.items()}
    sizes[MANIFEST] = len(raw)
    gate._preflight_directory_bytes(before, limits, MAX_DIRECTORY_BYTES, exact_sizes=sizes)
    files, total = {MANIFEST: raw}, len(raw)
    for name, row in index.items():
        data = bundle._read_regular(entries[name], min(row["size_bytes"], MAX_DIRECTORY_BYTES - total))
        same(len(data), row["size_bytes"], "accounting member byte size differs")
        same(directory._sha(data), row["sha256"], "accounting member byte digest differs")
        files[name] = data
        total += len(data)
        gate.require(total <= MAX_DIRECTORY_BYTES, "accounting directory byte budget exceeded")
    bundle._confirm_directory(root, names, before, label="accounting")
    return value, files


def prepare(root, *note_inputs, resolutions=None, resolutions_pin=None, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private accounting directory authorization required")
    root = directory._location(root, note_inputs[-1][0], *protected)
    value, files = build(*note_inputs, resolutions=resolutions, resolutions_pin=resolutions_pin, authorized=True)
    root.mkdir(mode=0o700)
    for name in sorted(set(files) - {MANIFEST}):
        bundle._write_private(root / name, files[name])
    names = sorted(set(files) - {MANIFEST})
    entries, before = bundle._capture_directory(root, names, label="accounting publication")
    for name in names:
        gate.require(bundle._read_regular(entries[name], len(files[name])) == files[name],
                     "published accounting member differs")
    bundle._confirm_directory(root, names, before, label="accounting publication")
    bundle._write_private(root / MANIFEST, files[MANIFEST])
    retained, checked = _read(root, value["sha256"])
    same(retained, value, "published accounting manifest differs")
    gate.require(checked == files, "published accounting directory differs")
    return value


def verify(root, pin, *note_inputs, resolutions=None, resolutions_pin=None, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private accounting directory authorization required")
    root = directory._location(root, note_inputs[-1][0], *protected, existing=True)
    retained, files = _read(root, pin)
    p = retained["payload"]
    same(p["native_provider_review_sha256"], note_inputs[3], "directory provider review pin differs")
    same(p["resolutions_sha256"], resolutions_pin, "directory resolution pin differs")
    gate.require((resolutions is None) == (resolutions_pin is None), "resolution and independent pin required together")
    value, rebuilt = build(*note_inputs, resolutions=resolutions, resolutions_pin=resolutions_pin, authorized=True)
    same(retained, value, "accounting directory manifest does not reproduce")
    gate.require(files == rebuilt, "accounting directory does not reproduce")
    return value


def _envelope(files, name, schema, pin):
    value = bundle._json(files[name])
    gate.require(files[name] == directory._json(value), "noncanonical retained accounting JSON")
    return gate.open_envelope(value, schema, pin)


def _unique_rows(rows, key, expected, message):
    gate.require(isinstance(rows, list) and type(expected) is int and expected >= 0
                 and len(rows) == expected, message)
    index = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in index, message)
        index[ident] = row
    return index


def _check_retained_links(v, plan, checked, value):
    """Cross-check retained relationships without claiming underlying Git replay."""
    same(plan["candidate_pr"], v["identity"]["pr_number"], "retained candidate PR differs")
    for key, native_key in (("candidate_commit", "candidate_source_commit"),
                            ("reviewed_main_commit", "reviewed_main_commit")):
        same(plan[key], v[native_key], "retained source commit differs")
        same(checked[key], plan[key], "retained check commit differs")
        same(value[native_key], v[native_key], "retained accounting source differs")
    same(checked["roster_sha256"], plan["roster_sha256"], "retained roster differs")
    same(checked["candidate_path_count"], plan["candidate_path_count"], "retained candidate denominator differs")
    same(value["candidate_path_count"], checked["candidate_path_count"], "retained accounting denominator differs")
    same(value["expected_path_count"], checked["expected_path_count"], "retained expected denominator differs")
    same(plan["dependency_branch_count"], v["branch_count"], "retained branch denominator differs")
    same(plan["proposal_path_count"], v["unique_changed_path_count"], "retained unique path denominator differs")
    same(plan["proposal_reference_count"], v["source_path_reference_count"], "retained reference denominator differs")
    same(value["proposal_path_count"], plan["proposal_path_count"], "retained accounting path denominator differs")
    same(value["proposal_reference_count"], plan["proposal_reference_count"], "retained accounting reference denominator differs")
    same(value["outside_proposal_candidate_change_count"], plan["outside_proposal_candidate_change_count"],
         "retained outside-proposal denominator differs")
    same(value["observed_blockers"], v["observed_blockers"], "retained blocker roster differs")
    same(value["unclassified_open_pr_numbers"], v["unclassified_open_pr_numbers"], "retained provider roster differs")
    branches = _unique_rows(v["branches"], "dependency_pr", v["branch_count"], "retained branch roster differs")
    dependencies = _unique_rows(plan["dependencies"], "dependency_pr", plan["dependency_branch_count"],
                                "retained dependency roster differs")
    same(sorted(branches), sorted(dependencies), "retained dependency identities differ")
    for number, branch in branches.items():
        dependency = dependencies[number]
        for a, b in (("frozen_head_commit", "head_commit"), ("fork_commit", "fork_commit"),
                     ("changed_path_count", "changed_path_count"),
                     ("head_is_ancestor_of_candidate", "head_is_ancestor_of_candidate")):
            same(branch[a], dependency[b], "retained dependency observation differs")
    proposals = _unique_rows(plan["proposal_paths"], "path", plan["proposal_path_count"], "retained proposal path roster differs")
    navigation = _unique_rows(value["navigation_paths"], "path", value["accounted_navigation_path_count"],
                              "retained accounting navigation roster differs")
    differences = _unique_rows(checked["differences"], "path", checked["difference_count"], "retained difference roster differs")
    tasks = _unique_rows(value["linked_journal_tasks"], "journal_task_id", value["linked_distinct_journal_task_count"],
                         "retained task roster differs")
    gate.require(set(proposals) | set(differences) <= set(navigation), "retained accounting path omitted")
    reference_count = 0
    used = set()
    for path, row in navigation.items():
        refs = row["proposal_references"]
        same(len(refs), row["proposal_reference_count"], "retained path reference denominator differs")
        reference_count += len(refs)
        expected = proposals.get(path)
        if expected is None:
            gate.require(not refs, "retained unknown proposal reference")
        else:
            same(row["proposal_state"], expected["state"], "retained proposal state differs")
            same(len(refs), expected["proposal_reference_count"], "retained proposal denominator differs")
            old = {ref["dependency_pr"]: ref for ref in expected["proposal_references"]}
            same(sorted(old), sorted(ref["dependency_pr"] for ref in refs), "retained proposal reference identity differs")
            for ref in refs:
                for key in ("fork_entry", "proposed_entry", "candidate_state"):
                    same(ref[key], old[ref["dependency_pr"]][key], "retained proposal reference differs")
        same(row["candidate_difference"], differences.get(path), "retained path difference differs")
        gate.require(row["review_task_closed"] is False, "retained navigation claims review closure")
        context = row["review_context_task_ids"]
        gate.require(len(context) == len(set(context)) and set(context) <= set(tasks), "retained task context differs")
        same(sorted(set(row["direct_source_journal_task_ids"]) | set(row["prefix_related_journal_task_ids"]) |
                    {row["independent_native_review_task_id"]}), sorted(context), "retained path task links differ")
        used.update(context)
    same(reference_count, plan["proposal_reference_count"], "retained reference total differs")
    same(sorted(used), sorted(tasks), "retained distinct task linkage differs")
    gate.require(all(row["task_closed"] is False for row in tasks.values()), "retained tasks claim closure")
    for row in (v, value):
        gate.require(row["private_custody_required"] is True and row["independent_review_required"] is True
                     and type(row["closed_task_count"]) is int and row["closed_task_count"] == 0
                     and type(row["closed_requirement_count"]) is int and row["closed_requirement_count"] == 0,
                     "retained review authority differs")


def _check_retained_resolutions(value, plan, checked, resolution):
    """Check that the retained navigation reflects every explicit choice."""
    navigation = {row["path"]: row for row in value["navigation_paths"]}
    specified = {path: row for path, row in navigation.items() if row["explicit_specification"] is not None}
    if resolution is None:
        gate.require(not specified, "retained specifications lack a resolution document")
        same(checked["required_resolutions_specified"], 0, "retained required resolution count differs")
        same(checked["explicit_integration_edits_specified"], 0, "retained integration edit count differs")
        same(checked["remaining_required_resolution_paths"], plan["required_resolution_paths"],
             "retained unresolved roster differs")
        return
    same(resolution["candidate_commit"], plan["candidate_commit"], "retained resolution candidate differs")
    same(resolution["roster_sha256"], plan["roster_sha256"], "retained resolution roster differs")
    same(resolution["expected_tree_path_count"], checked["expected_path_count"],
         "retained resolution tree denominator differs")
    rows = resolution["rows"]
    index = _unique_rows(rows, "path", resolution["required_resolution_count"] + resolution["explicit_integration_edit_count"],
                         "retained resolution row denominator differs")
    same(sorted(index), sorted(specified), "retained specification path roster differs")
    required = set(plan["required_resolution_paths"])
    gate.require(required <= set(index), "retained required resolution missing")
    same(resolution["required_resolution_count"], len(required), "retained required resolution denominator differs")
    same(checked["required_resolutions_specified"], len(required), "retained required check count differs")
    same(checked["explicit_integration_edits_specified"], len(index) - len(required), "retained edit check count differs")
    same(checked["remaining_required_resolution_paths"], [], "retained required resolutions remain")
    for path, row in index.items():
        same(row["kind"], "required_source_resolution" if path in required else "explicit_integration_edit",
             "retained specification kind differs")
        nav = specified[path]
        same(nav["explicit_specification"], row, "retained explicit specification differs")
        basis = nav["basis_observation"]
        same(basis["basis_sha256"], row["basis_sha256"], "retained resolution basis differs")
        gate.require(basis["basis_approval_established"] is False, "retained resolution basis claims approval")


def inspect_custody(root, pin, *, authorized=False):
    """Check exact delivered bytes and inner commitments without Git or notes."""
    gate.require(authorized is True, "explicit private accounting custody authorization required")
    retained, files = _read(root, pin)
    p = retained["payload"]
    v = _envelope(files, RECONCILIATION, view.SCHEMA, p["reconciliation_sha256"])
    plan = _envelope(files, PLAN, content.PLAN, p["content_plan_sha256"])
    checked = _envelope(files, CHECK, content.REPORT, p["content_check_sha256"])
    value = _envelope(files, ACCOUNTING, accounting.SCHEMA, p["accounting_view_sha256"])
    for row, flags in ((v, view.FLAGS), (plan, content.FLAGS), (checked, content.FLAGS), (value, accounting.FLAGS)):
        gate.require(all(row[key] is False for key in flags), "retained report claims unestablished authority")
        same(row["dependency_audit_sha256"], p["dependency_audit_sha256"], "retained audit pin differs")
    for row in (v, value):
        for key in ("identity", "native_provider_review_sha256", "review_journal_sha256"):
            same(row[key], p[key], "retained review scope differs")
    for key in ("reconciliation_sha256", "content_plan_sha256", "content_check_sha256", "resolutions_sha256",
                "candidate_tree_sha256", "expected_tree_sha256", "candidate_difference_count",
                "remaining_required_resolution_count", "exact_candidate_content_accounted_for",
                "all_declared_dependency_heads_ancestors"):
        same(value[key], p[key], "retained accounting commitment differs")
    same(plan["candidate_tree_sha256"], p["candidate_tree_sha256"], "retained plan tree differs")
    same(checked["plan_sha256"], p["content_plan_sha256"], "retained check plan differs")
    same(checked["resolutions_sha256"], p["resolutions_sha256"], "retained check resolution differs")
    for key in ("candidate_tree_sha256", "expected_tree_sha256", "exact_candidate_content_accounted_for",
                "all_declared_dependency_heads_ancestors"):
        same(checked[key], p[key], "retained check observation differs")
    same(checked["difference_count"], p["candidate_difference_count"], "retained difference count differs")
    same(len(checked["remaining_required_resolution_paths"]), p["remaining_required_resolution_count"],
         "retained resolution count differs")
    _check_retained_links(v, plan, checked, value)
    q = None
    if p["resolutions_sha256"] is not None:
        q = _envelope(files, RESOLUTIONS, content.RESOLUTIONS, p["resolutions_sha256"])
        same(q["plan_sha256"], p["content_plan_sha256"], "retained resolution plan differs")
        same(q["dependency_audit_sha256"], p["dependency_audit_sha256"], "retained resolution audit differs")
        same(q["expected_tree_sha256"], p["expected_tree_sha256"], "retained resolution tree differs")
        gate.require(all(q[key] is False for key in content.FLAGS), "retained resolution claims authority")
    _check_retained_resolutions(value, plan, checked, q)
    result = gate.seal(CUSTODY, {
        "directory_manifest_sha256": pin,
        "identity": p["identity"],
        "content_plan_sha256": p["content_plan_sha256"],
        "content_check_sha256": p["content_check_sha256"],
        "accounting_view_sha256": p["accounting_view_sha256"],
        "resolutions_sha256": p["resolutions_sha256"],
        "member_count_including_manifest": len(files),
        "total_retained_bytes": sum(map(len, files.values())),
        "exact_retained_directory_bytes_match_independent_pin": True,
        "retained_report_scope_commitments_agree": True,
        "native_git_tree_replayed": False,
        "native_provider_review_replayed": False,
        "native_journal_replayed": False,
        "derived_html_and_csv_regenerated": False,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": [
            "Transport inspection checks retained bytes and commitments only.",
            "Original Git, package, review and journal inputs were not replayed.",
            "Derived navigation outputs were not independently regenerated.",
            "An independently obtained original digest is required to detect substitution.",
            "No author authentication, clinical qualification or approval is established.",
        ],
    })
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("prepare", "verify"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256", "directory"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--resolutions")
        command.add_argument("--resolutions-sha256")
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--accounting-manifest-sha256", required=True)
    command = sub.add_parser("inspect-custody")
    for key in ("directory", "accounting-manifest-sha256", "output"):
        command.add_argument("--" + key, required=True)
    command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "inspect-custody":
            target = bundle._target(a.output, a.directory)
            result = inspect_custody(a.directory, a.accounting_manifest_sha256, authorized=a.confirm_private_custody)
            gate.write_json(target, result)
        else:
            inputs = view.cli_inputs(a)
            protected = [a.events, a.package, a.review, a.plan, a.event_pins, a.provider_plan,
                         a.provider_observation, a.provider_export]
            if a.resolutions is not None:
                protected.append(a.resolutions)
            kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                          resolutions_pin=a.resolutions_sha256, protected=protected,
                          authorized=a.confirm_private_custody)
            result = (prepare(a.directory, *inputs, **kwargs) if a.action == "prepare" else
                      verify(a.directory, a.accounting_manifest_sha256, *inputs, **kwargs))
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private accounting directory unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
