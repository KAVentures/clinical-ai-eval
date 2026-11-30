"""Closed, versioned registry of canonical protected research computations.

No dynamic module, callable, path, command or plugin name is taken from a
study package. This is a trusted offline orchestration layer; the existing
research modules retain their own schemas, input validation and analysis.
Private reviewer assignment keys and native authenticated clinical APIs
are deliberately excluded from this portable replay interface.
"""
from dataclasses import dataclass
from importlib import import_module

from . import oversight_audit as audit

VERSION = "protected-replay-registry/1"
VERSION_2 = "protected-replay-registry/2"


@dataclass(frozen=True)
class Method:
    method_id: str
    module: str
    schema: str
    arguments: tuple
    evidence_kind: str

    def descriptor(self):
        return {
            "method_id": self.method_id, "result_schema": self.schema,
            "arguments": list(self.arguments), "evidence_kind": self.evidence_kind,
            "private_key_argument_supported": False,
        }


def _method(key, module, schema, arguments, kind):
    return Method(key, module, schema, tuple(arguments.split()), kind)


# This list is part of the versioned format. Do not silently change a
# signature, schema or meaning in an existing registry version.
_METHODS = (
    _method("fixed_audit", "oversight_audit", "protected-physician-audit-report/1",
            "plan expected_plan receipt expected_draw reviews", "finite_frame"),
    _method("sequential_audit", "oversight_sequential", "protected-audit-sequential-report/1",
            "plan expected_plan draw expected_draw sequential expected_sequential scheduled expected_schedule snapshots",
            "finite_frame"),
    _method("model_assisted", "oversight_model_assisted", "protected-model-assisted-report/1",
            "plan expected_plan draw expected_draw assisted expected_assisted reviews", "finite_frame"),
    _method("reference_sensitivity", "oversight_reference_sensitivity", "protected-reference-error-report/1",
            "plan expected_plan draw expected_draw sensitivity expected_sensitivity reviews", "assumption_sensitivity"),
    _method("transport_sensitivity", "oversight_transport_sensitivity", "protected-target-transport-report/1",
            "plan expected_plan draw expected_draw transport expected_transport reviews", "assumption_sensitivity"),
    _method("evaluator_qualification", "oversight_evaluator_qualification", "protected-evaluator-qualification/1",
            "plan expected_plan draw expected_draw predictions expected_predictions reviews", "finite_frame"),
    _method("paired_evaluator", "oversight_paired_evaluator", "protected-paired-evaluator-report/1",
            "plan expected_plan draw expected_draw baseline expected_baseline candidate expected_candidate comparison expected_comparison reviews",
            "finite_frame"),
    _method("subgroup_qualification", "oversight_subgroup_qualification", "protected-audit-subgroup-report/1",
            "plan expected_plan draw expected_draw predictions expected_predictions locked expected_locked reviews",
            "finite_frame"),
    _method("inference_family", "oversight_inference_family", "protected-inference-family-report/1",
            "family expected_family members inputs", "finite_frame"),
    _method("panel", "oversight_panel_analysis", "protected-panel-analysis/1",
            "plan expected_plan draw expected_draw evaluators panel expected_panel reviews", "finite_frame"),
    _method("panel_contrasts", "oversight_panel_contrasts", "protected-panel-contrasts/1",
            "plan expected_plan draw expected_draw evaluators panel expected_panel reviews", "finite_frame_and_synthetic_stress"),
    _method("panel_replication", "oversight_panel_replication", "protected-panel-replication-report/1",
            "members plan expected_plan inputs", "external_cohort_research"),
    _method("workload_trial", "oversight_workload_inference", "protected-workload-trial-report/1",
            "base_plan expected_base plan expected_plan allocation expected_allocation observations expected_observations",
            "randomized_research"),
    _method("challenge", "oversight_challenge_analysis", "protected-challenge-analysis/1",
            "plan expected_plan construct_lock expected_construct outputs expected_outputs references expected_references",
            "enriched_challenge_descriptive"),
    _method("shadow_outcomes", "oversight_shadow_report", "protected-shadow-report/1",
            "snapshot expected_snapshot locked expected_protocol events expected_head as_of", "prospective_shadow_descriptive"),
    _method("shadow_screen", "oversight_shadow_performance", "protected-shadow-screen-performance/1",
            "snapshot expected_snapshot locked expected_protocol events expected_head as_of", "prospective_shadow_descriptive"),
    _method("shadow_signal", "oversight_shadow_signal", "protected-shadow-signal-report/1",
            "snapshot expected_snapshot locked expected_protocol plan expected_plan events expected_head as_of checkpoints",
            "assumption_dependent_surveillance"),
    _method("change_impact", "oversight_change_impact", "protected-change-impact-report/1",
            "baseline expected_baseline candidate expected_candidate inventory expected_inventory", "administrative_change_research"),
    _method("retest_progress", "oversight_retest_progress", "protected-retest-progress-report/1",
            "context tracking expected_tracking events expected_head", "administrative_change_research"),
    _method("responsibility_rehearsal", "oversight_responsibility_rehearsal", "protected-responsibility-rehearsal-report/1",
            "snapshot expected_snapshot policy expected_policy plan expected_plan traces", "synthetic_rehearsal"),
    _method("policy_benchmark", "oversight_policy_benchmark", "protected-audit-benchmark-report/1",
            "base_plan expected_base benchmark_plan expected_benchmark reference reveals", "fixed_reference_benchmark"),
)

REGISTRY = {entry.method_id: entry for entry in _METHODS}
if len(REGISTRY) != len(_METHODS):
    raise RuntimeError("duplicate protected replay method")


# Preserve the original method inventory and its digest byte for byte.
# New methods require the version-2 registry. Existing batches continue
# to replay against version 1 without silently migrating their identity.
_EXTENSION = _method("signed_shadow_federation", "oversight_federation_replay_bridge",
    "protected-shadow-federation-buyer-replay/1",
    "lock expected_lock recovery expected_recovery expected_head independent_pins",
    "prospective_shadow_signed_federation")
REGISTRY_2 = {**REGISTRY, _EXTENSION.method_id: _EXTENSION}


def get(method_id):
    audit._require(isinstance(method_id, str) and method_id in REGISTRY_2,
                   "unsupported protected replay method")
    return REGISTRY_2[method_id]


def for_jobs(jobs):
    return VERSION_2 if any(r["method_id"] not in REGISTRY for r in jobs) else VERSION


def inventory(version=VERSION):
    audit._require(version in (VERSION, VERSION_2), "unsupported replay registry version")
    methods = REGISTRY if version == VERSION else REGISTRY_2
    return audit._seal(version, {
        "methods": [methods[key].descriptor() for key in sorted(methods)],
        "excluded_methods": [
            {"method_id": "paired_target", "reason": "requires private reviewer mapping key"},
            {"method_id": "native_institution", "reason": "requires authenticated institutional execution"},
        ],
        "dynamic_execution_supported": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def analyze(method_id, inputs):
    """Call the existing canonical research analyzer and check its result.

    Every object is already bound to the independent batch-input manifest
    by the caller. The native analyzer additionally verifies its own
    independently pinned artifacts. Registry metadata does not assert
    clinical validity, actual source custody or uniform estimands.
    """
    method = get(method_id)
    audit._fields(inputs, method.arguments, "unexpected replay argument roster")
    module = import_module("." + method.module, package=__package__)
    report = module.analyze(*(inputs[name] for name in method.arguments))
    payload = audit._open(report, method.schema, report["sha256"])
    audit._require(isinstance(payload, dict), "unexpected canonical report payload")
    # Older analyzers may omit a particular authority field. Never
    # infer true authority from omission, and reject any explicit true
    # value or non-boolean value in these top-level clinical fields.
    for field in ("clinical_validation", "decision_grade", "deployment_authorized"):
        if field in payload:
            audit._require(payload[field] is False, "research result claims clinical authority")
    return report
