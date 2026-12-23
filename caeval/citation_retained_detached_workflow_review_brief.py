"""Human-readable companion to the complete restricted review projection.

The renderer only formats a freshly independently replayed dossier.
It neither evaluates a clinical model nor makes a new statistical
calculation. Every displayed interval or count originates in the
canonical review projection. A compact view omits explicitly counted
stratum detail; the complete machine-readable review remains available.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_detached_workflow_review as review

SCHEMA = "citation-retained-detached-workflow-review-brief/1"
MAX_TEXT_BYTES = 8 * 1024 * 1024
EVENT_NAMES = {
    "any_label_changed": "Any label changed",
    "determinate_label_reversed": "Determinate label reversed",
    "unknown_to_determinate": "Unknown to determinate",
    "determinate_to_unknown": "Determinate to unknown",
    "new_adverse_label": "New adverse label",
    "lost_adverse_label": "Lost adverse label",
    "unchanged_adverse": "Unchanged adverse label",
    "unchanged_unknown": "Unchanged unknown label",
    "unchanged_nonadverse": "Unchanged nonadverse label",
}
MODES = ("overview", "complete")
LIMITATIONS = (
    "This is restricted research metadata, not an anonymized report.",
    "All counts refer to declared response cells, semantic tasks, or aggregate tables, not independent patients.",
    "Integer intervals are necessary count ranges, not risk estimates or confidence intervals.",
    "Protected partitions and overlapping arm/evaluator/policy views must not be pooled.",
    "An exact native matrix is disclosed aggregate arithmetic, not clinical truth or original scientific replay.",
    "No clinical priority, decision-grade claim or deployment authorization is established.",
)


class _Text:
    """Bound the UTF-8 output before joining; never truncate a view."""
    def __init__(self):
        self.lines = []
        self.bytes = 0

    def add(self, line=""):
        qual.require(isinstance(line, str), "review brief line must be text")
        amount = len(line.encode("utf-8")) + 1
        qual.require(self.bytes + amount <= MAX_TEXT_BYTES, "review brief text budget exceeded")
        self.bytes += amount
        self.lines.append(line)

    def finish(self):
        return "\n".join(self.lines) + "\n"


def _mode(mode):
    qual.require(isinstance(mode, str) and mode in MODES, "invalid review brief mode")
    return mode


def _count(value):
    # Counts in the review have already been validated by native replay;
    # reject unexpected types rather than silently format them as integers.
    qual.require(type(value) is int and value >= 0, "invalid review brief count")
    return str(value)


def _range(value):
    if value is None:
        return "not available"
    qual.fields(value, ("lower", "upper"))
    lo, hi = value["lower"], value["upper"]
    qual.require(type(lo) is int and type(hi) is int and 0 <= lo <= hi,
                 "invalid review brief interval")
    return "{}..{}".format(lo, hi)


def _pin(value):
    return "not supplied" if value is None else qual.digest(value)


def _partition(value):
    if value is None:
        return "matched"
    qual.require(value in ("qualification", "external"), "invalid review brief partition")
    return value


def _arm(value):
    return "overall (includes all listed arms)" if value is None else qual.token(value)


def _labels(value):
    qual.fields(value, bounds.LABELS)
    return ", ".join("{}={}".format(label, _count(value[label])) for label in bounds.LABELS)


def _statuses(value):
    return ", ".join("{}={}".format(qual.token(k), _count(v)) for k, v in sorted(value.items())) or "none"


def _counts(text, meta):
    text.add("  Planned response cells: " + _count(meta["planned_response_count"]))
    text.add("  Known task rosters: " + _count(meta["known_task_roster_response_count"]))
    text.add("  Unknown task rosters: " + _count(meta["unknown_task_roster_response_count"]))
    if "same_reference_commitment_response_count" in meta:
        text.add("  Same reference commitment response cells: " +
                 _count(meta["same_reference_commitment_response_count"]))
        text.add("  Different reference commitment response cells: " +
                 _count(meta["different_reference_commitment_response_count"]))
        text.add("  Previous reference status: " + _statuses(meta["previous_reference_status_counts"]))
        text.add("  Current reference status: " + _statuses(meta["current_reference_status_counts"]))


def _event_table(text, primary, exact=None, *, joint=None, prefix="    "):
    """Fixed column order, no derived probabilities or ranking."""
    if joint is None:
        text.add(prefix + "Transition event | necessary count range | disclosed exact count")
    else:
        text.add(prefix + "Transition event | necessary range | flow range | exact search range | reconciled range | disclosed exact count")
    for event, label in EVENT_NAMES.items():
        native = "not supplied" if exact is None else _count(exact[event])
        values = [label, _range(primary[event])]
        if joint is not None:
            for field in ("flow_necessary_event_count_ranges",
                          "exact_scalar_event_count_ranges",
                          "reconciled_necessary_event_count_ranges"):
                ranges = joint[field]
                values.append(_range(None if ranges is None else ranges[event]))
        values.append(native)
        text.add(prefix + " | ".join(values))


def _matrix(text, value, prefix="    "):
    if value is None:
        return
    text.add(prefix + "Disclosed exact matrix (previous label -> current label):")
    text.add(prefix + "previous | " + " | ".join(bounds.LABELS))
    counts = {(r["previous"], r["current"]): r["count"] for r in value["exact_transition_counts"]}
    qual.require(set(counts) == set(bounds.PAIRS), "review brief matrix coordinate roster differs")
    for left in bounds.LABELS:
        text.add(prefix + left + " | " + " | ".join(_count(counts[left, right]) for right in bounds.LABELS))


def _conditioned(text, value, ident_key, prefix):
    text.add(prefix + ("Evaluator: " if ident_key == "evaluator_id" else "Policy: ") + qual.token(value[ident_key]))
    if ident_key == "evaluator_id":
        text.add(prefix + "Identity commitment: " + _pin(value["identity_sha256"]))
    else:
        text.add(prefix + "Frozen route rule: " + qual.token(value["rule"]))
    for row in value["strata"]:
        text.add(prefix + "Fixed outcome: " + qual.token(row["fixed_outcome"]) +
                 "; semantic tasks: " + _count(row["planned_semantic_task_count"]))
        text.add(prefix + "Previous labels: " + _labels(row["previous_reference_counts"]))
        text.add(prefix + "Current labels: " + _labels(row["current_reference_counts"]))
        exact = row["disclosed_exact_native_matrix"]
        _event_table(text, row["necessary_event_count_ranges"],
                     None if exact is None else exact["exact_event_counts"], prefix=prefix + "  ")
        _matrix(text, exact, prefix=prefix + "  ")


def _domain(text, domain, mode):
    text.add("  Semantic domain: " + qual.token(domain["domain"]))
    text.add("    Planned semantic tasks: " + _count(domain["planned_semantic_task_count"]))
    text.add("    Same reference commitment tasks: " + _count(domain["same_reference_commitment_task_count"]))
    text.add("    Different reference commitment tasks: " + _count(domain["different_reference_commitment_task_count"]))
    text.add("    Previous labels: " + _labels(domain["previous_reference_counts"]))
    text.add("    Current labels: " + _labels(domain["current_reference_counts"]))
    text.add("    Response-level reference margins: " +
             ("supplied, not independently recomputed" if domain["response_reference_margins_supplied"] else "not supplied"))
    joint = domain["joint_diagnostic"]
    text.add("    Joint aggregate search: " + qual.token(joint["status"]))
    if joint["node_budget"] is not None:
        text.add("    Search nodes used / allocated: " + _count(joint["nodes_visited"]) + " / " + _count(joint["node_budget"]))
    text.add("    Feasible aggregate tables: " +
             ("not established" if joint["feasible_aggregate_table_count"] is None
              else _count(joint["feasible_aggregate_table_count"])))
    exact = domain["disclosed_exact_native_matrix"]
    _event_table(text, domain["necessary_outer_event_count_ranges"],
                 None if exact is None else exact["exact_event_counts"], joint=joint)
    _matrix(text, exact)
    count = sum(len(r["strata"]) for r in domain["by_fixed_evaluator_prediction"] + domain["by_fixed_policy_route"])
    text.add("    Fixed evaluator views: " + _count(domain["fixed_evaluator_stratification_count"]))
    text.add("    Fixed policy views: " + _count(domain["fixed_policy_stratification_count"]))
    if mode == "complete":
        text.add("    Overlapping strata below; never sum across evaluator/policy views.")
        for row in domain["by_fixed_evaluator_prediction"]:
            _conditioned(text, row, "evaluator_id", "      ")
        for row in domain["by_fixed_policy_route"]:
            _conditioned(text, row, "policy_id", "      ")
        return count, 0
    text.add("    Conditioned strata not displayed in overview: " + _count(count))
    return 0, count


def _history(text, p):
    text.add()
    text.add("DECLARED HISTORY: endpoint and repeated changes")
    for row in p["historical_views"]:
        text.add()
        text.add("Partition: " + _partition(row["partition"]) + "; target arm: " + _arm(row["arm_id"]))
        _counts(text, row)
        for domain in row["domains"]:
            text.add("  Semantic domain: " + qual.token(domain["domain"]))
            text.add("    Fixed semantic tasks: " + _count(domain["planned_semantic_task_count"]))
            text.add("    Adjacent comparisons: " + _count(domain["adjacent_comparison_count"]))
            text.add("    Task-transition instances (not unique tasks): " + _count(domain["task_transition_instance_count"]))
            text.add("    Endpoint attachment identical: " +
                     ("yes" if domain["endpoint_reference_attachment_identical"] else "no"))
            text.add("    Tasks ever changing label, necessary count range: " +
                     _range(domain["tasks_ever_changing_label_necessary_outer_range"]))
            text.add("    Transition event | endpoint marginal range | repeated instance range")
            for name, label in EVENT_NAMES.items():
                text.add("    " + " | ".join((label,
                    _range(domain["endpoint_marginal_only_event_count_ranges"][name]),
                    _range(domain["repeated_transition_event_count_ranges"][name]))))


def _render(p, mode):
    text = _Text()
    text.add("RESTRICTED RESEARCH METADATA — NOT A CLINICAL DECISION")
    text.add("Detached clinical-reference dossier review")
    text.add("View mode: " + mode)
    text.add("Study scope: " + qual.token(p["scope"]))
    text.add("Dossier index commitment: " + _pin(p["workflow_index_sha256"]))
    text.add("Dossier plan commitment: " + _pin(p["workflow_plan_sha256"]))
    text.add("Declared snapshots: " + _count(p["declared_snapshot_count"]))
    text.add("Adjacent pair occurrences: " + _count(p["adjacent_pair_count"]))
    text.add("Distinct ordered pairs: " + _count(p["distinct_ordered_pair_count"]))
    text.add("Latest checkpoint: " + _pin(p["latest_checkpoint_sha256"]))
    anchor = p["independent_checkpoint_anchor"]
    text.add("Independently retained checkpoint: " + ("not supplied" if anchor is None else
             "position {} / {}".format(_count(anchor["position"]), _pin(anchor["checkpoint_sha256"]))))
    text.add()
    text.add("BOUNDARIES")
    for limitation in LIMITATIONS:
        text.add("- " + limitation)
    text.add()
    text.add("COVERAGE (distinct ordered-pair views only, not patients)")
    c = p["coverage"]
    text.add("Response views: " + _count(c["distinct_ordered_pair_view_count"]))
    text.add("Domain views: " + _count(c["distinct_ordered_pair_domain_view_count"]))
    for status in review.JOINT_STATES:
        text.add("  " + status + ": " + _count(c["joint_diagnostic_domain_view_status_counts"][status]))
    text.add("Evidence gap counts (overlapping view counts):")
    for gap, count in sorted(c["evidence_gap_view_counts"].items()):
        # Gap names are generated from fixed code prefixes and native
        # semantic domain tokens; they never contain user prose.
        text.add("  " + qual.token(gap) + ": " + _count(count))
    shown = omitted = 0
    for pair in p["by_adjacent_pair"]:
        text.add()
        text.add("ADJACENT PAIR " + _count(pair["position"]))
        text.add("First occurrence of this ordered pair: " + _count(pair["first_ordered_pair_position"]))
        text.add("Repeated ordered pair: " + ("yes" if pair["repeated_ordered_pair"] else "no"))
        text.add("Previous index: " + _pin(pair["previous_index_sha256"]))
        text.add("Current index: " + _pin(pair["current_index_sha256"]))
        text.add("Sensitivity receipt: " + _pin(pair["sensitivity_sha256"]))
        text.add("Joint diagnostic: " + qual.token(pair["joint_diagnostic_status"]))
        text.add("Native exact matrix comparison: " + qual.token(pair["native_exact_comparison_status"]))
        for row in pair["views"]:
            text.add()
            text.add("Partition: " + _partition(row["partition"]) + "; target arm: " + _arm(row["arm_id"]))
            _counts(text, row["response_denominators"])
            text.add("  Declared evidence gaps:")
            for gap in row["declared_evidence_gaps"]:
                text.add("    - " + qual.token(gap))
            for domain in row["domains"]:
                s, o = _domain(text, domain, mode)
                shown += s
                omitted += o
    _history(text, p)
    text.add()
    text.add("Conditioned strata displayed: " + _count(shown))
    text.add("Conditioned strata omitted from this text: " + _count(omitted))
    text.add("The complete restricted review receipt remains the authoritative structured projection.")
    return text.finish(), shown, omitted


def brief(index, pin, plan_receipt, plan_pin, files, *, mode="overview"):
    mode = _mode(mode)
    value = review.review(index, pin, plan_receipt, plan_pin, files)
    text, shown, omitted = _render(value["payload"], mode)
    return qual.seal(SCHEMA, {
        "workflow_index_sha256": pin,
        "workflow_plan_sha256": plan_pin,
        "review_sha256": value["sha256"],
        "view_mode": mode,
        "conditioned_strata_displayed": shown,
        "conditioned_strata_omitted_from_text": omitted,
        "all_declared_pair_and_historical_aggregate_views_displayed": True,
        "text": text,
        **{flag: False for flag in review.FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def verify(index, pin, plan_receipt, plan_pin, files, receipt, receipt_pin, *, mode="overview"):
    mode = _mode(mode)
    p = qual.open_envelope(receipt, SCHEMA, receipt_pin)
    qual.require(p["workflow_index_sha256"] == qual.digest(pin) and
                 p["workflow_plan_sha256"] == qual.digest(plan_pin) and p["view_mode"] == mode,
                 "review brief belongs to different dossier or presentation mode")
    for flag in review.FLAGS:
        qual.require(p[flag] is False, "review brief claims unestablished authority")
    rebuilt = brief(index, pin, plan_receipt, plan_pin, files, mode=mode)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "review brief does not reproduce")
    return rebuilt
