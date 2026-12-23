"""Associate retained provider scope, local source review and combined CI observations.

This report is a release-review navigation index, not a second assurance
engine. Provider and source-packet assessments are fully replayed from
their respective inputs. The historical combined observation is checked
against its retained plan and exact local checkout, but native CI archives,
master traceability and clinical evidence must be separately replayed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_candidate_continuity as continuity
from . import issue160_combined_candidate_evidence as combined
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_provider_roster as provider
from . import issue160_source_review_packets as packets

SCHEMA = "issue160-integration-review-brief/1"
FLAGS = tuple(sorted(set(continuity.FLAGS) | set(provider.FLAGS) | set(packets.FLAGS) | {
    "combined_native_assessment_replayed",
    "provider_metadata_independently_authenticated",
    "independent_review_completed",
    "source_text_exported",
}))
LIMITATIONS = (
    "Provider exports and source packet observations are independently pinned and deterministically replayed.",
    "The combined observation is a historical summary, not native CI or master traceability replay.",
    "All three observations must identify the same source roster and exact tested checkout.",
    "No path or metadata task is independently resolved by this navigation report.",
    "No clinical qualification, supersession, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _preflight(plan, plan_pin, value, value_pin, roster, roster_pin,
               provider_plan, provider_plan_pin, provider_value, provider_pin,
               audit_value, audit_pin, packet, packet_pin):
    """Refuse cross-candidate receipts before provider or local Git replay."""
    p = combined._header(plan, plan_pin)
    c = gate.open_envelope(value, combined.REPORT, value_pin)
    pp = provider.check_plan(provider_plan, provider_plan_pin, roster, roster_pin)
    pr = gate.open_envelope(provider_value, provider.REPORT, provider_pin)
    ar = gate.open_envelope(audit_value, audit.REPORT, audit_pin)
    sp = gate.open_envelope(packet, packets.SCHEMA, packet_pin)
    same(c["plan_sha256"], plan_pin, "combined report belongs to a different plan")
    same(c["identity"], p["identity"], "combined observation identity differs")
    same(pp["identity"], p["identity"], "provider plan identity differs")
    same(pr["identity"], p["identity"], "provider observation identity differs")
    same(pr["plan_sha256"], provider_plan_pin, "provider observation belongs to different plan")
    for row in (p["dependency_roster_sha256"], pp["roster_sha256"], pr["roster_sha256"],
                ar["roster_sha256"], sp["roster_sha256"]):
        same(row, roster_pin, "review inputs belong to different source rosters")
    same(c["source"]["dependency_report_sha256"], audit_pin, "combined dependency audit pin differs")
    same(sp["audit_sha256"], audit_pin, "source packet audit pin differs")
    for key in ("core_release_id", "signing_release_id"):
        same(c[key], p[key], "combined observation release scope differs")
    for row in (ar, sp):
        same(row["main_commit"], p["identity"]["base_sha"], "source review base differs")
        same(row["candidate_pr"], p["identity"]["pr_number"], "source review PR differs")
        same(row["candidate_commit"], p["source_candidate_commit"], "source review candidate differs")
        same(row["candidate_tree_sha256"], c["checkout_binding"]["checkout_complete_tree_sha256"],
             "source review tree differs from tested checkout")
        same(row["repository"].casefold(), p["identity"]["repository"].casefold(),
             "source review repository differs")
    for row, flags in ((c, combined.FLAGS), (pr, provider.FLAGS), (ar, audit.FLAGS), (sp, packets.FLAGS)):
        gate.require(all(row[key] is False for key in flags), "input claims unestablished authority")
    return p


def _index(rows, key):
    result = {}
    for row in rows:
        number = row[key]
        gate.require(number not in result, "duplicate integration review subject")
        result[number] = row
    return result


def _review_rows(source, metadata, summary):
    source_rows = _index(source["branch_review_packets"], "dependency_pr")
    metadata_rows = _index(metadata["declared_dependencies"], "number")
    same(sorted(source_rows), sorted(metadata_rows), "declared dependency review rosters differ")
    mismatch = [n for n, row in sorted(source_rows.items()) if not row["all_proposed_paths_match_candidate"]]
    same(mismatch, summary["source"]["dependencies_requiring_review"], "combined source gap roster differs")
    rows = []
    for n in sorted(source_rows):
        s, m = source_rows[n], metadata_rows[n]
        same(s["head_commit"], m["frozen"]["head_commit"], "frozen dependency head differs")
        same(s["declared_base_commit"], m["frozen"]["base_commit"], "frozen dependency base differs")
        same(s["declared_base_ref"], m["frozen"]["base_ref"], "frozen dependency base ref differs")
        detail = m["observation"]["detail"]
        rows.append({
            "dependency_pr": n,
            "title": s["title"],
            "frozen_head": s["head_commit"],
            "observed_head": None if detail is None else detail["head"]["sha"],
            "observed_state": None if detail is None else detail["state"],
            "observed_merged": None if detail is None else detail["merged"],
            "provider_metadata_blockers": m["blockers"],
            "provider_exact_metadata_observed": m["exact_open_metadata_observed"],
            "candidate_exact_proposal_observed": s["all_proposed_paths_match_candidate"],
            "empty_proposal": s["empty_proposal"],
            "branch_review_task_id": s["branch_review_task_id"],
            "path_review_task_ids": s["path_review_task_ids"],
            "candidate_counts": s["candidate_counts"],
            "independent_review_required": True,
            "supersession_authorized": False,
        })
    return rows


def capture(repository, combined_plan, combined_plan_pin, combined_value, combined_pin,
            roster, roster_pin, provider_plan, provider_plan_pin, provider_value, provider_pin,
            export, export_pin, audit_value, audit_pin, packet, packet_pin):
    p = _preflight(combined_plan, combined_plan_pin, combined_value, combined_pin, roster, roster_pin,
                   provider_plan, provider_plan_pin, provider_value, provider_pin,
                   audit_value, audit_pin, packet, packet_pin)
    # Native provider replay does not execute network or candidate code.
    checked_provider = provider.verify(provider_value, provider_pin, provider_plan, provider_plan_pin,
                                       roster, roster_pin, export, export_pin)["payload"]
    checked_packet = packets.verify(packet, packet_pin, repository, audit_value, audit_pin,
                                    roster, roster_pin)["payload"]
    summary = continuity._snapshot(repository, combined_value, combined_pin)
    same(summary["identity"], p["identity"], "combined snapshot identity differs")
    same(summary["checkout_binding"]["source_candidate_commit"], p["source_candidate_commit"],
         "combined snapshot source candidate differs")
    rows = _review_rows(checked_packet, checked_provider, summary)
    raw = combined_value["payload"]["source"]
    same(len(rows), raw["declared_dependency_count"], "combined declared dependency count differs")
    blockers = (
        [{"origin": "combined", "label": label} for label in summary["blockers"]]
        + [{"origin": "provider_metadata", "label": label} for label in checked_provider["blockers"]]
    )
    result = gate.seal(SCHEMA, {
        "combined_plan_sha256": combined_plan_pin,
        "combined_observation_sha256": combined_pin,
        "provider_plan_sha256": provider_plan_pin,
        "provider_observation_sha256": provider_pin,
        "provider_export_sha256": export_pin,
        "source_roster_sha256": roster_pin,
        "dependency_audit_sha256": audit_pin,
        "source_packet_sha256": packet_pin,
        "identity": p["identity"],
        "source_candidate_commit": p["source_candidate_commit"],
        "core_release_id": p["core_release_id"],
        "signing_release_id": p["signing_release_id"],
        "checkout_binding": summary["checkout_binding"],
        "dependency_reviews": rows,
        "dependency_review_count": len(rows),
        "source_path_review_task_count": checked_packet["path_review_task_count"],
        "source_navigation_components": checked_packet["path_navigation_components"],
        "unclassified_open_pr_numbers": [row["number"] for row in checked_provider["unclassified_open_prs"]],
        "provider_refreshed_roster_proposal": checked_provider["refreshed_roster_proposal"],
        "provider_proposal_unavailable_reason": checked_provider["proposal_unavailable_reason"],
        "workflow": summary["workflow"],
        "jobs": summary["jobs"],
        "archive_report_pins": summary["archive_report_pins"],
        "unanchored_master_requirements": summary["source"]["unanchored_requirements"],
        "missing_source_anchors": summary["source"]["missing_anchors"],
        "observed_blockers": blockers,
        "observed_blocker_count": len(blockers),
        "combined_reported_observation_complete": summary["observed_complete"],
        "declared_provider_scope_metadata_matches_export": checked_provider["declared_scope_metadata_matches_observed_export"],
        "no_reported_combined_or_provider_blockers": not blockers,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "review brief exceeds limit")
    return result


def verify(report, pin, *inputs):
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs)
    same(report, result, "integration review brief does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    names = ("combined-plan", "combined-observation", "roster", "provider-plan",
             "provider-observation", "provider-export", "dependency-audit", "source-packet")
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        command.add_argument("--repository", required=True)
        for name in names:
            command.add_argument("--" + name, required=True)
            command.add_argument("--" + name + "-sha256", required=True)
        command.add_argument("--output", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        root = Path(a.repository).resolve(strict=True)
        out = Path(a.output)
        gate.require(not out.exists() and not out.is_symlink() and out.parent.is_dir(),
                     "new integration review brief required")
        resolved = out.resolve()
        gate.require(resolved != root and root not in resolved.parents,
                     "write brief outside reviewed repository")
        fields = [name.replace("-", "_") for name in names]
        for field in fields:
            gate._digest(getattr(a, field + "_sha256"))
        inputs = (a.repository, *(item for field in fields
                                  for item in (gate.read_json(getattr(a, field)), getattr(a, field + "_sha256"))))
        result = (capture(*inputs) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0 if result["payload"]["no_reported_combined_or_provider_blockers"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Integration review brief unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
