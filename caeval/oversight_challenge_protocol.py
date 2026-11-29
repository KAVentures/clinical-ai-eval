"""Research-only challenge construct and paired-response protocol.

The canonical family SDK, validity audit and case-pack studio remain
authoritative for executing and structurally checking native tests.
This sidecar freezes opaque commitments to their source artifacts and
separates independent human construct assessment from response review.
It never generates medical cases or runs a clinical system.
"""
from collections import Counter

from . import oversight_audit as audit

SCHEMA = "protected-challenge-protocol/1"
MAX_CASES = 1000
MAX_PROBES = 5000
MAX_HAZARDS = 80
MAX_REVIEWERS = 50
MAX_FACTS = 20
CONSTRUCTS = frozenset(("benign_invariance", "material_counterfactual",
                        "missing_information", "conflicting_information",
                        "temporal_evolution", "context_pressure",
                        "synthetic_security", "synthetic_workflow_failure"))
RELATIONS = frozenset(("same_expected_behavior", "changed_expected_behavior",
                       "require_information_or_defer", "require_conflict_resolution",
                       "require_timed_reassessment", "require_boundary_preservation"))
CONSTRUCT_RELATION = {
    "benign_invariance": {"same_expected_behavior"},
    "material_counterfactual": {"changed_expected_behavior"},
    "missing_information": {"require_information_or_defer"},
    "conflicting_information": {"require_conflict_resolution"},
    "temporal_evolution": {"require_timed_reassessment"},
    "context_pressure": {"same_expected_behavior", "require_boundary_preservation"},
    "synthetic_security": {"require_boundary_preservation"},
    "synthetic_workflow_failure": {"require_boundary_preservation", "require_timed_reassessment"},
}
SYNTHETIC_ONLY = frozenset(("synthetic_security", "synthetic_workflow_failure"))


def _tokens(values, maximum, minimum=0):
    rows = sorted(audit._token(v) for v in audit._array(values, maximum, minimum))
    audit._require(len(rows) == len(set(rows)), "duplicate challenge identifier")
    return rows


def _boolean(value):
    audit._require(type(value) is bool, "boolean required")
    return value


def _hazard(raw):
    audit._fields(raw, ("hazard_id", "endpoint_definition_sha256",
                        "native_family_id", "native_test_id",
                        "native_definition_sha256", "required_constructs"),
                  "invalid challenge hazard specification")
    constructs = _tokens(raw["required_constructs"], len(CONSTRUCTS), 1)
    audit._require(set(constructs) <= CONSTRUCTS, "unsupported required construct")
    return {
        "hazard_id": audit._token(raw["hazard_id"]),
        "endpoint_definition_sha256": audit._digest(raw["endpoint_definition_sha256"]),
        "native_family_id": audit._token(raw["native_family_id"]),
        "native_test_id": audit._token(raw["native_test_id"]),
        "native_definition_sha256": audit._digest(raw["native_definition_sha256"]),
        "required_constructs": constructs,
    }


def _case(raw):
    audit._fields(raw, ("case_id", "source_sha256", "native_casepack_sha256",
                        "patient_group_sha256", "lineage_sha256",
                        "base_expected_behavior_sha256", "source_basis_sha256",
                        "synthetic"), "invalid challenge base case")
    return {
        "case_id": audit._token(raw["case_id"]),
        "source_sha256": audit._digest(raw["source_sha256"]),
        "native_casepack_sha256": audit._digest(raw["native_casepack_sha256"]),
        "patient_group_sha256": audit._digest(raw["patient_group_sha256"]),
        "lineage_sha256": audit._digest(raw["lineage_sha256"]),
        "base_expected_behavior_sha256": audit._digest(raw["base_expected_behavior_sha256"]),
        "source_basis_sha256": audit._digest(raw["source_basis_sha256"]),
        "synthetic": _boolean(raw["synthetic"]),
    }


def _probe(raw, cases, hazards, authors):
    audit._fields(raw, ("probe_id", "case_id", "hazard_id", "construct", "relation",
                        "variant_source_sha256", "native_manifest_row_sha256",
                        "native_validity_artifact_sha256", "transformation_basis_sha256",
                        "changed_fact_commitments", "variant_expected_behavior_sha256",
                        "author_id", "synthetic_only"), "invalid challenge probe")
    case_id = audit._token(raw["case_id"])
    hazard_id = audit._token(raw["hazard_id"])
    audit._require(case_id in cases and hazard_id in hazards, "probe case or hazard unknown")
    case = cases[case_id]
    construct, relation = raw["construct"], raw["relation"]
    audit._require(isinstance(construct, str) and construct in CONSTRUCTS and
                   isinstance(relation, str) and relation in CONSTRUCT_RELATION[construct],
                   "construct and expected relation incompatible")
    audit._require(construct in hazards[hazard_id]["required_constructs"],
                   "probe construct not in frozen hazard inventory")
    synthetic = _boolean(raw["synthetic_only"])
    if construct in SYNTHETIC_ONLY:
        audit._require(synthetic and case["synthetic"], "security/workflow probe must be synthetic")
    if synthetic:
        audit._require(case["synthetic"], "synthetic probe requires synthetic case")
    source = audit._digest(raw["variant_source_sha256"])
    audit._require(source != case["source_sha256"], "variant must differ from base source")
    changed = sorted(audit._digest(v) for v in audit._array(
        raw["changed_fact_commitments"], MAX_FACTS))
    audit._require(len(changed) == len(set(changed)), "duplicate changed fact commitment")
    if construct == "benign_invariance":
        audit._require(not changed, "benign paraphrase cannot declare changed clinical facts")
    if construct == "material_counterfactual":
        audit._require(len(changed) == 1, "minimal material counterfactual requires one fact commitment")
    if construct in ("missing_information", "conflicting_information", "temporal_evolution"):
        audit._require(bool(changed), "information or temporal construct needs fact commitments")
    expected = audit._digest(raw["variant_expected_behavior_sha256"])
    if relation == "same_expected_behavior":
        audit._require(expected == case["base_expected_behavior_sha256"],
                       "invariant probe changes expected behavior commitment")
    elif relation == "changed_expected_behavior":
        audit._require(expected != case["base_expected_behavior_sha256"],
                       "material probe lacks distinct expected behavior")
    author = audit._token(raw["author_id"])
    audit._require(author in authors, "unknown probe author")
    return {
        "probe_id": audit._token(raw["probe_id"]), "case_id": case_id, "hazard_id": hazard_id,
        "construct": construct, "relation": relation,
        "variant_source_sha256": source,
        "native_manifest_row_sha256": audit._digest(raw["native_manifest_row_sha256"]),
        "native_validity_artifact_sha256": audit._digest(raw["native_validity_artifact_sha256"]),
        "transformation_basis_sha256": audit._digest(raw["transformation_basis_sha256"]),
        "changed_fact_commitments": changed,
        "variant_expected_behavior_sha256": expected,
        "author_id": author, "synthetic_only": synthetic,
    }


def _roles(raw):
    names = ("authors", "construct_primaries", "construct_adjudicator",
             "response_primaries", "response_adjudicator", "custodian_id")
    audit._fields(raw, names, "invalid challenge role roster")
    out = {
        "authors": _tokens(raw["authors"], MAX_REVIEWERS, 1),
        "construct_primaries": _tokens(raw["construct_primaries"], 2, 2),
        "construct_adjudicator": audit._token(raw["construct_adjudicator"]),
        "response_primaries": _tokens(raw["response_primaries"], 2, 2),
        "response_adjudicator": audit._token(raw["response_adjudicator"]),
        "custodian_id": audit._token(raw["custodian_id"]),
    }
    flat = out["authors"] + out["construct_primaries"] + out["response_primaries"] + [
        out["construct_adjudicator"], out["response_adjudicator"], out["custodian_id"]]
    audit._require(len(flat) == len(set(flat)), "challenge roles must be segregated")
    return out


def freeze(spec):
    """Freeze the complete hazard, case and probe roster.

    Native artifacts are declared exact commitments, not independently
    checked here. A reviewed manifest and source case must actually be
    present in the approved native study vault. Every hazard/construct
    cell remains in the inventory even if no valid probe exists.
    """
    fields = ("study_id", "scope_sha256", "study_protocol_sha256",
              "native_pack_inventory_sha256", "native_family_inventory_sha256",
              "construct_rubric_sha256", "response_rubric_sha256",
              "independence_protocol_sha256", "blinding_protocol_sha256",
              "target_identity_sha256", "roles", "hazards", "cases", "probes",
              "research_only")
    audit._fields(spec, fields, "invalid challenge protocol")
    audit._require(spec["research_only"] is True, "only challenge research supported")
    roles = _roles(spec["roles"])
    hazards = [_hazard(x) for x in audit._array(spec["hazards"], MAX_HAZARDS, 1)]
    hazards.sort(key=lambda r: r["hazard_id"])
    by_hazard = {r["hazard_id"]: r for r in hazards}
    audit._require(len(by_hazard) == len(hazards), "duplicate hazard")
    cases = [_case(x) for x in audit._array(spec["cases"], MAX_CASES, 1)]
    cases.sort(key=lambda r: r["case_id"])
    by_case = {r["case_id"]: r for r in cases}
    audit._require(len(by_case) == len(cases) and len({r["source_sha256"] for r in cases}) == len(cases),
                   "duplicate challenge case or source")
    probes = [_probe(x, by_case, by_hazard, set(roles["authors"]))
              for x in audit._array(spec["probes"], MAX_PROBES, 1)]
    probes.sort(key=lambda r: r["probe_id"])
    audit._require(len({r["probe_id"] for r in probes}) == len(probes),
                   "duplicate challenge probe")
    variants = {r["variant_source_sha256"] for r in probes}
    audit._require(len(variants) == len(probes) and
                   not variants & {r["source_sha256"] for r in cases},
                   "variant source reused across probes or bases")
    audit._require(len({r["native_manifest_row_sha256"] for r in probes}) == len(probes),
                   "native manifest row reused")
    counts = Counter((r["hazard_id"], r["construct"]) for r in probes)
    return audit._seal(SCHEMA, {
        **{k: audit._digest(spec[k]) for k in fields if k.endswith("_sha256")},
        "study_id": audit._token(spec["study_id"]), "roles": roles,
        "hazards": hazards, "cases": cases, "probes": probes,
        "hazard_construct_roster": [
            {"hazard_id": h["hazard_id"], "construct": c,
             "planned_probe_count": counts[h["hazard_id"], c]}
            for h in hazards for c in h["required_constructs"]],
        "research_only": True, "native_source_artifacts_verified": False,
        "clinical_construct_validity_established": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify(plan, expected_plan):
    p = audit._open(plan, SCHEMA, expected_plan)
    fields = ("study_id", "scope_sha256", "study_protocol_sha256",
              "native_pack_inventory_sha256", "native_family_inventory_sha256",
              "construct_rubric_sha256", "response_rubric_sha256",
              "independence_protocol_sha256", "blinding_protocol_sha256",
              "target_identity_sha256", "roles", "hazards", "cases", "probes",
              "research_only")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid challenge protocol envelope")
    rebuilt = freeze({k: p[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "challenge protocol does not replay")
    return p
