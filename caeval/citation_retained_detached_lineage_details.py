"""Check disclosed source-lineage issue and overlap tables.

The native source lineage report intentionally omits the occurrence rows.
This verifier reconstructs only relationships that follow from disclosed
version summaries and counts. Where sets are withheld it checks necessary
bounds, not their actual membership, retrieval behavior or contamination.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from . import citation_applicability as qual
from . import citation_retained_source_lineage as native

ROSTER = (
    "catalog_occurrence_count", "cited_catalog_occurrence_count",
    "uncited_catalog_occurrence_count", "citation_pair_count",
    "distinct_response_cell_count", "distinct_declared_group_count",
    "distinct_target_arm_count", "distinct_partition_count",
    "catalog_currency_state_counts", "citation_currency_state_counts",
)
ADDITIVE = ROSTER[:4]
DISTINCT = ROSTER[4:8]
CURRENCY = ROSTER[8:]
VERSION_FIELDS = ("text_sha256", "provenance_sha256", "validity_sha256", "currency_state")
VERSION_COUNTS = {
    "text_sha256": "distinct_text_digest_count",
    "provenance_sha256": "distinct_provenance_digest_count",
    "validity_sha256": "distinct_validity_digest_count",
}
OVERLAPS = {
    "source_identity_overlap": "source_identity_sha256",
    "source_version_overlap": "source_version_sha256",
    "exact_text_digest_overlap": "text_sha256",
}
MARGINS = (
    "first_distinct_key_count", "second_distinct_key_count", "shared_distinct_key_count",
    "first_only_key_count", "second_only_key_count",
)
RELATIONS = (
    "identical_value_sets", "overlapping_unequal_value_sets", "disjoint_value_sets",
)


def _eq(a, b, message):
    qual.require(qual.canonical(a) == qual.canonical(b), message)


def _index(rows, key, limit=native.MAX_DISTINCT_KEYS):
    result = {}
    for row in qual.array(rows, limit):
        qual.require(isinstance(row, dict), "lineage diagnostic row must be an object")
        ident = row[key]
        qual.require(isinstance(ident, str) and ident not in result,
                     "duplicate or invalid lineage diagnostic key")
        result[ident] = row
    return result


def _versions(view):
    rows = _index(view["version_summaries"], "source_version_sha256")
    for key, row in rows.items():
        qual.digest(key)
        qual.digest(row["source_identity_sha256"])
    return rows


def _roster(row):
    return {key: row[key] for key in ROSTER}


def _count(value, cap):
    return qual.integer(value, 0, cap)


def _bounded_roster(row, parent):
    """Check a disclosed subset roster against its containing roster."""
    n = qual.integer(row["catalog_occurrence_count"], 1, parent["catalog_occurrence_count"])
    for key in ADDITIVE + DISTINCT:
        _count(row[key], parent[key])
    qual.require(row["cited_catalog_occurrence_count"] + row["uncited_catalog_occurrence_count"] == n,
                 "lineage issue catalog denominator differs")
    qual.require(row["cited_catalog_occurrence_count"] <= row["citation_pair_count"] and
                 bool(row["cited_catalog_occurrence_count"]) == bool(row["citation_pair_count"]),
                 "lineage issue citation denominator differs")
    for key in DISTINCT:
        qual.require(row[key] <= n, "lineage issue distinct count exceeds occurrences")
    for key in CURRENCY:
        qual.fields(row[key], native.STATES)
        for state in native.STATES:
            _count(row[key][state], parent[key][state])
    qual.require(sum(row[CURRENCY[0]].values()) == n and
                 sum(row[CURRENCY[1]].values()) == row["citation_pair_count"],
                 "lineage issue currency denominator differs")
    return n


def _partition_sum(row, parts):
    """Sum disjoint occurrence sets; distinct entity counts are unions."""
    qual.require(bool(parts), "lineage issue has no contributing versions")
    for key in ADDITIVE:
        qual.require(row[key] == sum(part[key] for part in parts),
                     "lineage issue version occurrence totals differ")
    for key in CURRENCY:
        for state in native.STATES:
            qual.require(row[key][state] == sum(part[key][state] for part in parts),
                         "lineage issue version currency totals differ")
    for key in DISTINCT:
        values = [part[key] for part in parts]
        qual.require(max(values) <= row[key] <= sum(values),
                     "lineage issue distinct union count outside bounds")


def _values(values, field, cap, minimum=1):
    values = qual.array(values, cap, minimum)
    for value in values:
        if field == "currency_state":
            qual.require(isinstance(value, str) and value in native.STATES,
                         "invalid lineage currency value")
        else:
            qual.digest(value)
    qual.require(values == sorted(set(values)), "lineage diagnostic values not canonical")
    return values


def _version_size(version, field):
    if field == "currency_state":
        return sum(version["catalog_currency_state_counts"][s] > 0 for s in native.STATES)
    return version[VERSION_COUNTS[field]]


def _currency_set(version):
    return sorted(s for s in native.STATES if version["catalog_currency_state_counts"][s] > 0)


def _issue_table(view, versions):
    """Validate issue membership when the version summary exposes it.

    Text-digest groups are not disclosed as a complete index. Their
    conflict entries are only checked against known version/identity
    keys and subset bounds, plus their mutual cross-table consistency.
    """
    roster = view["catalog_and_cited_occurrences"]
    tables = _index(view["lineage_issues"], "issue", len(native.ISSUES))
    qual.require(list(tables) == list(native.ISSUES), "lineage issue taxonomy differs")
    details = {}
    identities = {}
    for key, version in versions.items():
        identities.setdefault(version["source_identity_sha256"], []).append(key)
    for name in native.ISSUES:
        item = tables[name]
        qual.fields(item, ("issue", "affected_key_count", "details"))
        rows = _index(item["details"], "key_sha256")
        qual.require(list(rows) == sorted(rows), "lineage issue keys not canonical")
        qual.require(_count(item["affected_key_count"], native.MAX_DISTINCT_KEYS) == len(rows),
                     "lineage issue count differs")
        details[name] = rows
        for key, row in rows.items():
            qual.digest(key)
            qual.fields(row, ("key_sha256", "distinct_value_count", "distinct_values", "issue", *ROSTER))
            qual.require(row["issue"] == name, "lineage issue detail has wrong taxonomy")
            n = _bounded_roster(row, roster)
            field = VERSION_FIELDS[native.ISSUES.index(name)] if name in native.ISSUES[:4] else "digest"
            values = _values(row["distinct_values"], field, n, 2)
            qual.require(_count(row["distinct_value_count"], n) == len(values),
                         "lineage issue distinct value count differs")
        if name in native.ISSUES[:4]:
            field = VERSION_FIELDS[native.ISSUES.index(name)]
            expected = {key for key, version in versions.items() if _version_size(version, field) > 1}
            qual.require(set(rows) == expected, "lineage version conflict roster differs")
            for key, row in rows.items():
                version = versions[key]
                _eq(_roster(row), _roster(version), "lineage version conflict occurrence roster differs")
                qual.require(row["distinct_value_count"] == _version_size(version, field),
                             "lineage version conflict distinct count differs")
                if field == "currency_state":
                    _eq(row["distinct_values"], _currency_set(version),
                        "lineage version currency conflict values differ")
        elif name == native.ISSUES[4]:
            expected = {key for key, values in identities.items() if len(values) > 1}
            qual.require(set(rows) == expected, "lineage identity version conflict roster differs")
            for key, row in rows.items():
                _eq(row["distinct_values"], sorted(identities[key]),
                    "lineage identity conflict version keys differ")
                _partition_sum(row, [versions[v] for v in identities[key]])
        elif name == native.ISSUES[5]:
            for row in rows.values():
                qual.require(set(row["distinct_values"]) <= set(identities),
                             "lineage text conflict references unknown identity")
        else:
            for row in rows.values():
                qual.require(set(row["distinct_values"]) <= set(versions),
                             "lineage text conflict references unknown version")

    identity_rows, version_rows = details[native.ISSUES[5]], details[native.ISSUES[6]]
    qual.require(set(identity_rows) <= set(version_rows),
                 "lineage multi-identity text conflict lacks version conflict")
    for key, row in version_rows.items():
        ids = sorted({versions[v]["source_identity_sha256"] for v in row["distinct_values"]})
        if len(ids) > 1:
            qual.require(key in identity_rows, "lineage multi-identity text conflict missing")
            other = identity_rows[key]
            _eq(other["distinct_values"], ids, "lineage text identity and version sets disagree")
            _eq(_roster(other), _roster(row), "lineage text conflict occurrence rosters differ")
        else:
            qual.require(key not in identity_rows, "single-identity text claims multiple identities")
        contributing = [versions[v] for v in row["distinct_values"]]
        for field in ADDITIVE:
            qual.require(row[field] <= sum(v[field] for v in contributing),
                         "lineage text conflict exceeds contributing version occurrences")
    # Text groups are disjoint by their exact digest. Although the full
    # index is absent, the disclosed conflict groups cannot exceed totals.
    for field in ADDITIVE:
        qual.require(sum(row[field] for row in version_rows.values()) <= roster[field],
                     "lineage text conflict groups exceed catalog totals")


def _scope_caps(cells, labels, field):
    caps = {label: Counter() for label in labels}
    for cell in cells:
        label = cell[field]
        qual.require(label in caps, "lineage cell outside diagnostic scope")
        if cell["catalog_occurrence_count"] is None:
            continue
        caps[label]["catalog"] += cell["catalog_occurrence_count"]
        caps[label]["pairs"] += cell["citation_pair_count"] - cell["missing_catalog_citation_pair_count"]
    return caps


def _margins(value, a_cap, b_cap):
    qual.fields(value, MARGINS)
    a = _count(value[MARGINS[0]], a_cap)
    b = _count(value[MARGINS[1]], b_cap)
    both = _count(value[MARGINS[2]], min(a, b))
    qual.require(_count(value[MARGINS[3]], a) == a - both and
                 _count(value[MARGINS[4]], b) == b - both,
                 "lineage overlap set arithmetic differs")
    qual.require(bool(a) == bool(a_cap) and bool(b) == bool(b_cap),
                 "lineage overlap empty-scope denominator differs")
    return a, b, both


def _bound_union(margins, global_count):
    """Necessary union bounds for disclosed pairwise set cardinalities.

    Exact for two scopes, not a reconstruction of omitted set elements.
    For larger rosters the second-order inclusion-exclusion expression
    is a valid lower bound, even if it happens to be negative.
    """
    counts = {}
    shared = 0
    pair_unions = []
    for (a, b), (x, y, common) in margins.items():
        for label, count in ((a, x), (b, y)):
            if label in counts:
                qual.require(counts[label] == count, "lineage overlap scope margin differs")
            counts[label] = count
        shared += common
        pair_unions.append(x+y-common)
    if counts:
        low = max(max(counts.values()), max(pair_unions), sum(counts.values())-shared)
        high = sum(counts.values())
        # Every known pair overlap saves at least that many elements.
        high -= max(value[2] for value in margins.values())
        qual.require(low <= global_count <= high, "lineage global distinct count outside overlap bounds")
    return counts


def _pair_rows(rows, labels):
    pairs = list(combinations(sorted(labels), 2))
    result = {}
    for row in qual.array(rows, len(pairs), len(pairs)):
        key = row["first"], row["second"]
        qual.require(key in pairs and key not in result, "lineage comparison scope pair differs")
        result[key] = row
    qual.require(list(result) == pairs, "lineage comparison scope pair order differs")
    return result


def _overlap_tables(rows, labels, caps, global_counts=None, exact=None):
    """Return disclosed shared-version margins for subsequent conflict checks."""
    result = _pair_rows(rows, labels)
    margins = {(field, kind): {} for field in OVERLAPS.values() for kind in ("catalog", "cited_catalog")}
    for key, row in result.items():
        a, b = key
        qual.fields(row, ("first", "second", *OVERLAPS, "overlap_establishes_contamination"))
        qual.require(row["overlap_establishes_contamination"] is False,
                     "lineage overlap claims contamination")
        for name, field in OVERLAPS.items():
            record = row[name]
            qual.fields(record, ("catalog", "cited_catalog"))
            full = _margins(record["catalog"], caps[a]["catalog"], caps[b]["catalog"])
            cited = _margins(record["cited_catalog"], min(caps[a]["catalog"], caps[a]["pairs"]),
                              min(caps[b]["catalog"], caps[b]["pairs"]))
            qual.require(all(x <= y for x, y in zip(cited, full)),
                         "lineage cited overlap exceeds full catalog overlap")
            margins[field, "catalog"][key] = full
            margins[field, "cited_catalog"][key] = cited
            if exact is not None and field in exact[a]:
                for kind, values in (("catalog", full), ("cited_catalog", cited)):
                    x, y = exact[a][field][kind], exact[b][field][kind]
                    qual.require(values == (len(x), len(y), len(x & y)),
                                 "lineage protected overlap disagrees with disclosed version keys")
        for kind in ("catalog", "cited_catalog"):
            version = margins["source_version_sha256", kind][key]
            identity = margins["source_identity_sha256", kind][key]
            qual.require(identity[0] <= version[0] and identity[1] <= version[1] and
                         (not version[2] or identity[2] > 0),
                         "lineage identity and version overlap margins disagree")
    for (field, kind), values in margins.items():
        if not values:
            continue
        if global_counts is not None and kind == "catalog":
            _bound_union(values, global_counts[field])
        else:
            # Consistent margins even when no global union is disclosed.
            seen = {}
            for (a, b), (x, y, _) in values.items():
                for label, count in ((a, x), (b, y)):
                    qual.require(label not in seen or seen[label] == count,
                                 "lineage overlap scope margin differs")
                    seen[label] = count
    return margins["source_version_sha256", "catalog"]


def _difference(row, field, version, caps, exact_versions=None, disclosed=None):
    qual.fields(row, ("source_version_sha256", "relation", "first_distinct_values",
                      "second_distinct_values", "first_catalog_occurrence_count",
                      "second_catalog_occurrence_count", "first_citation_pair_count",
                      "second_citation_pair_count"))
    a, b = caps
    left_n = qual.integer(row["first_catalog_occurrence_count"], 1, a["catalog"])
    right_n = qual.integer(row["second_catalog_occurrence_count"], 1, b["catalog"])
    left_pairs = _count(row["first_citation_pair_count"], a["pairs"])
    right_pairs = _count(row["second_citation_pair_count"], b["pairs"])
    left = _values(row["first_distinct_values"], field, left_n)
    right = _values(row["second_distinct_values"], field, right_n)
    x, y = set(left), set(right)
    qual.require(x != y, "lineage differing version has identical value sets")
    relation = "overlapping_unequal_value_sets" if x & y else "disjoint_value_sets"
    qual.require(row["relation"] == relation, "lineage version set relation differs")
    if version is not None:
        qual.require(left_n+right_n <= version["catalog_occurrence_count"] and
                     left_pairs+right_pairs <= version["citation_pair_count"] and
                     len(x | y) <= _version_size(version, field),
                     "lineage version difference exceeds pooled version counts")
        if field == "currency_state":
            qual.require(x | y <= set(_currency_set(version)), "lineage version difference invents currency state")
        if disclosed is not None:
            qual.require(x | y <= disclosed, "lineage version difference invents disclosed conflict value")
    if exact_versions is not None:
        for values, n, pairs, v in ((left, left_n, left_pairs, exact_versions[0]),
                                    (right, right_n, right_pairs, exact_versions[1])):
            qual.require(n == v["catalog_occurrence_count"] and pairs == v["citation_pair_count"]
                         and len(values) == _version_size(v, field),
                         "lineage protected version difference disagrees with scoped counts")
            if field == "currency_state":
                _eq(values, _currency_set(v), "lineage protected currency sets differ")
    return relation, (left_n, left_pairs), (right_n, right_pairs)


def _differences(rows, labels, caps, shared_margins, versions=None, exact=None, conflicts=None):
    result = _pair_rows(rows, labels)
    observed = {}
    for (a, b), row in result.items():
        qual.fields(row, ("first", "second", "by_version_field",
                          "source_identity_authenticated", "causal_attribution_established"))
        qual.require(row["source_identity_authenticated"] is False and row["causal_attribution_established"] is False,
                     "lineage difference claims attribution")
        fields = _index(row["by_version_field"], "field", len(VERSION_FIELDS))
        qual.require(list(fields) == list(VERSION_FIELDS), "lineage version comparison field roster differs")
        shared = shared_margins[a, b][2]
        exact_shared = set(exact[a]) & set(exact[b]) if exact is not None else None
        for field, value in fields.items():
            qual.fields(value, ("field", "shared_declared_version_count", "relation_counts", "differing_versions"))
            qual.require(_count(value["shared_declared_version_count"], shared) == shared,
                         "lineage shared version denominator differs")
            qual.fields(value["relation_counts"], RELATIONS)
            counts = {name: _count(value["relation_counts"][name], shared) for name in RELATIONS}
            qual.require(sum(counts.values()) == shared, "lineage version relation count denominator differs")
            entries = _index(value["differing_versions"], "source_version_sha256", shared)
            qual.require(list(entries) == sorted(entries), "lineage version difference keys not canonical")
            seen = Counter()
            for key, entry in entries.items():
                qual.digest(key)
                if versions is not None:
                    qual.require(key in versions, "lineage difference references unknown version")
                if exact_shared is not None:
                    qual.require(key in exact_shared, "lineage difference references unshared version")
                disclosed = None
                if conflicts is not None and key in conflicts[field]:
                    disclosed = set(conflicts[field][key]["distinct_values"])
                relation, left, right = _difference(
                    entry, field, None if versions is None else versions[key], (caps[a], caps[b]),
                    None if exact is None else (exact[a][key], exact[b][key]), disclosed)
                for label, observation in ((a, left), (b, right)):
                    ident = label, key
                    qual.require(ident not in observed or observed[ident] == observation,
                                 "lineage version scope occurrence margins differ")
                    observed[ident] = observation
                seen[relation] += 1
            qual.require(seen[RELATIONS[1]] == counts[RELATIONS[1]] and
                         seen[RELATIONS[2]] == counts[RELATIONS[2]],
                         "lineage differing version relation roster differs")
            if exact_shared is not None and field == "currency_state":
                expected = {key for key in exact_shared
                            if _currency_set(exact[a][key]) != _currency_set(exact[b][key])}
                qual.require(set(entries) == expected, "lineage protected currency difference roster differs")
            if exact_shared is not None:
                # Different cardinalities imply unequal sets. Equal
                # cardinalities alone do not prove equal values.
                required = {key for key in exact_shared
                            if _version_size(exact[a][key], field) != _version_size(exact[b][key], field)}
                qual.require(required <= set(entries), "lineage protected distinct-count difference missing")
    if versions is not None:
        # Aggregate observed scope/version pairs in one pass. A large
        # detached report may contain many distinct version keys.
        catalog_totals, pair_totals = Counter(), Counter()
        for (_, ident), (n, pairs) in observed.items():
            catalog_totals[ident] += n
            pair_totals[ident] += pairs
        for key, version in versions.items():
            qual.require(catalog_totals[key] <= version["catalog_occurrence_count"] and
                         pair_totals[key] <= version["citation_pair_count"],
                         "lineage cross-scope occurrence observations exceed pooled version")


def check_view(view, arms):
    """Check native lineage details for one matched/protected view."""
    versions = _versions(view)
    _issue_table(view, versions)
    caps = _scope_caps(view["cells"], arms, "arm_id")
    totals = {
        "source_identity_sha256": view["distinct_declared_source_identity_count"],
        "source_version_sha256": view["distinct_declared_source_version_count"],
        "text_sha256": view["distinct_exact_source_text_digest_count"],
    }
    margins = _overlap_tables(view["target_arm_overlap"], arms, caps, totals)
    issues = _index(view["lineage_issues"], "issue", len(native.ISSUES))
    conflicts = {field: _index(issues[name]["details"], "key_sha256")
                 for field, name in zip(VERSION_FIELDS, native.ISSUES)}
    _differences(view["target_arm_shared_version_differences"], arms, caps, margins,
                 versions=versions, conflicts=conflicts)


def check_protected(payload):
    """Use disclosed per-partition versions for exact cross-partition keys."""
    parts = _index(payload["by_partition"], "partition", 2)
    caps = {}
    versions = {}
    exact = {}
    for label, view in parts.items():
        counts = view["catalog_and_cited_occurrences"]
        caps[label] = Counter(catalog=counts["catalog_occurrence_count"], pairs=counts["citation_pair_count"])
        versions[label] = _versions(view)
        exact[label] = {}
        for field in ("source_version_sha256", "source_identity_sha256"):
            rows = list(versions[label].values())
            exact[label][field] = {
                "catalog": {row[field] for row in rows},
                "cited_catalog": {row[field] for row in rows if row["cited_catalog_occurrence_count"] > 0},
            }
    margins = _overlap_tables(payload["cross_protected_partition_overlap"], parts, caps, exact=exact)
    _differences(payload["cross_protected_partition_shared_version_differences"], parts, caps, margins,
                 exact=versions)
