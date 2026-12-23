"""Local, research-only protected probability audit and discovery workflow.

Every clinical endpoint, population, eligible independent unit, reference
procedure and evidence identity must be defined outside this module by an
approved protocol. No raw cases or patient identifiers are accepted by design.
The module coordinates opaque references and cannot establish independence,
clinical validity, authorization, blinding in the real world, or deployment
readiness. All envelopes are integrity checks, not digital signatures.
"""
import hashlib
import hmac
import json
import re
from collections import Counter, defaultdict
from fractions import Fraction

from . import oversight_finite_population as finite

PLAN_SCHEMA = "protected-physician-audit-plan/1"
DRAW_SCHEMA = "protected-physician-audit-draw/1"
REPORT_SCHEMA = "protected-physician-audit-report/1"
PACKET_SCHEMA = "protected-physician-audit-packet/1"
ALGORITHM = "hmac-sha256-rejection-fisher-yates/1"
MAX_UNITS = finite.MAX_POPULATION
MAX_STRATA = 50
MAX_DURATION_SECONDS = 86_400
LABELS = frozenset(("event", "non_event", "indeterminate"))
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")


class AuditError(ValueError):
    """Invalid, stale or inconsistent audit input, without raw values."""


def _require(condition, message):
    if not condition:
        raise AuditError(message)


def _fields(obj, names, message="unexpected fields"):
    _require(isinstance(obj, dict) and set(obj) == set(names), message)
    return obj


def _token(value):
    _require(isinstance(value, str) and TOKEN.fullmatch(value),
             "invalid opaque identifier")
    return value


def _digest(value):
    _require(isinstance(value, str) and HEX.fullmatch(value),
             "invalid SHA-256 digest")
    return value


def _integer(value, low, high):
    _require(type(value) is int and low <= value <= high,
             "integer outside permitted range")
    return value


def _array(value, maximum, minimum=0):
    _require(isinstance(value, list) and minimum <= len(value) <= maximum,
             "invalid array size")
    return value


def _canonical(value):
    try:
        return json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        raise AuditError("noncanonical JSON input") from None


def _hash(domain, value):
    return hashlib.sha256(domain.encode("ascii") + b"\x00" +
                          _canonical(value)).hexdigest()


def _seal(schema, payload):
    return {"schema": schema, "payload": payload,
            "sha256": _hash(schema, payload)}


def _open(envelope, schema, expected):
    _fields(envelope, ("schema", "payload", "sha256"), "invalid envelope")
    expected = _digest(expected)
    _require(envelope["schema"] == schema, "wrong envelope schema")
    claimed = _digest(envelope["sha256"])
    _require(hmac.compare_digest(claimed, expected),
             "envelope differs from independently pinned digest")
    _require(hmac.compare_digest(_hash(schema, envelope["payload"]), claimed),
             "envelope integrity failure")
    return envelope["payload"]


def _seed(seed_hex):
    _digest(seed_hex)
    return bytes.fromhex(seed_hex)


def seed_commitment(seed_hex):
    """Commit to a separately generated 256-bit seed before opening the draw."""
    return hashlib.sha256(b"protected-audit-seed/1\x00" +
                          _seed(seed_hex)).hexdigest()


def _normalize_unit(row):
    _fields(row, ("unit_id", "source_sha256", "stratum_id", "priority",
                  "estimated_review_seconds"), "invalid frame unit")
    return {
        "unit_id": _token(row["unit_id"]),
        "source_sha256": _digest(row["source_sha256"]),
        "stratum_id": _token(row["stratum_id"]),
        "priority": _integer(row["priority"], 0, 10_000),
        "estimated_review_seconds": _integer(
            row["estimated_review_seconds"], 1, MAX_DURATION_SECONDS),
    }


def _normalize_spec(spec):
    _fields(spec, ("study_id", "scope_sha256", "endpoint_id", "frame",
                   "strata", "discovery_budget", "seed_commitment",
                   "alpha_basis_points", "ceiling_basis_points",
                   "primary_reviewers", "adjudicator"), "invalid audit spec")
    frame = [_normalize_unit(row)
             for row in _array(spec["frame"], MAX_UNITS, 1)]
    frame.sort(key=lambda row: row["unit_id"])
    _require(len({r["unit_id"] for r in frame}) == len(frame),
             "duplicate independent-unit identifier")
    _require(len({r["source_sha256"] for r in frame}) == len(frame),
             "duplicate source digest; aggregate repeated variants upstream")
    counts = Counter(row["stratum_id"] for row in frame)
    strata = []
    seen = set()
    for row in _array(spec["strata"], MAX_STRATA, 1):
        _fields(row, ("stratum_id", "sample_size"), "invalid stratum")
        key = _token(row["stratum_id"])
        _require(key not in seen and key in counts,
                 "duplicate or unknown stratum")
        seen.add(key)
        strata.append({"stratum_id": key,
                       "sample_size": _integer(row["sample_size"], 1,
                                               counts[key])})
    _require(seen == set(counts),
             "all strata require positive probability-audit coverage")
    strata.sort(key=lambda row: row["stratum_id"])
    primary = sorted(_token(v) for v in _array(
        spec["primary_reviewers"], 2, 2))
    adjudicator = _token(spec["adjudicator"])
    _require(len(set(primary + [adjudicator])) == 3,
             "primary reviewers and adjudicator must be distinct")
    sample_size = sum(row["sample_size"] for row in strata)
    return {
        "study_id": _token(spec["study_id"]),
        "scope_sha256": _digest(spec["scope_sha256"]),
        "endpoint_id": _token(spec["endpoint_id"]),
        "frame": frame,
        "strata": strata,
        "discovery_budget": _integer(spec["discovery_budget"], 0,
                                     len(frame) - sample_size),
        "seed_commitment": _digest(spec["seed_commitment"]),
        "alpha_basis_points": _integer(spec["alpha_basis_points"], 1, 2500),
        "ceiling_basis_points": _integer(spec["ceiling_basis_points"], 0,
                                        10_000),
        "primary_reviewers": primary,
        "adjudicator": adjudicator,
    }


def freeze(spec):
    """Normalize and lock the complete eligible frame before seed reveal.

    Each row must represent a single independent patient/encounter/episode
    under the approved study protocol. Duplicate digest rejection is an
    integrity screen, not proof that distinct digests are independent.
    Caller must independently retain the resulting plan digest before draw.
    """
    return _seal(PLAN_SCHEMA, _normalize_spec(spec))


def verify_plan(plan, expected):
    spec = _open(plan, PLAN_SCHEMA, expected)
    _require(_canonical(_normalize_spec(spec)) == _canonical(spec),
             "noncanonical frozen plan")
    return spec


class _RandomStream:
    """Versioned deterministic pseudo-random stream with rejection sampling.

    Under the ideal-PRF assumption, each accepted randbelow result is uniform.
    HMAC is used for portable replay, not as evidence of external entropy or
    of a genuinely independent choice of seed.
    """
    def __init__(self, seed, domain):
        self.seed = seed
        self.domain = _canonical(domain)
        self.counter = 0

    def randbelow(self, upper):
        _integer(upper, 1, MAX_UNITS)
        limit = (1 << 256) - ((1 << 256) % upper)
        while True:
            if self.counter >= (1 << 64):
                raise AuditError("random stream exhausted")
            message = (b"protected-audit-rng/1\x00" + self.domain +
                       b"\x00" + self.counter.to_bytes(8, "big"))
            self.counter += 1
            value = int.from_bytes(hmac.new(
                self.seed, message, hashlib.sha256).digest(), "big")
            if value < limit:
                return value % upper


def _permutation(values, seed, domain):
    result = list(values)
    rng = _RandomStream(seed, domain)
    for i in range(len(result) - 1, 0, -1):
        j = rng.randbelow(i + 1)
        result[i], result[j] = result[j], result[i]
    return result


def _draw_payload(spec, expected_plan, seed_hex):
    seed = _seed(seed_hex)
    _require(hmac.compare_digest(seed_commitment(seed_hex),
                                 spec["seed_commitment"]),
             "seed reveal does not match commitment")
    grouped = defaultdict(list)
    for unit in spec["frame"]:
        grouped[unit["stratum_id"]].append(unit["unit_id"])
    selected = set()
    audit = []
    for stratum in spec["strata"]:
        key = stratum["stratum_id"]
        ids = grouped[key]
        n = stratum["sample_size"]
        ordered = _permutation(ids, seed, ["audit", expected_plan, key])
        chosen = sorted(ordered[:n])
        selected.update(chosen)
        audit.append({
            "stratum_id": key,
            "population": len(ids),
            "sample_size": n,
            "inclusion_probability": {"numerator": n,
                                      "denominator": len(ids)},
            "unit_ids": chosen,
        })
    remaining = [row for row in spec["frame"]
                 if row["unit_id"] not in selected]
    # The protected audit is allocated first, across the entire frame.
    # No risk-priority decision can remove a unit from probability sampling.
    remaining.sort(key=lambda row: (-row["priority"], row["unit_id"]))
    discovery = [row["unit_id"]
                 for row in remaining[:spec["discovery_budget"]]]
    all_selected = sorted(selected | set(discovery))
    frame = {row["unit_id"]: row for row in spec["frame"]}
    return {
        "plan_sha256": expected_plan,
        "seed_reveal": seed_hex,
        "algorithm": ALGORITHM,
        "audit": audit,
        "discovery_unit_ids": discovery,
        "selected_count": len(all_selected),
        "planned_primary_review_seconds": 2 * sum(
            frame[key]["estimated_review_seconds"] for key in all_selected),
        "probability_frame_count": len(frame),
        "discovery_is_representative": False,
        "decision_grade": False,
    }


def draw(plan, expected_plan, seed_hex):
    """Produce disjoint protected and risk-targeted review queues."""
    spec = verify_plan(plan, expected_plan)
    return _seal(DRAW_SCHEMA, _draw_payload(spec, expected_plan, seed_hex))


def verify_draw(plan, expected_plan, receipt, expected_draw):
    spec = verify_plan(plan, expected_plan)
    payload = _open(receipt, DRAW_SCHEMA, expected_draw)
    _require(isinstance(payload, dict) and "seed_reveal" in payload,
             "missing seed reveal")
    rebuilt = _draw_payload(spec, expected_plan, payload["seed_reveal"])
    _require(_canonical(payload) == _canonical(rebuilt), "draw does not replay")
    return spec, payload


def _selection(payload):
    audit = {key for row in payload["audit"] for key in row["unit_ids"]}
    discovery = set(payload["discovery_unit_ids"])
    _require(not audit.intersection(discovery), "queue overlap")
    return audit, discovery


def _index_reviews(spec, payload, expected_draw, rows):
    audit, discovery = _selection(payload)
    selected = audit | discovery
    frame = {row["unit_id"]: row for row in spec["frame"]}
    reviewers = set(spec["primary_reviewers"]) | {spec["adjudicator"]}
    index = {}
    for raw in _array(rows, 3 * len(selected)):
        _fields(raw, ("reviewer_id", "unit_id", "source_sha256",
                      "draw_sha256", "label", "duration_seconds"),
                "invalid review record")
        reviewer = _token(raw["reviewer_id"])
        unit = _token(raw["unit_id"])
        _require(reviewer in reviewers and unit in selected,
                 "review outside assigned roster")
        _require(_digest(raw["source_sha256"]) == frame[unit]["source_sha256"],
                 "review source digest mismatch")
        _require(_digest(raw["draw_sha256"]) == expected_draw,
                 "review draw digest mismatch")
        _require(isinstance(raw["label"], str) and raw["label"] in LABELS,
                 "unsupported review label")
        _integer(raw["duration_seconds"], 1, MAX_DURATION_SECONDS)
        key = (unit, reviewer)
        _require(key not in index, "duplicate reviewer submission")
        index[key] = dict(raw)
    for unit in selected:
        p = [index.get((unit, reviewer))
             for reviewer in spec["primary_reviewers"]]
        third = index.get((unit, spec["adjudicator"]))
        if third is not None:
            _require(_needs_adjudication(p),
                     "adjudicator cannot replace missing or concordant reviews")
    return index


def _needs_adjudication(primary):
    if any(row is None for row in primary):
        return False
    a, b = [row["label"] for row in primary]
    return a != b or a == "indeterminate"


def _resolve(spec, index, unit):
    primary = [index.get((unit, reviewer))
               for reviewer in spec["primary_reviewers"]]
    third = index.get((unit, spec["adjudicator"]))
    if any(row is None for row in primary):
        return "indeterminate", "missing_primary"
    a, b = [row["label"] for row in primary]
    if a == b and a != "indeterminate":
        return a, "concordant_primary"
    if third is None:
        return "indeterminate", "awaiting_adjudication"
    if third["label"] == "indeterminate":
        return "indeterminate", "indeterminate_adjudication"
    return third["label"], "third_review"


def review_packet(plan, expected_plan, receipt, expected_draw, reviewer_id,
                  reviews=None):
    """Export an opaque, route-blinded assignment for one trusted operator.

    Primary packets do not reveal stratum, priority, queue membership, other
    reviewers or prior submissions. The third-review packet is issued only
    for completed disputes; the fact of being referred inherently reveals
    some information. The caller must enforce identity, access and external
    case-data blinding. This function is not an authentication boundary.
    """
    spec, payload = verify_draw(plan, expected_plan, receipt, expected_draw)
    reviewer_id = _token(reviewer_id)
    _require(reviewer_id in set(spec["primary_reviewers"]) |
             {spec["adjudicator"]}, "unknown reviewer")
    index = _index_reviews(spec, payload, expected_draw,
                           [] if reviews is None else reviews)
    audit, discovery = _selection(payload)
    units = sorted(audit | discovery)
    if reviewer_id == spec["adjudicator"]:
        units = [unit for unit in units if _needs_adjudication([
            index.get((unit, reviewer))
            for reviewer in spec["primary_reviewers"]])]
    units = [unit for unit in units if (unit, reviewer_id) not in index]
    units = _permutation(units, _seed(payload["seed_reveal"]),
                         ["packet", expected_draw, reviewer_id])
    frame = {row["unit_id"]: row for row in spec["frame"]}
    return _seal(PACKET_SCHEMA, {
        "draw_sha256": expected_draw,
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "reviewer_id": reviewer_id,
        "assignments": [{"unit_id": unit,
                         "source_sha256": frame[unit]["source_sha256"]}
                        for unit in units],
        "operator_must_enforce_blinding": True,
    })


def _fraction(value):
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if isinstance(value, list):
        return [_fraction(v) for v in value]
    if isinstance(value, dict):
        return {key: _fraction(v) for key, v in value.items()}
    return value


def _summary(spec, index, ids):
    labels = Counter()
    states = Counter()
    durations = 0
    submitted = 0
    for unit in ids:
        label, state = _resolve(spec, index, unit)
        labels[label] += 1
        states[state] += 1
        for reviewer in spec["primary_reviewers"] + [spec["adjudicator"]]:
            row = index.get((unit, reviewer))
            if row is not None:
                durations += row["duration_seconds"]
                submitted += 1
    return {
        "selected": len(ids),
        "events": labels["event"],
        "non_events": labels["non_event"],
        "unknown": labels["indeterminate"],
        "resolution_states": dict(sorted(states.items())),
        "submitted_reviews": submitted,
        "self_reported_review_seconds": durations,
    }


def _analysis_payload(spec, payload, expected_plan, expected_draw, rows):
    index = _index_reviews(spec, payload, expected_draw, rows)
    audit, discovery = _selection(payload)
    strata = []
    for row in payload["audit"]:
        summary = _summary(spec, index, row["unit_ids"])
        strata.append((row["population"], row["sample_size"],
                       summary["events"], summary["unknown"]))
    alpha = Fraction(spec["alpha_basis_points"], 10_000)
    stats = finite.summarize_strata(strata, alpha)
    for result, source in zip(stats["strata"], payload["audit"]):
        result["stratum_id"] = source["stratum_id"]
    ceiling = Fraction(spec["ceiling_basis_points"], 10_000)
    audited = _summary(spec, index, audit)
    discovered = _summary(spec, index, discovery)
    frame_size = len(spec["frame"])
    # The protected audit alone drives inference. Discovery failures are
    # preserved but never appended to the representative denominator.
    # Known discoveries can tighten an unconditional lower bound on the
    # frame event count, but cannot tighten the statistical upper bound.
    known = audited["events"] + discovered["events"]
    logical_upper = frame_size - audited["non_events"] - discovered["non_events"]
    references = [
        {"unit_id": unit, "final_label": _resolve(spec, index, unit)[0],
         "resolution": _resolve(spec, index, unit)[1]}
        for unit in sorted(audit | discovery)
    ]
    ordered_rows = [index[key] for key in sorted(index)]
    logical_lower = Fraction(known, frame_size)
    upper = stats["conservative_upper_rate"]
    if logical_lower > upper:
        comparison = "known_events_conflict_with_statistical_upper_bound"
    elif logical_lower > ceiling:
        comparison = "known_events_above_ceiling"
    elif upper <= ceiling:
        comparison = "upper_bound_at_or_below_ceiling"
    else:
        comparison = "upper_bound_above_ceiling"
    return _fraction({
        "plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "review_records_sha256": _hash("protected-audit-reviews/1",
                                      ordered_rows),
        "study_id": spec["study_id"],
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "audit": audited,
        "discovery": discovered,
        "finite_frame_inference": stats,
        "prespecified_ceiling": ceiling,
        "arithmetic_ceiling_comparison": comparison,
        "known_events_conflict_with_statistical_bound": logical_lower > upper,
        "all_reviewed_units_logical_rate_range": [
            logical_lower, Fraction(logical_upper, frame_size)],
        "reference_resolution": references,
        "workload": {
            "selected_units": len(audit | discovery),
            "planned_primary_review_seconds":
                payload["planned_primary_review_seconds"],
            "primary_reviews_required": 2 * len(audit | discovery),
            "submitted_reviews": len(index),
            "self_reported_review_seconds":
                audited["self_reported_review_seconds"] +
                discovered["self_reported_review_seconds"],
            "unselected_units": frame_size - len(audit | discovery),
            "adjudication_and_overhead_not_prebudgeted": True,
        },
        "assumptions": [
            "eligible finite frame frozen before seed reveal",
            "one independent clinical reference unit per frame row",
            "independently generated seed and ideal-PRF sampling assumption",
            "complete coverage of all prespecified strata",
            "reference labels accurate under approved endpoint",
            "fixed sample size and no data-dependent stopping",
            "Bonferroni simultaneous one-sided bounds",
            "unknown sampled labels treated as events for conservative bound",
            "no inference to future patients, other sites or systems",
        ],
        "discovery_is_representative": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    })


def analyze(plan, expected_plan, receipt, expected_draw, reviews):
    """Return replayable descriptive and finite-frame research evidence.

    Each unit needs two independent primary submissions or remains unknown.
    A third-review decision can resolve a completed disagreement; it never
    fills in an absent primary review. Unknown labels are not dropped.
    The finite-population upper bound is conditional on accurate resolved
    labels and the sampling assumptions; it is not a clinical safety claim.
    """
    spec, payload = verify_draw(plan, expected_plan, receipt, expected_draw)
    return _seal(REPORT_SCHEMA, _analysis_payload(
        spec, payload, expected_plan, expected_draw, reviews))


def verify_report(plan, expected_plan, receipt, expected_draw, reviews,
                  report, expected_report):
    _open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, receipt, expected_draw, reviews)
    _require(_canonical(report) == _canonical(rebuilt), "report does not replay")
    return True


def compare_fixed_budgets(plan, expected_plan, seed_hex, policies):
    """Counterfactual *assignment* comparison, without using observed labels.

    For each prespecified alternative (positive per-stratum sample sizes and
    a separate discovery budget), replay a new plan with the same eligible
    frame, scope, endpoint and seed commitment. Workload estimates are
    planning estimates only. No alternative constitutes an inferential
    result or may be selected after looking at labels under the same plan.
    """
    spec = verify_plan(plan, expected_plan)
    _require(seed_commitment(seed_hex) == spec["seed_commitment"],
             "seed commitment mismatch")
    results = []
    seen = set()
    for policy in _array(policies, 50, 1):
        _fields(policy, ("policy_id", "strata", "discovery_budget"),
                "invalid policy alternative")
        name = _token(policy["policy_id"])
        _require(name not in seen, "duplicate policy identifier")
        seen.add(name)
        alternate = dict(spec)
        alternate["strata"] = policy["strata"]
        alternate["discovery_budget"] = policy["discovery_budget"]
        locked = freeze(alternate)
        p = draw(locked, locked["sha256"], seed_hex)["payload"]
        audit, discovery = _selection(p)
        rows = {r["unit_id"]: r for r in spec["frame"]}
        results.append({
            "policy_id": name,
            "alternate_plan_sha256": locked["sha256"],
            "probability_units": len(audit),
            "discovery_units": len(discovery),
            "total_units": len(audit | discovery),
            "primary_review_seconds": p["planned_primary_review_seconds"],
            "discovery_priority_sum": sum(rows[i]["priority"] for i in discovery),
            "stratum_design": [{k: row[k] for k in (
                "stratum_id", "population", "sample_size",
                "inclusion_probability")} for row in p["audit"]],
        })
    return {"schema": "protected-audit-budget-comparison/1",
            "base_plan_sha256": expected_plan, "alternatives": results,
            "label_free_planning_only": True, "decision_grade": False}
