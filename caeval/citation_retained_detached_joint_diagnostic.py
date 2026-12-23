"""Bounded aggregate consistency diagnostics over a retained sensitivity receipt.

Only the independently pinned metadata receipt is needed. The structure
checker independently recomputes disclosed marginal and stratum arithmetic.
The transportation solver then checks the common aggregate transition-table
constraints for each disjoint target arm and the overall domain.

This does not reconstruct the overlapping evaluator/policy assignments,
which would require the original task-level inputs. A small feasible
aggregate table is only a mathematical witness of necessary consistency.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_transport_constraints as transport

SCHEMA = "citation-retained-detached-joint-diagnostic/1"
SPEC = "citation-retained-detached-joint-diagnostic-spec/1"
MAX_TOTAL_ENUMERATION_NODES = 200_000
DEFAULT_TOTAL_ENUMERATION_NODES = 40_000
LIMITATIONS = (
    "The retained sensitivity receipt was structurally inspected; neither original transport was independently replayed.",
    "Integer flow bounds enforce row and column margins and disclosed cell bounds.",
    "Completed bounded enumeration checks all disclosed aggregate event and cell constraints in the selected view.",
    "Exhaustion returns only necessary outer bounds and no partial exact results.",
    "Disjoint arm ranges are summed; overlapping outcome strata are not reconstructed jointly.",
    "Feasible aggregate matrices are not observed physician-label assignments or patient outcomes.",
    "No later reference is selected, no statistical confidence interval is computed, and no clinical authority is established.",
)


def freeze_spec(enumeration_nodes_per_view=transport.DEFAULT_ENUMERATION_NODES,
                total_enumeration_nodes=DEFAULT_TOTAL_ENUMERATION_NODES):
    """Freeze deterministic computational limits independently of results."""
    per = qual.integer(enumeration_nodes_per_view, 0, transport.MAX_ENUMERATION_NODES)
    total = qual.integer(total_enumeration_nodes, 0, MAX_TOTAL_ENUMERATION_NODES)
    return qual.seal(SPEC, {
        "enumeration_nodes_per_view": per,
        "total_enumeration_nodes": total,
        "bounds_only_when_budget_exhausted": True,
        "research_only": True,
    })


def _spec(spec, pin):
    p = qual.open_envelope(spec, SPEC, pin)
    qual.fields(p, ("enumeration_nodes_per_view", "total_enumeration_nodes",
                    "bounds_only_when_budget_exhausted", "research_only"),
                "detached joint diagnostic specification fields differ")
    want = freeze_spec(p["enumeration_nodes_per_view"], p["total_enumeration_nodes"])
    structure._same(spec, want, "detached joint diagnostic specification differs")
    return p


class _Budget:
    def __init__(self, spec):
        self.per_view = spec["enumeration_nodes_per_view"]
        self.initial = self.remaining = spec["total_enumeration_nodes"]
        self.requested = self.per_view > 0 and self.initial > 0

    def analyze(self, domain, projection):
        allocated = min(self.per_view, self.remaining)
        result = transport.analyze(
            domain["marginal"]["previous_reference_counts"],
            domain["marginal"]["current_reference_counts"],
            bounds.projection(projection), enumeration_nodes=allocated)
        enumeration = result["enumeration"]
        spent = enumeration["nodes_visited"]
        qual.integer(spent, 0, allocated)
        self.remaining -= spent
        if not allocated and self.requested:
            # Distinguish a global resource cap from an operator-requested
            # bounds-only run. No partial exact ranges are kept.
            qual.require(enumeration["status"] == "not_requested",
                         "unexpected enumeration under exhausted global budget")
            enumeration["status"] = "global_budget_exhausted"
        return result


def _best(result):
    enumeration = result["enumeration"]
    exact = enumeration["exact_scalar_count_ranges"]
    source = exact if exact is not None else result["flow_necessary_outer_count_ranges"]
    return bounds.intervals(source)


def _all_exact(results):
    return all(r["all_disclosed_aggregate_constraints_jointly_feasible"] is True for r in results)


def _sum_disjoint(results):
    records = [bounds.projection(_best(result)) for result in results]
    return bounds.summed(records)


def _domain(overall, arms, domain, budget):
    # Apply the arm-specific constraints first. Stronger arm constraints
    # then limit the overall domain by a disjoint sum, never by assuming
    # independence between arms or statistical validity.
    arm_results = []
    for ident, summary in arms.items():
        row = summary[1][domain]
        result = budget.analyze(row, row["outer"])
        arm_results.append({"arm_id": ident, "diagnostic": result})
    results = [r["diagnostic"] for r in arm_results]
    summed = _sum_disjoint(results)
    prior = overall["outer"]
    n = overall["n"]
    constrained = bounds.intersect([prior, summed], n)
    result = budget.analyze(overall, constrained)
    best = _best(result)
    final = bounds.intersect([best, summed], n)
    # Even completed overall/arm searches may not admit a common choice
    # of arm tables whose sum satisfies every overall event constraint.
    # No stronger joint claim is made here.
    return {
        "domain": domain,
        "planned_task_count": n,
        "overall_diagnostic": result,
        "by_arm": arm_results,
        "disjoint_arm_necessary_count_ranges": bounds.projection(summed),
        "reconciled_necessary_outer_count_ranges": bounds.projection(final),
        "all_arm_aggregate_searches_completed": _all_exact(results),
        "overall_aggregate_search_completed": result["all_disclosed_aggregate_constraints_jointly_feasible"] is True,
        "joint_arm_and_overall_table_assignment_established": False,
    }


def _assemble(receipt, pin, spec, spec_pin, expected_indexes):
    p = structure._header(receipt, pin, expected_indexes)
    views = structure._views(p)
    limits = _spec(spec, spec_pin)
    budget = _Budget(limits)
    result = []
    counts = {"completed": 0, "node_budget_exhausted": 0,
              "global_budget_exhausted": 0, "not_requested": 0}
    for partition, overall, arms in views:
        domains = []
        for domain, row in overall[1].items():
            value = _domain(row, arms, domain, budget)
            domains.append(value)
            for diagnostic in [value["overall_diagnostic"]] + [a["diagnostic"] for a in value["by_arm"]]:
                status = diagnostic["enumeration"]["status"]
                counts[status] += 1
        result.append({"partition": partition, "domains": domains})
    total = sum(counts.values())
    qual.require(total == sum(len(v["domains"]) + sum(len(d["by_arm"]) for d in v["domains"])
                              for v in result), "detached joint diagnostic view denominator differs")
    return qual.seal(SCHEMA, {
        "sensitivity_sha256": pin,
        "spec_sha256": spec_pin,
        "scope": p["scope"],
        **{field: p[field] for field in structure.PINS},
        "independently_supplied_index_commitments_matched": expected_indexes is not None,
        "response_reference_projection_supplied": p["response_reference_margins_supplied"],
        "views": result,
        "aggregate_views_checked": total,
        "enumeration_status_counts": counts,
        "total_enumeration_node_budget": budget.initial,
        "enumeration_nodes_consumed": budget.initial - budget.remaining,
        "enumeration_nodes_remaining": budget.remaining,
        "all_aggregate_cell_boxes_feasible": True,
        "all_aggregate_searches_completed": counts["completed"] == total,
        "joint_arm_and_overall_table_assignment_established": False,
        "overlapping_evaluator_and_policy_strata_jointly_reconstructed": False,
        "native_transports_independently_inspected": False,
        "response_reference_projection_independently_recomputed": False,
        **{flag: False for flag in structure.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def report(receipt, pin, spec, spec_pin, *, expected_indexes=None):
    """Recompute disclosed structural and aggregate consistency diagnostics."""
    return _assemble(receipt, pin, spec, spec_pin, expected_indexes)


def verify(receipt, pin, spec, spec_pin, diagnostic, diagnostic_pin, *, expected_indexes=None):
    """Match a retained diagnostic to the exact original input and budget."""
    p = qual.open_envelope(diagnostic, SCHEMA, diagnostic_pin)
    qual.require(p["sensitivity_sha256"] == qual.digest(pin) and
                 p["spec_sha256"] == qual.digest(spec_pin),
                 "detached joint diagnostic belongs to different inputs")
    for flag in structure.FALSE_FLAGS + (
        "joint_arm_and_overall_table_assignment_established",
        "overlapping_evaluator_and_policy_strata_jointly_reconstructed",
        "native_transports_independently_inspected",
        "response_reference_projection_independently_recomputed",
    ):
        qual.require(p[flag] is False, "detached joint diagnostic claims unestablished authority")
    rebuilt = report(receipt, pin, spec, spec_pin, expected_indexes=expected_indexes)
    structure._same(rebuilt, diagnostic, "detached joint diagnostic does not replay")
    return rebuilt
