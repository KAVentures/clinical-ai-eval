"""Publish and verify a private source refresh workspace from canonical receipts.

The directory contains the exact native refresh report, roster transition,
both canonical source audits and source review packets, and normalized
branch/path navigation. It excludes original provider exports, raw source
blobs and reviewer notes. Recipient custody checks reproduce internal
relationships only. Native verification requires all original pinned
provider inputs and the local Git objects.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_dependency_roster_transition as transition
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory
from . import issue160_provider_refresh_review as refresh
from . import issue160_source_review_packets as packets

SCHEMA = "issue160-provider-refresh-directory/1"
CUSTODY = "issue160-provider-refresh-directory-custody/1"
MANIFEST = "manifest.json"
DOCUMENTS = (
    ("refresh.json", refresh.SCHEMA),
    ("transition.json", transition.SCHEMA),
    ("previous-audit.json", audit.REPORT),
    ("proposed-audit.json", audit.REPORT),
    ("previous-packets.json", packets.SCHEMA),
    ("proposed-packets.json", packets.SCHEMA),
)
VIEWS = ("branches.csv", "paths.csv")
MEMBERS = tuple(name for name, _ in DOCUMENTS) + VIEWS
MAX_MANIFEST_BYTES = 64 * 1024
MAX_DIRECTORY_BYTES = directory.MAX_DIRECTORY_BYTES
FLAGS = tuple(sorted(set(refresh.FLAGS) | {
    "recipient_native_replay_performed", "provider_export_verified_by_recipient",
    "directory_safe_to_disclose", "directory_encrypted",
}))
LIMITATIONS = (
    "This private workspace retains canonical source review receipts and their deterministic navigation.",
    "Exact retained byte and envelope commitments are checked; they do not authenticate an author.",
    "Recipient custody recomputes packet projections and refresh links from retained source receipts.",
    "Recipient custody does not read native Git objects or reproduce the original provider export.",
    "The original independently retained provider and roster inputs remain necessary for native verification.",
    "Path names, source object identifiers and proposal metadata may be sensitive; the directory is not encrypted.",
    "All review obligations remain open; the proposed roster is not adopted.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _branch_csv(value):
    rows = []
    for row in value["payload"]["branch_review_links"]:
        rows.append((row["dependency_pr"], row["roster_state"], row["head_relation"], row["fork_relation"],
                     row["source_transition_branch_sha256"], row["previous_branch_review_task_id"],
                     row["current_branch_review_task_id"], row["previous_specific_path_task_count"],
                     row["current_specific_path_task_count"], row["tip_delta_path_count"],
                     row["all_nonempty_tip_delta_paths_match_current_candidate"],
                     row["all_nonempty_current_proposed_paths_match_candidate"],
                     row["linked_path_reference_count"], row["historical_scope_only"], False))
    same(len(rows), value["payload"]["distinct_branch_count"], "refresh branch export denominator differs")
    return directory._csv(("dependency_pr", "roster_state", "head_relation", "fork_relation",
                           "source_transition_branch_sha256", "previous_branch_review_task_id",
                           "current_branch_review_task_id", "previous_specific_path_task_count",
                           "current_specific_path_task_count", "tip_delta_path_count",
                           "all_nonempty_tip_delta_paths_match_current_candidate",
                           "all_nonempty_current_proposed_paths_match_candidate",
                           "linked_path_reference_count", "historical_scope_only", "dependency_closed"), rows)


def _path_csv(value):
    rows = []
    for branch in value["payload"]["branch_review_links"]:
        for row in branch["path_review_links"]:
            old, new = row["previous_review_link"], row["current_review_link"]
            rows.append((branch["dependency_pr"], row["path"], row["source_transition_path_sha256"],
                         directory._join(row["source_transition_reasons"]), row["proposal_transition"],
                         row["specific_task_transition"], old["state"], old["source_task_id"],
                         old["source_task_context_sha256"], old["path_proposed"],
                         new["state"], new["source_task_id"], new["source_task_context_sha256"],
                         new["path_proposed"],
                         None if row["previous_specific_review_reasons"] is None else
                         directory._join(row["previous_specific_review_reasons"]),
                         None if row["current_specific_review_reasons"] is None else
                         directory._join(row["current_specific_review_reasons"]), False, True))
    same(len(rows), value["payload"]["linked_path_reference_count"], "refresh path export denominator differs")
    return directory._csv(("dependency_pr", "path", "source_transition_path_sha256",
                           "source_transition_reasons", "proposal_transition", "specific_task_transition",
                           "previous_link_state", "previous_source_task_id", "previous_source_task_context_sha256",
                           "previous_path_proposed", "current_link_state", "current_source_task_id",
                           "current_source_task_context_sha256", "current_path_proposed",
                           "previous_specific_review_reasons", "current_specific_review_reasons",
                           "prior_review_carried_forward", "independent_review_required"), rows)


def _check_components(components, pins):
    gate.require(len(components) == len(DOCUMENTS) and len(pins) == len(DOCUMENTS),
                 "exact refresh component roster required")
    for (_, schema), value, pin in zip(DOCUMENTS, components, pins):
        gate.open_envelope(value, schema, pin)
    value, delta, old, new, old_packets, new_packets = components
    p = value["payload"]
    for key in ("provider_plan_sha256", "provider_report_sha256", "provider_export_sha256",
                "previous_roster_sha256", "proposed_roster_sha256"):
        gate._digest(p[key])
    # The canonical refresh projection validates source consistency
    # before regenerating both retained packet projections.
    rebuilt = refresh._project({"identity": p["identity"], "blockers": p["provider_metadata_blockers"]},
                               p["provider_plan_sha256"], p["provider_report_sha256"],
                               p["provider_export_sha256"], p["previous_roster_sha256"],
                               p["proposed_roster_sha256"], delta, old, new, old_packets, new_packets)
    same(rebuilt, value, "retained refresh projection differs")
    return p


def _limit(name):
    if name == MANIFEST:
        return MAX_MANIFEST_BYTES
    return gate.MAX_DOC_BYTES if name in dict(DOCUMENTS) else directory.MAX_CSV_BYTES


def _files(components):
    gate.require(len(components) == len(DOCUMENTS), "exact refresh component roster required")
    result, total = {}, 0

    def add(name, raw):
        nonlocal total
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= _limit(name),
                     "refresh directory member exceeds byte budget")
        gate.require(total + len(raw) <= MAX_DIRECTORY_BYTES,
                     "refresh directory aggregate byte budget exceeded")
        total += len(raw)
        result[name] = raw

    for (name, _), value in zip(DOCUMENTS, components):
        add(name, directory._json(value))
    add("branches.csv", _branch_csv(components[0]))
    add("paths.csv", _path_csv(components[0]))
    return result


def _manifest(components, files):
    same(sorted(files), sorted(MEMBERS), "refresh directory file roster differs")
    p = components[0]["payload"]
    pins = {name: value["sha256"] for (name, _), value in zip(DOCUMENTS, components)}
    rows = []
    total = 0
    for name in sorted(files):
        raw = files[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= _limit(name),
                     "refresh directory member exceeds byte budget")
        total += len(raw)
        gate.require(total <= MAX_DIRECTORY_BYTES, "refresh directory aggregate byte budget exceeded")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw),
                     "canonical_document_sha256": pins.get(name)})
    result = gate.seal(SCHEMA, {
        "identity": p["identity"],
        "previous_roster_sha256": p["previous_roster_sha256"],
        "proposed_roster_sha256": p["proposed_roster_sha256"],
        "provider_report_sha256": p["provider_report_sha256"],
        "refresh_review_sha256": components[0]["sha256"],
        "distinct_branch_count": p["distinct_branch_count"],
        "linked_path_reference_count": p["linked_path_reference_count"],
        "members": rows,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_dependency_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    raw = directory._json(result)
    gate.require(len(raw) <= MAX_MANIFEST_BYTES and total + len(raw) <= MAX_DIRECTORY_BYTES,
                 "refresh directory manifest or aggregate budget exceeded")
    return result


def build(*inputs, authorized=False):
    gate.require(authorized is True, "explicit private source refresh directory authorization required")
    components = refresh.capture_components(*inputs, authorized=True)
    files = _files(components)
    return _manifest(components, files), files


def _header(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("identity", "previous_roster_sha256", "proposed_roster_sha256",
                    "provider_report_sha256", "refresh_review_sha256", "distinct_branch_count",
                    "linked_path_reference_count", "members", "private_custody_required",
                    "independent_review_required", "closed_dependency_count",
                    "closed_requirement_count", *FLAGS, "limitations"))
    for key in ("previous_roster_sha256", "proposed_roster_sha256",
                "provider_report_sha256", "refresh_review_sha256"):
        gate._digest(p[key])
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_dependency_count"]) is int and p["closed_dependency_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in FLAGS), "refresh directory claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "refresh directory limitations differ")
    for key, limit in (("distinct_branch_count", 2 * audit.MAX_BRANCHES),
                       ("linked_path_reference_count", audit.MAX_REFERENCES)):
        gate.require(type(p[key]) is int and 0 <= p[key] <= limit, "invalid refresh directory denominator")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(MEMBERS), "refresh member roster differs")
    index = {}
    total = 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256", "canonical_document_sha256"))
        name = row["name"]
        gate.require(name in MEMBERS and name not in index, "invalid refresh directory member")
        gate.require(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= _limit(name),
                     "invalid refresh directory member size")
        total += row["size_bytes"]
        gate.require(total <= MAX_DIRECTORY_BYTES, "refresh directory aggregate byte budget exceeded")
        gate._digest(row["sha256"])
        if name in dict(DOCUMENTS):
            gate._digest(row["canonical_document_sha256"])
        else:
            gate.require(row["canonical_document_sha256"] is None, "refresh view claims canonical envelope")
        index[name] = row
    same([row["name"] for row in rows], sorted(MEMBERS), "refresh directory member order differs")
    return p, index


def read(root, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private source refresh directory authorization required")
    root = Path(root)
    names = (MANIFEST, *MEMBERS)
    entries, before = bundle._capture_directory(root, names, label="refresh")
    limits = {name: MAX_MANIFEST_BYTES if name == MANIFEST else _limit(name) for name in names}
    gate._preflight_directory_bytes(before, limits, MAX_DIRECTORY_BYTES)
    raw_manifest = bundle._read_regular(entries[MANIFEST], MAX_MANIFEST_BYTES)
    manifest = bundle._json(raw_manifest)
    p, index = _header(manifest, pin)
    gate.require(raw_manifest == directory._json(manifest), "noncanonical refresh directory manifest")
    sizes = {name: row["size_bytes"] for name, row in index.items()}
    sizes[MANIFEST] = len(raw_manifest)
    gate._preflight_directory_bytes(before, limits, MAX_DIRECTORY_BYTES, exact_sizes=sizes)
    total = len(raw_manifest)
    gate.require(total + sum(row["size_bytes"] for row in index.values()) <= MAX_DIRECTORY_BYTES,
                 "refresh directory aggregate byte budget exceeded")
    files = {}
    for name in sorted(index):
        row = index[name]
        raw = bundle._read_regular(entries[name], row["size_bytes"])
        same(len(raw), row["size_bytes"], "refresh directory member size differs")
        same(bundle._sha(raw), row["sha256"], "refresh directory member byte digest differs")
        total += len(raw)
        gate.require(total <= MAX_DIRECTORY_BYTES, "refresh directory aggregate byte budget exceeded")
        files[name] = raw
    components = tuple(bundle._json(files[name]) for name, _ in DOCUMENTS)
    pins = [index[name]["canonical_document_sha256"] for name, _ in DOCUMENTS]
    _check_components(components, pins)
    expected = _files(components)
    gate.require(files == expected, "refresh directory member bytes do not reproduce")
    same(_manifest(components, expected), manifest, "refresh directory manifest does not reproduce")
    bundle._confirm_directory(root, names, before, label="refresh")
    return manifest, files


def publish(root, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source refresh directory authorization required")
    target = directory._location(root, inputs[0])
    manifest, files = build(*inputs, authorized=True)
    target.mkdir(mode=0o700)
    created = []
    try:
        for name in sorted(files):
            path = target / name
            bundle._write_private(path, files[name])
            created.append(path)
        # Publish only after every committed member has been written.
        path = target / MANIFEST
        bundle._write_private(path, directory._json(manifest))
        created.append(path)
        actual, retained = read(target, manifest["sha256"], authorized=True)
        same(actual, manifest, "published refresh manifest differs")
        gate.require(retained == files, "published refresh directory differs")
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            target.rmdir()
        except OSError:
            pass
        raise
    return manifest


def inspect_custody(root, pin, *, authorized=False):
    manifest, _ = read(root, pin, authorized=authorized)
    p = manifest["payload"]
    return gate.seal(CUSTODY, {
        "manifest_sha256": pin,
        "identity": p["identity"],
        "previous_roster_sha256": p["previous_roster_sha256"],
        "proposed_roster_sha256": p["proposed_roster_sha256"],
        "provider_report_sha256": p["provider_report_sha256"],
        "refresh_review_sha256": p["refresh_review_sha256"],
        "distinct_branch_count": p["distinct_branch_count"],
        "linked_path_reference_count": p["linked_path_reference_count"],
        "exact_retained_bytes_match_manifest": True,
        "retained_packet_projections_reproduced": True,
        "retained_refresh_links_reproduced": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_dependency_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def verify(root, pin, *inputs, authorized=False):
    actual, retained = read(root, pin, authorized=authorized)
    expected, files = build(*inputs, authorized=authorized)
    same(actual, expected, "native refresh directory manifest differs")
    gate.require(retained == files, "native refresh directory bytes differ")
    return actual


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("publish", "verify", "inspect-custody"):
        command = sub.add_parser(action)
        command.add_argument("--directory", required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action != "publish":
            command.add_argument("--manifest-sha256", required=True)
            command.add_argument("--output", required=True)
        if action != "inspect-custody":
            for key in ("repository", "previous-roster", "previous-roster-sha256",
                        "provider-plan", "provider-plan-sha256", "provider-report",
                        "provider-report-sha256", "provider-export", "provider-export-sha256",
                        "proposed-roster", "proposed-roster-sha256"):
                command.add_argument("--" + key, required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        auth = a.confirm_private_custody
        if a.action == "inspect-custody":
            target = bundle._target(a.output, a.directory)
            result = inspect_custody(a.directory, a.manifest_sha256, authorized=auth)
        else:
            inputs = (a.repository, gate.read_json(a.previous_roster), a.previous_roster_sha256,
                      gate.read_json(a.provider_plan), a.provider_plan_sha256,
                      gate.read_json(a.provider_report), a.provider_report_sha256,
                      gate.read_json(a.provider_export), a.provider_export_sha256,
                      gate.read_json(a.proposed_roster), a.proposed_roster_sha256)
            if a.action == "publish":
                result = publish(a.directory, *inputs, authorized=auth)
                print(result["sha256"])
                return 0
            target = bundle._target(a.output, a.directory, a.repository)
            result = verify(a.directory, a.manifest_sha256, *inputs, authorized=auth)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source refresh directory unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
