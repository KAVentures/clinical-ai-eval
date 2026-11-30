"""Capability source inventory plus bounded synthetic acceptance observations.

The existing source capability inventory and combined CI evidence assessor
remain canonical. This view joins their exact independently pinned scopes.
Neither source presence nor a synthetic fixture closes a qualification gate.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

if __package__:
    from . import issue160_capability_gate as capability
    from . import issue160_ci_evidence as ci
    from . import issue160_independent_replay as local
    from . import issue160_installed_acceptance as acceptance
    from . import issue160_integration_gate as gate
    from . import issue160_payload_receipts as receipts
    from . import issue160_release_evidence as combined
else:
    import issue160_capability_gate as capability
    import issue160_ci_evidence as ci
    import issue160_independent_replay as local
    import issue160_installed_acceptance as acceptance
    import issue160_integration_gate as gate
    import issue160_payload_receipts as receipts
    import issue160_release_evidence as combined

MAPPING = "issue160-capability-stage-mapping/1"
REPORT = "issue160-capability-acceptance-observations/1"
STAGE_STATES = ("receipt_revalidated", "stage_adverse", "not_observed")
ROW_STATES = ("source_anchors_unavailable", "no_synthetic_stage_mapping",
              "mapped_stage_receipts_incomplete", "mapped_stage_adverse",
              "mapped_synthetic_receipts_observed")
FLAGS = ("all_requirements_mapped", "all_runtime_acceptance_established",
         "independent_security_review_established", "research_method_qualification_established",
         "scientific_maturity_established", "clinical_validation", "external_governance_established",
         "source_code_review_completed", "release_authorized", "merge_authorized", "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(a, b, message):
    receipts.same(a, b, message)


def normalize_mapping(mapping, spec, spec_pin):
    """Normalize an independently reviewed, partial stage-to-row correspondence.

    This is a declared mapping of narrow synthetic observations, not a proof
    of semantic coverage. Rows without mapped stages remain visible.
    """
    normalized = capability._pinned_spec(spec, spec_pin)
    gate.fields(mapping, ("schema", "capability_spec_sha256", "scope_note", "rows"))
    require(mapping["schema"] == MAPPING, "unsupported capability mapping schema")
    same(mapping["capability_spec_sha256"], spec_pin, "stage mapping refers to another capability specification")
    known = {row["id"]: row for row in normalized["requirements"]}
    scope = capability._string(mapping["scope_note"])
    seen, rows = set(), []
    for row in capability._array(mapping["rows"], capability.MAX_ROWS, 0):
        gate.fields(row, ("id", "stages", "observation_scope"))
        ident = capability._identifier(row["id"])
        require(ident in known and ident not in seen, "unknown or duplicate capability mapping")
        require("runtime_acceptance" in known[ident]["gate_categories"], "mapped row lacks runtime gate")
        stages = capability._array(row["stages"], len(acceptance.STAGES))
        require(all(isinstance(stage, str) and stage in acceptance.STAGES for stage in stages)
                and len(set(stages)) == len(stages), "unknown or duplicate synthetic stage")
        seen.add(ident)
        rows.append({"id": ident, "stages": [s for s in acceptance.STAGES if s in stages],
                     "observation_scope": capability._string(row["observation_scope"])})
    return {"schema": MAPPING, "capability_spec_sha256": spec_pin, "scope_note": scope,
            "rows": sorted(rows, key=lambda row: row["id"])}


def pin_mapping(mapping, spec, spec_pin):
    return gate.digest(normalize_mapping(mapping, spec, spec_pin))


def _pinned_mapping(mapping, mapping_pin, spec, spec_pin):
    normalized = normalize_mapping(mapping, spec, spec_pin)
    same(gate.digest(normalized), gate._digest(mapping_pin), "independent stage mapping pin differs")
    return normalized


def stage_observations(installed):
    """Read exact native stage status from the verified original CI assessment."""
    if installed is None:
        return [{"stage": name, "observation": "not_observed", "native_state": None,
                 "receipt_sha256": None} for name in acceptance.STAGES]
    stages = installed["stages"]
    require(isinstance(stages, list) and len(stages) == len(acceptance.STAGES), "native stage roster differs")
    same([row["stage"] for row in stages], list(acceptance.STAGES), "native stage order differs")
    inventory = installed["native_receipts_revalidated"]
    require(isinstance(inventory, list) and len(inventory) <= len(stages), "native receipt roster differs")
    by_stage = {}
    for row in inventory:
        gate.fields(row, ("stage", "receipt_sha256"))
        stage = row["stage"]
        require(stage in acceptance.STAGES and stage not in by_stage, "duplicate or unknown native receipt stage")
        by_stage[stage] = gate._digest(row["receipt_sha256"])
    out = []
    for row in stages:
        stage, state = row["stage"], row["state"]
        require(state in acceptance.STATES, "native stage state unavailable")
        if state == "passed":
            same(gate._digest(row["receipt_sha256"]), by_stage.get(stage), "passed native stage lacks revalidated receipt")
            observation, digest = "receipt_revalidated", by_stage[stage]
        else:
            require(stage not in by_stage and row["receipt_sha256"] is None,
                    "adverse native stage carries passing receipt")
            observation, digest = "stage_adverse", None
        out.append({"stage": stage, "observation": observation, "native_state": state, "receipt_sha256": digest})
    same(installed["all_synthetic_stages_passed"], all(r["observation"] == "receipt_revalidated" for r in out),
         "native stage summary differs")
    return out


def _counts(rows, key, categories):
    counter = Counter(row[key] for row in rows)
    require(set(counter) <= set(categories), "unexpected capability observation category")
    return {category: counter[category] for category in categories}


def project(snapshot, mapping, evidence):
    """Project verified inputs; never infer runtime or clinical gate closure."""
    source = snapshot["payload"]
    release = evidence["payload"]
    identity = release["identity"]
    same(source["candidate_commit"], identity["checkout_sha"], "source inventory is not the tested checkout")
    same(source["spec_sha256"], mapping["capability_spec_sha256"], "stage mapping source specification differs")
    consistency = release["payload_consistency_report"]
    if consistency is not None:
        for pair in consistency["payload"]["pairs"].values():
            if pair is not None:
                same(pair["source_tree_sha256"], source["complete_tree_sha256"], "source inventory tree differs from payload comparison")
    original = release["original_ci_report"]["payload"]
    observed = stage_observations(original["installed"])
    by_stage = {row["stage"]: row for row in observed}
    by_id = {row["id"]: row for row in mapping["rows"]}
    require(len(by_id) == len(mapping["rows"]), "duplicate mapping row")
    require(set(by_id) <= {r["id"] for r in source["requirements"]}, "unknown mapping row")
    output = []
    for row in source["requirements"]:
        mapping_row = by_id.get(row["id"])
        stage_rows = [] if mapping_row is None else [by_stage[name] for name in mapping_row["stages"]]
        states = {stage["observation"] for stage in stage_rows}
        if row["state"] != "present_selected_sources_only":
            state = "source_anchors_unavailable"
        elif mapping_row is None:
            state = "no_synthetic_stage_mapping"
        elif "stage_adverse" in states:
            state = "mapped_stage_adverse"
        elif "not_observed" in states:
            state = "mapped_stage_receipts_incomplete"
        else:
            require(states == {"receipt_revalidated"}, "invalid mapped stage observations")
            state = "mapped_synthetic_receipts_observed"
        output.append({"id": row["id"], "stage": row["stage"], "requirement": row["requirement"],
                       "capability": row["capability"], "owner_role_proposed": row["owner_role_proposed"],
                       "source_state": row["state"], "selected_artifact_counts": row["artifact_counts"],
                       "remaining_gate": row["remaining_gate"],
                       "open_gates": [{"category": key, "state": "not_qualified_by_this_view"} for key in row["gate_categories"]],
                       "synthetic_observation_state": state,
                       "mapping_scope": None if mapping_row is None else mapping_row["observation_scope"],
                       "mapped_stage_observations": stage_rows,
                       "runtime_acceptance_established": False, "clinical_validation": False})
    return {"requirements": output, "row_count": len(output),
            "row_observation_counts": _counts(output, "synthetic_observation_state", ROW_STATES),
            "native_stage_observations": observed,
            "native_stage_counts": _counts(observed, "observation", STAGE_STATES),
            "release_level_evidence_observed": release["required_combined_evidence_observed"],
            "release_level_blockers": list(release["blockers"]),
            "independent_local_byte_replay_evaluated": False,
            **{name: False for name in FLAGS}}


def capture(repository, spec, spec_pin, snapshot, snapshot_pin, mapping, mapping_pin,
            evidence, evidence_pin, plan, plan_pin, run, jobs, artifacts,
            installed_archive=None, payload_archive=None):
    """Rebuild all source and CI inputs before joining their observation scope."""
    normalized = _pinned_mapping(mapping, mapping_pin, spec, spec_pin)
    source = capability.verify(repository, snapshot, snapshot_pin, spec, spec_pin)
    historical = combined.verify(evidence, evidence_pin, plan, plan_pin, run, jobs, artifacts,
                                 installed_archive, payload_archive)
    merge = local.local_merge_identity(repository, historical["payload"]["identity"])
    projection = project(source, normalized, historical)
    result = gate.seal(REPORT, {"issue": 160, "source_snapshot_sha256": snapshot_pin,
                               "capability_spec_sha256": spec_pin, "stage_mapping_sha256": mapping_pin,
                               "combined_evidence_sha256": evidence_pin, "combined_plan_sha256": plan_pin,
                               "identity": historical["payload"]["identity"], "local_merge": merge,
                               "mapping_scope_note": normalized["scope_note"], **projection})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "capability matrix exceeds portable report limit")
    return result


def verify(report, report_pin, *args):
    gate.open_envelope(report, REPORT, report_pin)
    result = capture(*args)
    same(result, report, "capability acceptance observation report differs from replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    pin = actions.add_parser("pin-mapping")
    for key in ("spec", "spec-sha256", "mapping"):
        pin.add_argument("--" + key, required=True)
    for action in ("capture", "verify"):
        cmd = actions.add_parser(action)
        for key in ("repository", "spec", "spec-sha256", "snapshot", "snapshot-sha256", "mapping", "mapping-sha256",
                    "evidence", "evidence-sha256", "plan", "plan-sha256", "run", "jobs", "artifacts", "output"):
            cmd.add_argument("--" + key, required=True)
        cmd.add_argument("--installed-archive")
        cmd.add_argument("--payload-archive")
        if action == "verify":
            cmd.add_argument("--report", required=True)
            cmd.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        spec, mapping = gate.read_json(args.spec), gate.read_json(args.mapping)
        if args.action == "pin-mapping":
            print(pin_mapping(mapping, spec, args.spec_sha256))
            return 0
        root = Path(args.repository).resolve(strict=True)
        output = Path(args.output).resolve()
        require(output != root and root not in output.parents, "write report outside reviewed repository")
        inputs = (args.repository, spec, args.spec_sha256, gate.read_json(args.snapshot), args.snapshot_sha256,
                  mapping, args.mapping_sha256, gate.read_json(args.evidence), args.evidence_sha256,
                  gate.read_json(args.plan), args.plan_sha256, gate.read_json(args.run), gate.read_json(args.jobs),
                  gate.read_json(args.artifacts), ci._archive_bytes(args.installed_archive) if args.installed_archive else None,
                  receipts.archive_bytes(args.payload_archive) if args.payload_archive else None)
        report = (verify(gate.read_json(args.report), args.report_sha256, *inputs)
                  if args.action == "verify" else capture(*inputs))
        gate.write_json(args.output, report)
        print(report["sha256"])
        # Valid incomplete matrices are useful. Exit 0 means the view replayed,
        # never that any capability gate, software acceptance or release passed.
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Capability acceptance evidence unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
