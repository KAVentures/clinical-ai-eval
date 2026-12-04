"""Native supplemental review inventory; bounded static observations only.

An independently pinned historical commit report is replayed before reading
the selected ordinary blobs. Static features route human review; they never
certify safety, infer execution behavior or close a source obligation.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
import sys

from . import issue160_additive_supplement_review as boundary
from . import issue160_commit_scope_review as history
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_private_source_preview as preview

REPORT = "issue160-supplement-review-inventory/1"
MAX_ROWS = 1000
MAX_AST_NODES = 50000
MAX_WORKFLOW_NODES = 15000
MAX_FEATURES = 1000
MAX_NAME = 256
FLAGS = tuple(sorted(set(boundary.FLAGS) | {
    "source_semantically_reviewed", "security_review_completed",
    "static_analysis_exhaustive", "source_execution_verified",
    "workflow_safety_established", "independent_review_completed",
}))
LIMITATIONS = (
    "The exact native history is independently replayed before source reads.",
    "All selected path and distinct historical entry contexts remain visible.",
    "Only bounded ordinary text blobs are read; unavailable text is not treated as safe.",
    "Python syntax features and YAML fields are observations, not execution traces.",
    "Dynamic calls, aliases, dependency code and shell behavior are not resolved.",
    "Static categories are review aids, not severity estimates or approvals.",
    "No review, clinical qualification, release or merge authority is inferred.",
)
REVIEW_REASONS = (
    "manual_source_review", "historical_nonfinal_content_review",
    "workflow_execution_review", "python_execution_review",
    "test_assertion_review", "document_claim_review",
    "structured_receipt_review", "unavailable_static_observation",
    "original_or_outside_scope_change", "nonordinary_entry_review",
)
CALL_ROOTS = {
    "subprocess": "process", "os": "os", "pathlib": "filesystem",
    "shutil": "filesystem", "tempfile": "filesystem", "socket": "network",
    "urllib": "network", "requests": "network", "httpx": "network",
    "http": "network", "ssl": "network", "pickle": "serialization",
    "marshal": "serialization", "importlib": "dynamic_import",
    "ctypes": "native_code", "eval": "dynamic_execution",
    "exec": "dynamic_execution", "compile": "dynamic_execution",
    "__import__": "dynamic_import", "open": "filesystem",
    "getattr": "dynamic_lookup", "setattr": "dynamic_lookup",
    "globals": "dynamic_lookup", "locals": "dynamic_lookup",
}


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _small_name(value):
    return isinstance(value, str) and 0 < len(value) <= MAX_NAME


def _counter(rows, keys=None):
    counts = Counter(rows)
    return {key: counts[key] for key in (sorted(counts) if keys is None else keys)}


def _bounded_names(names):
    unique = sorted(set(names))
    gate.require(len(unique) <= MAX_FEATURES and all(_small_name(x) for x in unique),
                 "static feature name budget exceeded")
    return unique


def _call_name(node):
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
        if len(names) > 24:
            return None
    if isinstance(node, ast.Name):
        names.append(node.id)
        return ".".join(reversed(names))
    return None


def _import_names(node):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        prefix = "." * node.level + (node.module or "")
        return [prefix + ":" + alias.name for alias in node.names]
    return []


def python_features(text):
    """Report syntax-level names and counts without importing the module."""
    try:
        tree = ast.parse(text, mode="exec")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {"state": "python_parse_unavailable"}
    imports, calls, definitions, patterns = [], [], [], []
    node_count, dynamic_calls, assert_count = 0, 0, 0
    aliases = {}
    try:
        for node in ast.walk(tree):
            node_count += 1
            if node_count > MAX_AST_NODES:
                return {"state": "python_ast_budget_exceeded"}
            imports.extend(_import_names(node))
            if isinstance(node, ast.Import):
                for a in node.names:
                    aliases.setdefault(a.asname or a.name.split(".")[0], set()).add(a.name)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                for a in node.names:
                    aliases.setdefault(a.asname or a.name, set()).add(
                        (node.module or "") + "." + a.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                definitions.append(node.name)
            if isinstance(node, ast.Call):
                name = _call_name(node.func)
                if name is None:
                    dynamic_calls += 1
                else:
                    calls.append(name)
            if isinstance(node, ast.Assert):
                assert_count += 1
        for name in calls:
            root = name.split(".")[0]
            alternatives = {name}
            alternatives.update(alias + name[len(root):] for alias in aliases.get(root, ()))
            for alt in alternatives:
                group = CALL_ROOTS.get(alt.split(".")[0])
                if group:
                    patterns.append(group)
        return {
            "state": "python_ast_observed",
            "node_count": node_count,
            "import_names": _bounded_names(imports),
            "definition_names": _bounded_names(definitions),
            "syntactic_call_names": _bounded_names(calls),
            "call_feature_counts": _counter(patterns),
            "unresolved_call_expression_count": dynamic_calls,
            "assert_statement_count": assert_count,
        }
    except (gate.GateError, RecursionError, MemoryError):
        return {"state": "python_feature_budget_exceeded"}


def _yaml_object(text):
    # BaseLoader keeps YAML 1.1 words such as "on" as strings. Reject
    # aliases, custom tags and duplicate keys instead of guessing semantics.
    import yaml

    class UniqueLoader(yaml.BaseLoader):
        pass

    def mapping(loader, node):
        result = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node)
            gate.require(isinstance(key, str) and key not in result,
                         "nonstring or duplicate workflow key")
            result[key] = loader.construct_object(value_node)
        return result

    UniqueLoader.add_constructor("tag:yaml.org,2002:map", mapping)
    for count, token in enumerate(yaml.scan(text), 1):
        gate.require(count <= MAX_WORKFLOW_NODES, "workflow token budget exceeded")
        gate.require(not isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken,
                                             yaml.tokens.TagToken)),
                     "workflow aliases, anchors and explicit tags not observed")
    return yaml.load(text, Loader=UniqueLoader)


def _mapping(value):
    gate.require(isinstance(value, dict), "workflow mapping required")
    return value


def _permissions(value):
    if value is None:
        return {"state": "not_declared", "entries": {}}
    if isinstance(value, str):
        gate.require(value in ("read-all", "write-all"), "unsupported permission shorthand")
        return {"state": value, "entries": {}}
    row = _mapping(value)
    gate.require(all(_small_name(k) and v in ("read", "write", "none")
                     for k, v in row.items()), "unsupported permission declaration")
    return {"state": "explicit_mapping", "entries": row}


def _triggers(value):
    if isinstance(value, str):
        return _bounded_names([value])
    if isinstance(value, list):
        return _bounded_names(value)
    return _bounded_names(_mapping(value))


def _reference(value):
    gate.require(_small_name(value), "unsupported action reference")
    if value.startswith("./"):
        state = "local_reference"
    elif value.startswith("docker://"):
        state = "container_reference"
    elif "@" in value:
        ref = value.rsplit("@", 1)[1]
        state = "full_sha1_reference" if len(ref) == 40 and all(
            c in "0123456789abcdef" for c in ref) else "mutable_or_unclassified_reference"
    else:
        state = "unclassified_reference"
    return {"reference": value, "state": state}


def workflow_features(text):
    """Inspect explicit workflow declarations, never evaluate expressions."""
    try:
        workflow = _mapping(_yaml_object(text))
        jobs = _mapping(workflow.get("jobs"))
        gate.require(0 < len(jobs) <= MAX_FEATURES, "workflow job budget exceeded")
        rows = []
        for name, value in sorted(jobs.items()):
            gate.require(_small_name(name), "unsupported workflow job identifier")
            job = _mapping(value)
            steps = job.get("steps", [])
            gate.require(isinstance(steps, list) and len(steps) <= MAX_FEATURES,
                         "workflow step budget exceeded")
            actions = []
            if "uses" in job:
                actions.append(_reference(job["uses"]))
            run_count, env_count, conditional_steps, secret_markers = 0, 0, 0, 0
            for step in steps:
                step = _mapping(step)
                if "uses" in step:
                    actions.append(_reference(step["uses"]))
                run_count += "run" in step
                env_count += "env" in step
                conditional_steps += "if" in step
                # Only presence of a textual marker, not its value or a
                # determination that a secret reaches the invoked action.
                secret_markers += "secrets." in gate.canonical(step).decode("ascii")
            rows.append({
                "job_id": name,
                "permissions": _permissions(job.get("permissions")),
                "has_job_condition": "if" in job,
                "has_job_environment": "environment" in job,
                "has_matrix_strategy": "strategy" in job,
                "has_service_declarations": "services" in job,
                "has_container_declaration": "container" in job,
                "step_count": len(steps),
                "run_step_count": run_count,
                "environment_step_count": env_count,
                "conditional_step_count": conditional_steps,
                "step_secret_marker_count": secret_markers,
                "action_references": actions,
            })
        return {
            "state": "workflow_declarations_observed",
            "triggers": _triggers(workflow.get("on")),
            "permissions": _permissions(workflow.get("permissions")),
            "has_workflow_environment": "env" in workflow,
            "job_count": len(rows),
            "jobs": rows,
        }
    except (ValueError, TypeError, RecursionError, ImportError, MemoryError):
        return {"state": "workflow_parse_unavailable"}
    except Exception as exc:
        # PyYAML parser/scanner errors have a dependency-specific hierarchy.
        # Do not silently hide arbitrary programming errors.
        import yaml
        if isinstance(exc, yaml.YAMLError):
            return {"state": "workflow_parse_unavailable"}
        raise


def json_features(text):
    try:
        obj = json.loads(text, object_pairs_hook=gate._unique, parse_constant=gate._constant)
        kind = type(obj).__name__
        return {
            "state": "json_structure_observed",
            "root_type": kind,
            "top_level_keys": _bounded_names(obj) if isinstance(obj, dict) else [],
            "top_level_item_count": len(obj) if isinstance(obj, (dict, list)) else None,
        }
    except (ValueError, TypeError, RecursionError, MemoryError):
        return {"state": "json_parse_unavailable"}


def observe(category, lines):
    if lines is None:
        return {"state": "text_unavailable"}
    text = "".join(lines)
    if category in ("review_tool", "review_test"):
        return python_features(text)
    if category == "review_workflow":
        return workflow_features(text)
    if category == "retained_specification_or_observation":
        return json_features(text)
    if category == "operator_documentation":
        return {
            "state": "document_structure_observed",
            "heading_line_count": sum(line.startswith("#") for line in lines),
            "code_fence_marker_count": sum(line.lstrip().startswith("```") for line in lines),
        }
    return {"state": "outside_scope_static_observation_not_attempted"}


def _review_reasons(path, classification, category, meta, features, final):
    reasons = ["manual_source_review"]
    if not final:
        reasons.append("historical_nonfinal_content_review")
    categories = {
        "review_workflow": "workflow_execution_review",
        "review_tool": "python_execution_review",
        "review_test": "test_assertion_review",
        "operator_documentation": "document_claim_review",
        "retained_specification_or_observation": "structured_receipt_review",
    }
    if category in categories:
        reasons.append(categories[category])
    if meta["preview_state"] != "text_available" or not features["state"].endswith("_observed"):
        reasons.append("unavailable_static_observation")
    if classification in ("original_entry_changed", "outside_declared_scope"):
        reasons.append("original_or_outside_scope_change")
    if classification == "nonordinary_entry" or meta["entry"]["mode"] != "100644":
        reasons.append("nonordinary_entry_review")
    return sorted(set(reasons))


def _contexts(report):
    """Retain distinct path/entry contexts, including both sides of changes."""
    p = report["payload"]
    paths = {row["path"]: row for row in p["path_observations"]}
    result = {}
    for event in p["change_events"]:
        path = event["path"]
        gate.require(path in paths, "history event path unavailable")
        for side in ("before_entry", "after_entry"):
            entry = event[side]
            if entry is None:
                continue
            key = (path, entry["mode"], entry["type"], entry["oid"])
            record = result.setdefault(key, {
                "path": path, "entry": entry, "category": event["category"],
                "classifications": set(), "references": [],
                "final_entry_context": entry == paths[path]["final_entry"],
                "original_entry_context": entry == paths[path]["original_entry"],
            })
            record["classifications"].add(event["classification"])
            record["references"].append({
                "pr_number": event["pr_number"], "commit_sha": event["commit_sha"], "side": side,
            })
            gate.require(len(result) <= MAX_ROWS, "historical source context budget exceeded")
    return [dict(result[key], classifications=sorted(result[key]["classifications"]))
            for key in sorted(result)]


def capture(baseline_repository, supplement_repository, plan, plan_pin,
            historical_report, historical_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private supplemental inventory required")
    checked = history.verify(historical_report, historical_pin,
                             baseline_repository, supplement_repository, plan, plan_pin,
                             authorized=True)
    p = checked["payload"]
    reader = preview.BlobReader(gate.Git(supplement_repository))
    rows = []
    for context in _contexts(checked):
        # The canonical preview reader bounds unique blob bytes, checks
        # exact object identity and does not traverse symlinks or gitlinks.
        meta, lines = reader.side(context["entry"])
        features = observe(context["category"], lines)
        reasons = set()
        for state in context["classifications"]:
            reasons.update(_review_reasons(context["path"], state, context["category"],
                                           meta, features, context["final_entry_context"]))
        subject = {"history_sha256": historical_pin,
                   "path": context["path"], "entry": context["entry"]}
        rows.append({
            **context,
            "review_context_id": gate.digest(subject),
            "exact_blob_observation": meta,
            "static_features": features,
            "review_reasons": sorted(reasons),
            "independent_review_required": True,
            "review_completed": False,
        })
    payload = {
        "plan_sha256": plan_pin,
        "historical_report_sha256": historical_pin,
        "final_head_sha": p["final_head_sha"],
        "historical_commit_count": p["commit_count"],
        "historical_event_count": p["change_event_count"],
        "historical_changed_path_count": p["changed_path_count"],
        "source_context_count": len(rows),
        "distinct_blob_count": len({row["entry"]["oid"] for row in rows}),
        "unique_blob_bytes_read": reader.read_bytes,
        "final_entry_context_count": sum(row["final_entry_context"] for row in rows),
        "original_entry_context_count": sum(row["original_entry_context"] for row in rows),
        "nonfinal_entry_context_count": sum(not row["final_entry_context"] for row in rows),
        "preview_state_counts": _counter(row["exact_blob_observation"]["preview_state"] for row in rows),
        "static_state_counts": _counter(row["static_features"]["state"] for row in rows),
        "review_reason_counts": _counter((reason for row in rows for reason in row["review_reasons"]),
                                         REVIEW_REASONS),
        "review_context_roster_sha256": gate.digest(rows),
        "review_contexts": rows,
        "source_scope_blockers": p["baseline_preservation_blockers"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    }
    value = gate.seal(REPORT, payload)
    gate.require(len(gate.canonical(value)) <= history.MAX_REPORT_BYTES,
                 "supplement review inventory exceeds budget")
    return value


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(result, report, "native supplemental inventory does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for option in ("baseline-repository", "supplement-repository", "plan", "plan-sha256",
                   "history", "history-sha256", "output"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private inventory required")
        out = private._target(args.output, *[x for x in (
            args.baseline_repository, args.supplement_repository, args.plan,
            args.history, args.report) if x is not None])
        inputs = (args.baseline_repository, args.supplement_repository,
                  gate.read_json(args.plan), args.plan_sha256,
                  gate.read_json(args.history), args.history_sha256)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None,
                         "capture does not accept a report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "retained report and pin required")
            value = verify(gate.read_json(args.report), args.report_sha256,
                           *inputs, authorized=True)
        gate.write_json(out, value)
        print(value["sha256"])
    except (ValueError, OSError) as exc:
        print("supplement inventory refused: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
