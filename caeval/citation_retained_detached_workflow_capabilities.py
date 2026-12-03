"""Inspectable integration inventory for the detached citation research lane.

The existing generated family capabilities remain authoritative for
runnable clinical evaluation families. This inventory documents a
different layer: the installed detached research *operator interfaces*.
It checks actual parser contracts and callable API entry points, not
just filenames. It does not import clinical data or execute a study.

An available parser or API does not establish passing CI, merged code,
scientific maturity, clinical validity or a hospital installation.
Those remain separate gates and are explicitly unresolved by this
local inventory. The inventory intentionally does not query GitHub,
assume a branch was merged, or infer authority from an installed wheel.
"""
from __future__ import annotations

import argparse
import importlib

from . import citation_applicability as qual

SCHEMA = "citation-retained-detached-workflow-interface-inventory/1"
PREFIX = "caeval.citation_retained_detached_"
LIMITATIONS = (
    "This inventory checks installed module imports, callable entry points and argparse contracts only.",
    "Listed regression paths are acceptance targets, not evidence that tests passed or are installed in the wheel.",
    "Merged main, CI, packaging and cross-platform acceptance must be established independently.",
    "This inventory covers only the detached citation research workflow, not all of issue #160.",
    "No clinical study, independent scientific qualification or deployment authority is established.",
)


def _entry(key, cli, commands, apis, docs, tests, deps, requirements, limitation):
    return {
        "id": key, "cli_module": PREFIX + cli,
        "commands": commands,
        "api": [(PREFIX + module, names) for module, names in apis],
        "documentation": docs,
        "regression_targets": tests,
        "dependencies": deps,
        "issue_160_sections": requirements,
        "limitation": limitation,
    }


# A deliberately bounded declared roster, not discovery by importing
# arbitrary files or evaluating names supplied by a caller.
ENTRIES = (
    _entry("native_history", "history_cli", ("inspect", "verify"),
           (("history", ("inspect", "verify")),),
           ("docs/CITATION_HISTORICAL_DETACHED_SEQUENCE.md",),
           ("tests_unit/test_citation_retained_detached_history.py",
            "tests_unit/test_citation_retained_pair_header_preflight.py"),
           (), ("2", "8", "13"),
           "Detached transport inspection; original scientific replay and chronology are not established."),
    _entry("history_and_revision_diagnostics", "diagnostics_cli",
           ("inspect-structure", "verify-structure", "compare-prefix", "revision-bounds", "verify-revision-bounds"),
           (("history_structure", ("inspect", "verify", "prefix_compare")),
            ("revision_sensitivity", ("report", "verify"))),
           ("docs/CITATION_DETACHED_HISTORY_DIAGNOSTICS.md",),
           ("tests_unit/test_citation_retained_detached_history_structure.py",
            "tests_unit/test_citation_retained_detached_revision_bounds.py",
            "tests_unit/test_citation_retained_detached_revision_sensitivity.py",
            "tests_unit/test_citation_retained_detached_diagnostics_cli.py"),
           ("native_history",), ("2", "4", "8", "13"),
           "Necessary aggregate count ranges; no clinical confidence interval or task assignment."),
    _entry("joint_aggregate_diagnostic", "joint_diagnostic_cli",
           ("freeze-spec", "inspect-structure", "verify-structure", "diagnose", "verify-diagnostic"),
           (("sensitivity_structure", ("inspect", "verify")),
            ("joint_diagnostic", ("freeze_spec", "report", "verify")),
            ("transport_constraints", ("analyze",))),
           ("docs/CITATION_DETACHED_AGGREGATE_CONSISTENCY.md",),
           ("tests_unit/test_citation_retained_detached_sensitivity_structure.py",
            "tests_unit/test_citation_retained_detached_transport_constraints.py",
            "tests_unit/test_citation_retained_detached_joint_diagnostic.py",
            "tests_unit/test_citation_retained_detached_joint_metadata_clis.py"),
           ("history_and_revision_diagnostics",), ("2", "4", "13"),
           "Bounded aggregate feasibility; separate strata do not establish joint task reconstruction."),
    _entry("sensitivity_history", "sensitivity_history_cli", ("inspect", "verify"),
           (("sensitivity_history", ("inspect", "verify")),),
           ("docs/CITATION_DETACHED_AGGREGATE_CONSISTENCY.md",),
           ("tests_unit/test_citation_retained_detached_sensitivity_history.py",),
           ("native_history", "history_and_revision_diagnostics"), ("2", "4", "8", "13"),
           "Conservative repeated-change counts; no independent encounter or trajectory inference."),
    _entry("native_exact_matrix_comparison", "native_revision_comparison_cli", ("inspect", "verify"),
           (("native_revision_comparison", ("inspect", "verify")),),
           ("docs/CITATION_DETACHED_AGGREGATE_CONSISTENCY.md",),
           ("tests_unit/test_citation_retained_detached_native_revision_comparison.py",
            "tests_unit/test_citation_retained_native_matrix_regression.py"),
           ("history_and_revision_diagnostics",), ("2", "4", "13"),
           "Checks disclosed exact matrices against necessary ranges; raw reference replay remains separate."),
    _entry("integrated_dossier", "workflow_cli", ("freeze-plan", "build", "verify"),
           (("workflow_plan", ("freeze", "open_plan")),
            ("workflow", ("build", "verify"))),
           ("docs/CITATION_DETACHED_INTEGRATED_DOSSIER.md",),
           ("tests_unit/test_citation_retained_detached_workflow.py",
            "tests_unit/test_citation_retained_detached_workflow_cli.py"),
           ("joint_aggregate_diagnostic", "sensitivity_history", "native_exact_matrix_comparison"),
           ("2", "8", "10", "13"),
           "Replay of selected metadata calculations; not original scientific validation."),
    _entry("native_intake", "workflow_intake_cli",
           ("freeze-source", "derive", "replay-source", "inspect-intake", "build-dossier"),
           (("workflow_intake", ("freeze_spec", "derive", "inspect", "build_dossier", "replay")),),
           ("docs/CITATION_DETACHED_WORKFLOW_INTAKE.md",),
           ("tests_unit/test_citation_retained_detached_workflow_intake.py",
            "tests_unit/test_citation_retained_detached_workflow_intake_cli.py",
            "tests_unit/test_citation_retained_workflow_replay_header.py"),
           ("integrated_dossier",), ("2", "8", "10", "13"),
           "Derived history pins require independent retention; no source authorship or raw study validation."),
    _entry("dossier_continuity", "workflow_continuity_cli", ("compare", "verify"),
           (("workflow_continuity", ("compare", "verify")),),
           ("docs/CITATION_DETACHED_DOSSIER_CONTINUITY.md",),
           ("tests_unit/test_citation_retained_detached_workflow_continuity.py",
            "tests_unit/test_citation_retained_detached_workflow_continuity_cli.py"),
           ("integrated_dossier",), ("2", "8", "10", "13"),
           "Declared prefix and selection comparison; not transfer or renewal of clinical claims."),
    _entry("review_projection", "workflow_review_cli", ("review", "verify", "brief", "verify-brief"),
           (("workflow_review", ("review", "verify")),
            ("workflow_review_brief", ("brief", "verify"))),
           ("docs/CITATION_DETACHED_DOSSIER_REVIEW.md",),
           ("tests_unit/test_citation_retained_detached_workflow_review.py",
            "tests_unit/test_citation_retained_detached_workflow_review_cli.py",
            "tests_unit/test_citation_retained_detached_workflow_review_brief.py",
            "tests_unit/test_citation_retained_detached_workflow_integration.py"),
           ("integrated_dossier",), ("2", "8", "10", "13"),
           "Restricted aggregate reviewer view; no ranking, patient-level inference, or authorization."),
)


def _argument(action):
    if isinstance(action, argparse._HelpAction):
        return None
    qual.require(action.option_strings, "inventory encountered unsupported positional argument")
    qual.require(all(name.startswith("--") for name in action.option_strings),
                 "inventory encountered unsupported option alias")
    default = action.default
    if isinstance(default, (list, tuple)):
        default = list(default)
    qual.require(default is None or type(default) in (str, bool, int, float, list),
                 "unsupported command default")
    if isinstance(default, list):
        qual.require(all(x is None or type(x) in (str, bool, int, float) for x in default),
                     "unsupported command default item")
    choices = None if action.choices is None else list(action.choices)
    qual.require(choices is None or all(type(x) in (str, int, bool) for x in choices),
                 "unsupported command choice")
    kind = (
        "append" if isinstance(action, argparse._AppendAction)
        else "flag" if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction))
        else "store"
    )
    qual.require(action.type in (None, str, int, float), "unsupported command argument converter")
    return {
        "options": list(action.option_strings),
        "destination": action.dest,
        "required": action.required,
        "nargs": action.nargs,
        "kind": kind,
        "converter": None if action.type is None else action.type.__name__,
        "choices": choices,
        "default": default,
    }


def _parser_contract(parser, expected):
    qual.require(isinstance(parser, argparse.ArgumentParser), "invalid interface parser")
    sub = [action for action in parser._actions if isinstance(action, argparse._SubParsersAction)]
    qual.require(len(sub) == 1 and sub[0].required and sub[0].dest == "action",
                 "interface command selection must be required")
    actions = sub[0].choices
    qual.require(set(actions) == set(expected), "interface subcommand roster differs from inventory")
    rows = []
    for name in expected:
        command = actions[name]
        arguments = [item for item in (_argument(action) for action in command._actions) if item is not None]
        flags = {flag for item in arguments for flag in item["options"]}
        required = {flag for item in arguments if item["required"] for flag in item["options"]}
        qual.require(len(flags & {"--out", "--out-dir"}) == 1 and
                     len(required & {"--out", "--out-dir"}) == 1,
                     "private output must be explicit and required")
        rows.append({
            "command": name, "arguments": arguments,
            "private_output_option": next(iter(required & {"--out", "--out-dir"})),
            "required_option_count": len(required),
            "argument_count": len(arguments),
        })
    return rows


def _available(entry):
    cli = importlib.import_module(entry["cli_module"])
    qual.require(callable(getattr(cli, "parser", None)) and callable(getattr(cli, "main", None)),
                 "declared CLI entry point unavailable")
    commands = _parser_contract(cli.parser(), entry["commands"])
    apis = []
    for module_name, names in entry["api"]:
        module = importlib.import_module(module_name)
        for name in names:
            qual.require(callable(getattr(module, name, None)), "declared API entry point unavailable")
        apis.append({"module": module_name, "callables": list(names)})
    return {
        "capability_id": entry["id"],
        "cli_module": entry["cli_module"],
        "commands": commands,
        "api_entry_points": apis,
        "documentation_paths": list(entry["documentation"]),
        "regression_target_paths": list(entry["regression_targets"]),
        "dependency_capability_ids": list(entry["dependencies"]),
        "issue_160_sections": list(entry["issue_160_sections"]),
        "known_limitation": entry["limitation"],
        "installed_parser_and_callable_contract_checked": True,
        "tests_executed_by_inventory": False,
        "merged_main_verified_by_inventory": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }


def inspect():
    """Generate an exact deterministic inventory of the installed interfaces.

    Failure to import or a contract mismatch aborts; there is no success
    record that silently drops a missing declared interface.
    """
    seen = set()
    rows = []
    for entry in ENTRIES:
        qual.require(entry["id"] not in seen and set(entry["dependencies"]) <= seen,
                     "inventory dependency order or identity differs")
        rows.append(_available(entry))
        seen.add(entry["id"])
    return qual.seal(SCHEMA, {
        "capability_count": len(rows),
        "cli_subcommand_count": sum(len(row["commands"]) for row in rows),
        "api_callable_count": sum(len(a["callables"]) for row in rows for a in row["api_entry_points"]),
        "regression_target_count": len({path for row in rows for path in row["regression_target_paths"]}),
        "capabilities": rows,
        "installed_interface_contracts_checked": True,
        "tests_executed_by_inventory": False,
        "merged_main_verified_by_inventory": False,
        "hospital_deployment_verified": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
        "classification": "software_interface_inventory_only",
        "limitations": list(LIMITATIONS),
    })


def verify(receipt, pin):
    p = qual.open_envelope(receipt, SCHEMA, pin)
    for flag in ("tests_executed_by_inventory", "merged_main_verified_by_inventory",
                 "hospital_deployment_verified", "clinical_validation", "decision_grade", "deployment_authorized"):
        qual.require(p[flag] is False, "interface inventory claims unestablished authority")
    rebuilt = inspect()
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "interface inventory does not reproduce")
    return rebuilt
