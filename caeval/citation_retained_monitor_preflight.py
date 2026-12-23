"""Early native monitor and history consistency checks.

The original study is not replayed here. The declared monitor baseline
and its retained roster are checked against already pinned handoff and
report metadata. Reuse the native monitoring/history calculations to
refuse inconsistent observation or checkpoint commitments before raw
study input access. Full bundle replay still establishes the original
scope, cohort, policy dependencies, and cutoff. This is not a new
monitoring engine, live provider observation, or a clinical decision.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_cohort_monitor as impact
from . import citation_retained_monitor_history as history
from . import citation_retained_bundle_lifecycle as lifecycle
from . import citation_retained_study_export as export
from . import citation_retained_study_bundle as bundle

ENTRY_FIELDS = ("entry_id", "arm_id", "evaluator_id", "bound_commitments",
                "configuration_basis_sha256", "presentation_sha256", "dependent_policy_ids")
DESIGN_FIELDS = ("scope", "partition", "handoff_sha256", "spec", "original_monitor_baseline",
                 "entry_roster", "bound_fields", "operator_declared_fields", "research_only")


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _view(scope, partition, report, handoff):
    qual.require((scope == "protected" and partition in ("qualification", "external")) or
                 (scope == "matched" and partition is None), "monitor partition differs from pinned study scope")
    parts = {None: report} if scope == "matched" else bundle.handoff._partitions(report)
    views = [row for row in handoff["payload"]["views"] if row["partition"] == partition]
    qual.require(partition in parts and len(views) == 1, "monitor study view missing")
    view = views[0]
    qual.require(view["planned_response_count"] > 0, "cannot monitor an empty research partition")
    return parts[partition], view


def _roster(p, base, view):
    """Validate identities exposed by the original native report.

    Target, source, configuration and presentation commitments that
    require original designs are not authenticated by this check.
    Their exact declared values are retained in the baseline; the full
    native monitor must still replay them from the original study.
    """
    models = {row["evaluator_id"]: row["identity_sha256"]
              for row in base["overall"]["evaluator_results_on_known_task_rosters"]}
    rules = {row["policy_id"]: row["rule"]
             for row in base["overall"]["policy_results_on_known_task_rosters"]}
    arms = {row["arm_id"] for row in view["by_arm"]}
    expected = {(arm, ident) for arm in arms for ident in models}
    qual.require(len(expected) <= impact.monitor.MAX_ENTRIES and bool(expected),
                 "monitor disclosed entry roster exceeds limit")
    entries = {}
    seen = set()
    policy_dependencies = {arm: {ident: set() for ident in rules} for arm in arms}
    by_evaluator = {}
    by_target = {}
    common = {}
    for row in qual.array(p["entry_roster"], impact.monitor.MAX_ENTRIES, len(expected)):
        qual.fields(row, ENTRY_FIELDS)
        arm, ident = qual.token(row["arm_id"]), qual.token(row["evaluator_id"])
        key = arm, ident
        qual.require(key in expected and key not in seen, "monitor disclosed arm/evaluator roster differs")
        seen.add(key)
        entry = impact._entry_id(arm, ident)
        qual.require(row["entry_id"] == entry and entry not in entries, "monitor disclosed entry identity differs")
        bound = row["bound_commitments"]
        qual.fields(bound, impact.BOUND_FIELDS)
        for digest in bound.values():
            qual.digest(digest)
        qual.require(bound["evaluator_identity_sha256"] == models[ident],
                     "monitor evaluator identity differs from retained report")
        # These fields originate from one frozen evaluator/design/scope,
        # and therefore must remain consistent across the disclosed grid.
        model_values = (bound["evaluator_identity_sha256"], bound["policy_sha256"],
                        qual.digest(row["configuration_basis_sha256"]), qual.digest(row["presentation_sha256"]))
        qual.require(ident not in by_evaluator or by_evaluator[ident] == model_values,
                     "monitor evaluator commitments differ across arms")
        by_evaluator[ident] = model_values
        target = bound["target_identity_sha256"]
        qual.require(arm not in by_target or by_target[arm] == target,
                     "monitor target commitment differs within arm")
        by_target[arm] = target
        for field in ("source_policy_sha256", "scope_sha256", "reference_protocol_sha256"):
            qual.require(field not in common or common[field] == bound[field],
                         "monitor common study commitment differs across entries")
            common[field] = bound[field]
        deps = qual.array(row["dependent_policy_ids"], impact.routing.MAX_POLICIES)
        qual.require(all(isinstance(value, str) and value in rules for value in deps)
                     and deps == sorted(set(deps)), "monitor disclosed dependent policy roster differs")
        for policy in deps:
            policy_dependencies[arm][policy].add(ident)
        entries[entry] = row
    qual.require(seen == expected and list(entries) == sorted(entries), "monitor disclosed entry roster is incomplete or unordered")
    qual.require(len(set(by_target.values())) == len(arms), "monitor target commitments reused across arms")
    # The policy evaluator roster is shared across target arms in the
    # original study. Only its disclosed membership and rule cardinality
    # are available here, not quorum or missing-output configuration.
    first = policy_dependencies[sorted(arms)[0]]
    for dependencies in policy_dependencies.values():
        qual.require(dependencies == first, "monitor policy dependencies differ across arms")
    policies = {}
    for ident, deps in first.items():
        rule = rules[ident]
        if rule == "review_all":
            qual.require(not deps, "monitor review-all policy claims evaluator dependency")
        elif rule == "single_evaluator":
            qual.require(len(deps) == 1, "monitor single-evaluator policy dependency differs")
        else:
            qual.require(len(deps) >= 2, "monitor panel policy dependency differs")
        policies[ident] = {"evaluators": sorted(deps)}
    return entries, policies


def context(snapshot, design, design_pin):
    """Construct only the disclosed native calculation context.

    The caller must already have checked the independently pinned full
    study wrappers. This helper never verifies the original cohort,
    cutoff or the omitted policy definitions. Do not expose its result
    as a qualification or a separately verified clinical report.
    """
    p = qual.open_envelope(design, impact.DESIGN, design_pin)
    qual.fields(p, DESIGN_FIELDS)
    qual.require(p["research_only"] is True, "research-only monitoring required")
    result = snapshot["result"]["payload"]
    handoff = result["handoff"]
    scope = result["scope"]
    qual.require(p["scope"] == scope and p["handoff_sha256"] == handoff["sha256"],
                 "monitor design differs from pinned study handoff")
    _equal(p["bound_fields"], list(impact.BOUND_FIELDS), "monitor bound field roster differs")
    _equal(p["operator_declared_fields"], list(impact.DECLARED_FIELDS), "monitor declared field roster differs")
    base, view = _view(scope, p["partition"], result["original_report"]["payload"], handoff)
    entries, policies = _roster(p, base, view)
    # The true cutoff is not disclosed in the handoff. Check the
    # baseline's own canonical day here, then let full replay enforce
    # the original study cutoff. This is not an inferred date.
    cutoff = p["spec"]["baseline_on"]
    rebuilt = impact._baseline(scope, p["partition"], handoff, entries, p["spec"], cutoff)
    _equal(rebuilt, design, "monitor disclosed baseline does not replay")
    return p, handoff, entries, policies, view


def check_report(ctx, manifest_pin, prepared_pin, snapshot, design_pin, observations, as_of, prior=None):
    """Recompute declared observation impact and optional existing wrapper."""
    handoff_pin = ctx[1]["sha256"]
    native = impact._report_from_context(ctx, handoff_pin, design_pin, observations, as_of)
    if prior is not None:
        expected = lifecycle._wrap_monitor(manifest_pin, prepared_pin, snapshot, design_pin, as_of, native)
        _equal(expected, prior, "monitor disclosed impact does not replay")
    return None


def check_history(ctx, manifest_pin, prepared_pin, snapshot, design_pin, rows, *, expected_prior=None, prior=None):
    """Validate existing checkpoint wrappers and native append-only rules.

    The independently retained expected_prior is checked by the
    original native history assembler. No new history is published
    by this gate; full original-study replay remains mandatory.
    """
    native = []
    for row in qual.array(rows, history.MAX_CHECKPOINTS, 1):
        qual.fields(row, ("observations", "as_of", "receipt", "receipt_sha256"))
        qual.open_envelope(row["receipt"], lifecycle.MONITOR, row["receipt_sha256"])
        export._authority(row["receipt"])
        child = row["receipt"]["payload"]["native_monitor_report"]
        qual.open_envelope(child, impact.REPORT, child["sha256"])
        export._authority(child)
        expected = lifecycle._wrap_monitor(manifest_pin, prepared_pin, snapshot, design_pin, row["as_of"], child)
        _equal(expected, row["receipt"], "monitor disclosed checkpoint wrapper differs")
        native.append({"observations": row["observations"], "as_of": row["as_of"],
                       "receipt": child, "receipt_sha256": child["sha256"]})
    receipt = history._assemble_history(ctx, ctx[1]["sha256"], design_pin, native, expected_prior=expected_prior)
    if prior is not None:
        expected = lifecycle._wrap_history(manifest_pin, prepared_pin, snapshot, design_pin, receipt)
        _equal(expected, prior, "monitor disclosed history does not replay")
    return None
