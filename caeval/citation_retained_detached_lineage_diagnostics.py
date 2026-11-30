"""Validate disclosed source-lineage diagnostic metadata.

The original lineage engine is authoritative. Detached receipts contain
version counts and selected conflict sets, not the underlying occurrence
roster. We check exact identities where disclosed and logical constraints
where information has been omitted. Nothing here determines contamination,
provenance authenticity, clinical validity or actual retrieval behavior.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations

from . import citation_applicability as qual
from . import citation_retained_source_lineage as native
from . import citation_research_separation as separation

SCOPE_FIELDS = ("distinct_response_cell_count", "distinct_declared_group_count",
                "distinct_target_arm_count", "distinct_partition_count")
COUNT_FIELDS = ("catalog_occurrence_count", "cited_catalog_occurrence_count",
                "uncited_catalog_occurrence_count", "citation_pair_count")
STATE_FIELDS = ("catalog_currency_state_counts", "citation_currency_state_counts")
ROSTER_FIELDS = (*COUNT_FIELDS, *SCOPE_FIELDS, *STATE_FIELDS)
VARIANT_FIELDS = ("text_sha256", "provenance_sha256", "validity_sha256", "currency_state")
VARIANT_COUNTS = ("distinct_text_digest_count", "distinct_provenance_digest_count",
                  "distinct_validity_digest_count")
RELATIONS = ("identical_value_sets", "overlapping_unequal_value_sets", "disjoint_value_sets")
OVERLAP_FIELDS = ("first_distinct_key_count", "second_distinct_key_count",
                  "shared_distinct_key_count", "first_only_key_count", "second_only_key_count")
OVERLAP_KEYS = ("source_identity_overlap", "source_version_overlap", "exact_text_digest_overlap")


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _count(value, upper, lower=0):
    return qual.integer(value, lower, upper)


def _index(rows, fields, limit, minimum=0):
    result = {}
    for row in qual.array(rows, limit, minimum):
        qual.require(isinstance(row, dict), "detached lineage diagnostic row must be an object")
        key = tuple(row[name] for name in fields)
        qual.require(all(isinstance(x, str) for x in key), "invalid detached lineage diagnostic key")
        qual.require(key not in result, "duplicate detached lineage diagnostic key")
        result[key] = row
    return result


def _values(values, currency, limit):
    rows = qual.array(values, limit, 1)
    for value in rows:
        if currency:
            qual.require(isinstance(value, str) and value in native.STATES,
                         "invalid detached lineage currency value")
        else:
            qual.digest(value)
    qual.require(rows == sorted(set(rows)), "detached lineage variant values must be unique and sorted")
    return set(rows)


def _version_index(view):
    rows = _index(view["version_summaries"], ("source_version_sha256",), native.MAX_DISTINCT_KEYS)
    result = {qual.digest(key[0]): value for key, value in rows.items()}
    for value in result.values():
        qual.digest(value["source_identity_sha256"])
    return result


def _identities(versions):
    result = defaultdict(list)
    for key, row in versions.items():
        result[row["source_identity_sha256"]].append(key)
    return dict(result)


def _state_counts(value, limit):
    qual.fields(value, native.STATES)
    return {state: _count(value[state], limit) for state in native.STATES}


def _roster(row, upper):
    """Validate a disclosed diagnostic subset against its containing roster."""
    n = _count(row["catalog_occurrence_count"], upper["catalog_occurrence_count"])
    pairs = _count(row["citation_pair_count"], upper["citation_pair_count"])
    cited = _count(row["cited_catalog_occurrence_count"], min(n, upper["cited_catalog_occurrence_count"]))
    uncited = _count(row["uncited_catalog_occurrence_count"], min(n, upper["uncited_catalog_occurrence_count"]))
    qual.require(cited + uncited == n and cited <= pairs and (cited > 0 or pairs == 0),
                 "detached lineage diagnostic occurrence denominator differs")
    for field in SCOPE_FIELDS:
        _count(row[field], min(n, upper[field]))
    for field, denominator in zip(STATE_FIELDS, (n, pairs)):
        counts = _state_counts(row[field], denominator)
        qual.require(sum(counts.values()) == denominator and
                     all(counts[k] <= upper[field][k] for k in native.STATES),
                     "detached lineage diagnostic currency denominator differs")


def _union_roster(row, parts):
    """Additive fields are exact; distinct group/cell counts are bounded."""
    for field in COUNT_FIELDS:
        _equal(row[field], sum(p[field] for p in parts), "detached lineage diagnostic union count differs")
    for field in STATE_FIELDS:
        _equal(row[field], {s: sum(p[field][s] for p in parts) for s in native.STATES},
               "detached lineage diagnostic union currency differs")
    for field in SCOPE_FIELDS:
        qual.require(max(p[field] for p in parts) <= row[field] <= sum(p[field] for p in parts),
                     "detached lineage diagnostic distinct union count differs")


def _variant_size(row, index):
    if index < len(VARIANT_COUNTS):
        return row[VARIANT_COUNTS[index]]
    return sum(row["catalog_currency_state_counts"][state] > 0 for state in native.STATES)


def _issue_details(view, versions, identities):
    """Reconcile the seven existing native issue classes, without new labels."""
    rows = qual.array(view["lineage_issues"], len(native.ISSUES), len(native.ISSUES))
    qual.require([row["issue"] for row in rows] == list(native.ISSUES),
                 "detached lineage issue roster differs")
    upper = view["catalog_and_cited_occurrences"]
    details = []
    for index, row in enumerate(rows):
        qual.fields(row, ("issue", "affected_key_count", "details"))
        values = _index(row["details"], ("key_sha256",), native.MAX_DISTINCT_KEYS)
        qual.require(_count(row["affected_key_count"], native.MAX_DISTINCT_KEYS) == len(values),
                     "detached lineage issue key denominator differs")
        result = {}
        for (key,), entry in values.items():
            qual.digest(key)
            qual.fields(entry, ("key_sha256", "distinct_value_count", "distinct_values", *ROSTER_FIELDS, "issue"))
            qual.require(entry["issue"] == row["issue"], "detached lineage issue detail type differs")
            _roster(entry, upper)
            count = _count(entry["distinct_value_count"], entry["catalog_occurrence_count"], 2)
            vals = _values(entry["distinct_values"], index == 3, entry["catalog_occurrence_count"])
            qual.require(len(vals) == count, "detached lineage issue distinct-value denominator differs")
            result[key] = (entry, vals)
        details.append(result)

    # The per-version cardinalities and currency sets are explicitly
    # disclosed. They determine the first four exact issue key rosters.
    for index in range(4):
        expected = {key for key, row in versions.items() if _variant_size(row, index) > 1}
        qual.require(set(details[index]) == expected, "detached lineage version issue roster differs")
        for key, (entry, vals) in details[index].items():
            version = versions[key]
            qual.require(len(vals) == _variant_size(version, index),
                         "detached lineage version issue cardinality differs")
            _equal({f: entry[f] for f in ROSTER_FIELDS},
                   {f: version[f] for f in ROSTER_FIELDS},
                   "detached lineage version issue roster counts differ")
            if index == 3:
                qual.require(vals == {s for s in native.STATES if version["catalog_currency_state_counts"][s]},
                             "detached lineage version currency conflict differs")

    # Identity-to-version membership is fully disclosed. Its conflict
    # set and additive counts can therefore be verified exactly.
    expected = {key for key, values in identities.items() if len(values) > 1}
    qual.require(set(details[4]) == expected, "detached lineage identity issue roster differs")
    for key, (entry, vals) in details[4].items():
        qual.require(vals == set(identities[key]), "detached lineage identity version membership differs")
        _union_roster(entry, [versions[v] for v in vals])

    # Exact text digest membership is not fully disclosed. A text shared
    # by multiple identities must also be shared by multiple versions.
    # Both disclosed conflicts must describe the same occurrence subset.
    qual.require(set(details[5]) <= set(details[6]),
                 "detached lineage shared text identity conflict lacks version conflict")
    for key, (entry, vals) in details[6].items():
        qual.require(vals <= set(versions), "detached lineage text conflict has unknown version")
        ids = {versions[v]["source_identity_sha256"] for v in vals}
        qual.require((key in details[5]) == (len(ids) > 1),
                     "detached lineage shared text conflict identity roster differs")
        # A text conflict describes only one text, so its counts cannot
        # exceed the union of the contributing versions' occurrences.
        parts = [versions[v] for v in vals]
        for field in COUNT_FIELDS:
            qual.require(entry[field] <= sum(p[field] for p in parts),
                         "detached lineage text conflict occurrence count exceeds version union")
        for field in STATE_FIELDS:
            qual.require(all(entry[field][state] <= sum(p[field][state] for p in parts)
                             for state in native.STATES),
                         "detached lineage text conflict currency exceeds version union")
        if key in details[5]:
            other, other_ids = details[5][key]
            qual.require(other_ids == ids, "detached lineage text conflict version identities differ")
            _equal({f: other[f] for f in ROSTER_FIELDS}, {f: entry[f] for f in ROSTER_FIELDS},
                   "detached lineage shared text conflict counts differ")
        for version in vals:
            # When a version has multiple text variants the issue lists
            # their actual digests, unlike a singleton version summary.
            if version in details[0]:
                qual.require(key in details[0][version][1],
                             "detached lineage text conflict not in disclosed version variants")
    qual.require(len(details[6]) <= view["distinct_exact_source_text_digest_count"],
                 "detached lineage shared text key count exceeds total")
    return details


def _scope_counts(cells, labels, field):
    counts = {label: [0, 0] for label in labels}
    for row in cells:
        if row["catalog_occurrence_count"] is None:
            continue
        label = row[field]
        qual.require(label in counts, "detached lineage cell outside comparison scope")
        counts[label][0] += row["catalog_occurrence_count"]
        counts[label][1] += row["citation_pair_count"] - row["missing_catalog_citation_pair_count"]
    return counts


def _overlap_part(row, a_limit, b_limit, universe):
    qual.fields(row, OVERLAP_FIELDS)
    a = _count(row["first_distinct_key_count"], min(a_limit, universe))
    b = _count(row["second_distinct_key_count"], min(b_limit, universe))
    shared = _count(row["shared_distinct_key_count"], min(a, b))
    _equal(row["first_only_key_count"], a-shared, "detached lineage first-only overlap count differs")
    _equal(row["second_only_key_count"], b-shared, "detached lineage second-only overlap count differs")
    qual.require(a+b-shared <= universe, "detached lineage overlap union exceeds disclosed universe")
    return a, b, shared


def _overlap_value(value, a, b, universe):
    qual.fields(value, ("catalog", "cited_catalog"))
    catalog = _overlap_part(value["catalog"], a[0], b[0], universe)
    cited = _overlap_part(value["cited_catalog"], min(a), min(b), universe)
    qual.require(all(x <= y for x, y in zip(cited, catalog)),
                 "detached lineage cited overlap exceeds catalog overlap")
    return catalog, cited


def _pair_roster(rows, labels):
    expected = list(combinations(sorted(labels), 2))
    records = _index(rows, ("first", "second"), len(expected), len(expected))
    qual.require(list(records) == expected, "detached lineage comparison pair roster differs")
    return records


def _key_sets(versions):
    return {
        "source_identity_overlap": {row["source_identity_sha256"] for row in versions.values()},
        "source_version_overlap": set(versions),
    }


def _cited_key_sets(versions):
    return _key_sets({key: row for key, row in versions.items() if row["citation_pair_count"] > 0})


def _exact_overlap(a, b):
    return len(a), len(b), len(a & b)


def _comparisons(overlap, differences, labels, counts, universe, scoped_versions=None, scoped_details=None):
    records = _pair_roster(overlap, labels)
    conflicts = _pair_roster(differences, labels)
    universes = dict(zip(OVERLAP_KEYS, universe))
    known_counts = {}
    for (a, b), row in records.items():
        qual.fields(row, ("first", "second", *OVERLAP_KEYS, "overlap_establishes_contamination"))
        qual.require(row["overlap_establishes_contamination"] is False,
                     "detached lineage overlap claims contamination")
        projections = {}
        for field in OVERLAP_KEYS:
            catalog, cited = _overlap_value(row[field], counts[a], counts[b], universes[field])
            projections[field] = catalog, cited
            # The same arm or partition has one distinct-key denominator
            # irrespective of which other scope it is compared against.
            for label, pos in ((a, 0), (b, 1)):
                key = label, field
                value = catalog[pos], cited[pos]
                qual.require(key not in known_counts or known_counts[key] == value,
                             "detached lineage scope overlap margins differ across comparisons")
                known_counts[key] = value
            if scoped_versions is not None and field != "exact_text_digest_overlap":
                _equal(catalog, _exact_overlap(_key_sets(scoped_versions[a])[field],
                                               _key_sets(scoped_versions[b])[field]),
                       "detached lineage protected catalog overlap differs from disclosed versions")
                _equal(cited, _exact_overlap(_cited_key_sets(scoped_versions[a])[field],
                                             _cited_key_sets(scoped_versions[b])[field]),
                       "detached lineage protected cited overlap differs from disclosed versions")
        # Every version has one declared identity. Distinct version
        # counts can exceed distinct identity counts, not vice versa.
        for i in range(2):
            qual.require(all(x <= y for x, y in zip(projections["source_identity_overlap"][i][:2],
                                                   projections["source_version_overlap"][i][:2])),
                         "detached lineage identity overlap exceeds version overlap")
        # The shared-identity count is NOT bounded by the shared-version
        # count: scopes may share identities but no versions. The first
        # and second margins alone are subject to the above relation.
        shared = projections["source_version_overlap"][0][2]
        _variant_comparison(conflicts[a,b], shared,
                            scoped_versions[a] if scoped_versions is not None else None,
                            scoped_versions[b] if scoped_versions is not None else None,
                            scoped_details[a] if scoped_details is not None else None,
                            scoped_details[b] if scoped_details is not None else None,
                            counts[a], counts[b])
    return known_counts


def _variant_comparison(row, shared, a_versions, b_versions, a_details, b_details, a_count, b_count):
    qual.fields(row, ("first", "second", "by_version_field",
                      "source_identity_authenticated", "causal_attribution_established"))
    qual.require(row["source_identity_authenticated"] is False and row["causal_attribution_established"] is False,
                 "detached lineage shared version comparison claims authority")
    fields = qual.array(row["by_version_field"], len(VARIANT_FIELDS), len(VARIANT_FIELDS))
    qual.require([f["field"] for f in fields] == list(VARIANT_FIELDS),
                 "detached lineage shared version field roster differs")
    for index, field in enumerate(fields):
        qual.fields(field, ("field", "shared_declared_version_count", "relation_counts", "differing_versions"))
        _equal(field["shared_declared_version_count"], shared, "detached lineage shared version denominator differs")
        rel = field["relation_counts"]
        qual.fields(rel, RELATIONS)
        counts = {key: _count(rel[key], shared) for key in RELATIONS}
        qual.require(sum(counts.values()) == shared, "detached lineage shared version relation denominator differs")
        rows = _index(field["differing_versions"], ("source_version_sha256",), shared)
        seen = Counter()
        for (key,), value in rows.items():
            qual.digest(key)
            qual.fields(value, ("source_version_sha256", "relation", "first_distinct_values",
                                "second_distinct_values", "first_catalog_occurrence_count",
                                "second_catalog_occurrence_count", "first_citation_pair_count",
                                "second_citation_pair_count"))
            n = _count(value["first_catalog_occurrence_count"], a_count[0], 1)
            m = _count(value["second_catalog_occurrence_count"], b_count[0], 1)
            _count(value["first_citation_pair_count"], a_count[1])
            _count(value["second_citation_pair_count"], b_count[1])
            x = _values(value["first_distinct_values"], index == 3, n)
            y = _values(value["second_distinct_values"], index == 3, m)
            qual.require(x != y, "detached lineage differing version has identical value sets")
            relation = "overlapping_unequal_value_sets" if x & y else "disjoint_value_sets"
            qual.require(value["relation"] == relation, "detached lineage version set relation differs")
            seen[relation] += 1
            if a_versions is not None:
                qual.require(key in a_versions and key in b_versions,
                             "detached lineage differing version is not shared")
                for prefix, version, detail, vals in (
                    ("first", a_versions[key], a_details, x), ("second", b_versions[key], b_details, y)):
                    _equal(value[prefix+"_catalog_occurrence_count"], version["catalog_occurrence_count"],
                           "detached lineage scoped version occurrence count differs")
                    _equal(value[prefix+"_citation_pair_count"], version["citation_pair_count"],
                           "detached lineage scoped version citation count differs")
                    qual.require(len(vals) == _variant_size(version, index),
                                 "detached lineage scoped version variant cardinality differs")
                    if index == 3:
                        qual.require(vals == {s for s in native.STATES if version["catalog_currency_state_counts"][s]},
                                     "detached lineage scoped version currency values differ")
                    elif key in detail[index]:
                        qual.require(vals == detail[index][key][1],
                                     "detached lineage scoped version disclosed variants differ")
        qual.require(all(seen[key] == counts[key] for key in RELATIONS[1:]),
                     "detached lineage differing version relation counts differ")
        if a_versions is not None:
            # Where both variant sets are disclosed, even an omitted
            # difference can be checked. Singleton digest values not
            # disclosed by the native summary remain unknown.
            for key in set(a_versions) & set(b_versions):
                if index == 3:
                    left = {s for s in native.STATES if a_versions[key]["catalog_currency_state_counts"][s]}
                    right = {s for s in native.STATES if b_versions[key]["catalog_currency_state_counts"][s]}
                elif key in a_details[index] and key in b_details[index]:
                    left, right = a_details[index][key][1], b_details[index][key][1]
                else:
                    if _variant_size(a_versions[key], index) != _variant_size(b_versions[key], index):
                        qual.require((key,) in rows, "detached lineage unequal cardinalities omit a version difference")
                    continue
                qual.require(((key,) in rows) == (left != right),
                             "detached lineage disclosed variant difference roster differs")


def _universe(view):
    return (view["distinct_declared_source_identity_count"], view["distinct_declared_source_version_count"],
            view["distinct_exact_source_text_digest_count"])


def _choose_two(value):
    return value * (value - 1) // 2


def _membership_bounds(versions, n):
    """Bound actual per-key scope membership using occurrence counts.

    A version may occur in multiple arms. Each catalog-only arm
    requires at least one uncited occurrence, and each cited arm
    requires at least one cited occurrence. Identity membership is
    the union of its versions' memberships, not their sum.
    """
    by_version = {}
    cited_versions = {}
    for key, row in versions.items():
        k = _count(row["distinct_target_arm_count"], n, 1)
        cited = row["cited_catalog_occurrence_count"]
        uncited = row["uncited_catalog_occurrence_count"]
        lo = max(int(cited > 0), k-uncited)
        hi = min(k, cited)
        qual.require(0 <= lo <= hi, "detached lineage cited arm membership is impossible")
        by_version[key] = (k, k)
        cited_versions[key] = (lo, hi)

    def union(values):
        return max(v[0] for v in values), min(n, sum(v[1] for v in values))

    ids = _identities(versions)
    by_identity = {key: union([by_version[v] for v in values]) for key, values in ids.items()}
    cited_identities = {key: union([cited_versions[v] for v in values]) for key, values in ids.items()}
    return {"source_version_overlap": (by_version, cited_versions),
            "source_identity_overlap": (by_identity, cited_identities)}


def _arm_membership_checks(view, versions, arms, margins):
    """Double count disclosed arm memberships and shared pairs.

    Every version occurring in k arms contributes k to the sum of
    per-arm distinct counts and choose(k,2) to the sum of pairwise
    intersections. This is exact for catalog version memberships.
    Cited versions and identities provide only lower/upper bounds.
    No unreported individual arm membership is invented.
    """
    n = len(arms)
    if n < 2:
        return
    bounds = _membership_bounds(versions, n)
    for name, rosters in bounds.items():
        for i, roster in enumerate(rosters):
            kind = ("catalog", "cited_catalog")[i]
            total = sum(margins[arm,name][i] for arm in arms)
            shared = 0
            lo = sum(a for a,b in roster.values())
            hi = sum(b for a,b in roster.values())
            pair_lo = sum(_choose_two(a) for a,b in roster.values())
            pair_hi = sum(_choose_two(b) for a,b in roster.values())
            forced = sum(a == n for a,b in roster.values())
            possible = sum(b >= 2 for a,b in roster.values())
            qual.require(lo <= total <= hi, "detached lineage arm membership total differs")
            for row in view["target_arm_overlap"]:
                count = row[name][kind]["shared_distinct_key_count"]
                qual.require(forced <= count <= possible, "detached lineage arm pair membership outside bounds")
                shared += count
            qual.require(pair_lo <= shared <= pair_hi,
                         "detached lineage shared arm membership total differs")


def _global_variant_values(versions, details, key, index):
    if index == 3:
        return {s for s in native.STATES if versions[key]["catalog_currency_state_counts"][s]}
    if key in details[index]:
        return details[index][key][1]
    return None


def _observe(mapping, key, value, message):
    qual.require(key not in mapping or mapping[key] == value, message)
    mapping[key] = value


def _arm_variant_checks(view, versions, details):
    """Check disclosed scope-specific version counts and variant sets.

    The native report only provides a variant set for scopes that
    differ. Reconcile all such disclosures against their containing
    version, including repeated appearances across pair comparisons.
    Equal or absent comparisons do not reveal singleton digest values.
    """
    counts = defaultdict(dict)
    variants = defaultdict(dict)
    pairs = {}
    for comparison in view["target_arm_shared_version_differences"]:
        a, b = comparison["first"], comparison["second"]
        for index, field in enumerate(comparison["by_version_field"]):
            observed = set()
            pairs[a,b,index] = observed
            for row in field["differing_versions"]:
                key = row["source_version_sha256"]
                qual.require(key in versions, "detached lineage arm conflict has unknown version")
                parent = versions[key]
                qual.require(parent["distinct_target_arm_count"] >= 2,
                             "detached lineage arm conflict version occurs in one arm")
                observed.add(key)
                actual_sets = []
                for name, prefix in ((a,"first"), (b,"second")):
                    n = row[prefix+"_catalog_occurrence_count"]
                    c = row[prefix+"_citation_pair_count"]
                    vals = set(row[prefix+"_distinct_values"])
                    qual.require(n <= parent["catalog_occurrence_count"] and c <= parent["citation_pair_count"],
                                 "detached lineage arm conflict exceeds containing version")
                    qual.require(len(vals) <= _variant_size(parent,index),
                                 "detached lineage arm variant cardinality exceeds containing version")
                    allowed = _global_variant_values(versions, details, key, index)
                    if allowed is not None:
                        qual.require(vals <= allowed, "detached lineage arm variant not in containing version")
                    _observe(counts[key], name, (n,c), "detached lineage arm version counts differ across comparisons")
                    _observe(variants[key,index], name, vals,
                             "detached lineage arm variant sets differ across comparisons")
                    actual_sets.append(vals)
                qual.require(len(actual_sets[0] | actual_sets[1]) <= _variant_size(parent,index),
                             "detached lineage arm variant union exceeds containing version")

    for key, observed in counts.items():
        parent = versions[key]
        missing = parent["distinct_target_arm_count"] - len(observed)
        total_n = sum(value[0] for value in observed.values())
        total_c = sum(value[1] for value in observed.values())
        qual.require(missing >= 0 and total_n + missing <= parent["catalog_occurrence_count"] and
                     total_c <= parent["citation_pair_count"],
                     "detached lineage disclosed arm version membership exceeds containing version")
        if missing == 0:
            qual.require(total_n == parent["catalog_occurrence_count"] and
                         total_c == parent["citation_pair_count"],
                         "detached lineage complete arm version counts differ")

    for (key,index), observed in variants.items():
        parent = versions[key]
        union = set().union(*observed.values())
        unseen_n = parent["catalog_occurrence_count"] - sum(counts[key][name][0] for name in observed)
        size = _variant_size(parent,index)
        qual.require(len(union) <= size <= len(union)+unseen_n,
                     "detached lineage arm variant union cardinality differs")
        if len(observed) == parent["distinct_target_arm_count"]:
            qual.require(len(union) == size, "detached lineage complete arm variant union differs")
        # A conflict may be omitted only if the two known value sets
        # actually agree. Unknown scopes cannot be reconstructed here.
        for a,b in combinations(sorted(observed),2):
            qual.require((key in pairs[a,b,index]) == (observed[a] != observed[b]),
                         "detached lineage known arm variant difference roster differs")


def _protected_version_identity(versions):
    seen = {}
    for view in versions.values():
        for key,row in view.items():
            _observe(seen,key,row["source_identity_sha256"],
                     "detached lineage shared version declared identity differs across partitions")


def _protected_text_margins(overlap, views):
    """The native partition summaries disclose exact catalog text counts.

    Cited distinct text counts are not independently disclosed. Bound
    them using the number of cited and uncited catalog occurrences.
    """
    for row in overlap:
        value = row["exact_text_digest_overlap"]
        for label,prefix in ((row["first"],"first"), (row["second"],"second")):
            scope = views[label]
            n = scope["distinct_exact_source_text_digest_count"]
            roster = scope["catalog_and_cited_occurrences"]
            field = prefix+"_distinct_key_count"
            _equal(value["catalog"][field], n, "detached lineage protected text catalog margin differs")
            count = value["cited_catalog"][field]
            lo = max(int(roster["cited_catalog_occurrence_count"]>0), n-roster["uncited_catalog_occurrence_count"])
            hi = min(n,roster["cited_catalog_occurrence_count"])
            qual.require(lo <= count <= hi, "detached lineage protected cited text margin outside bounds")


def check_view(view, arms):
    versions = _version_index(view)
    details = _issue_details(view, versions, _identities(versions))
    counts = _scope_counts(view["cells"], arms, "arm_id")
    margins = _comparisons(view["target_arm_overlap"], view["target_arm_shared_version_differences"],
                           arms, counts, _universe(view))
    _arm_membership_checks(view, versions, arms, margins)
    _arm_variant_checks(view, versions, details)
    return versions, details


def check_protected(payload, partitions):
    labels = sorted(separation.PROTECTED)
    qual.require(set(partitions) == set(labels), "detached lineage protected comparison roster differs")
    views = {name: partitions[name] for name in labels}
    versions = {name: _version_index(view) for name, view in views.items()}
    _protected_version_identity(versions)
    details = {name: _issue_details(view, versions[name], _identities(versions[name]))
               for name, view in views.items()}
    counts = {name: [view["catalog_and_cited_occurrences"]["catalog_occurrence_count"],
                     view["catalog_and_cited_occurrences"]["citation_pair_count"]]
              for name, view in views.items()}
    universe = tuple(sum(_universe(view)[i] for view in views.values()) for i in range(3))
    _comparisons(payload["cross_protected_partition_overlap"],
                 payload["cross_protected_partition_shared_version_differences"],
                 labels, counts, universe, versions, details)
    _protected_text_margins(payload["cross_protected_partition_overlap"], views)
