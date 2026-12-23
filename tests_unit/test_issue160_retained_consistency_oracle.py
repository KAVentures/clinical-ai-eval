"""Independent finite-model checks for retained source-consistency logic.

These tests deliberately use a small graph-search and disjoint-set oracle,
rather than the optimized bitset or delta-chain implementation under test.
Inputs are synthetic partial assertions, not provider evidence. Successful
results cannot authenticate an actual Git object, review, or candidate.
"""
from __future__ import annotations

import itertools
import random

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate


def oid(node, fmt):
    width = 40 if fmt == "sha1" else 64
    return format(node + 1, "0{}x".format(width))


def tree_digest(node):
    # Synthetic distinct commitment identifiers, not hashes of real trees.
    return format(node + 1000, "064x")


def closure(nodes, edges):
    """Slow independent reachability oracle by one search from each node."""
    reached = {}
    for start in nodes:
        frontier = [start]
        seen = {start}
        while frontier:
            current = frontier.pop()
            for left, right in edges:
                if left == current and right not in seen:
                    seen.add(right)
                    frontier.append(right)
        reached[start] = seen
    return reached


def ancestry_oracle(nodes, declarations):
    positives, negatives = set(), set()
    merge_bases = {}
    for kind, a, b, value in declarations:
        if kind == "assert":
            (positives if value else negatives).add((a, b))
        elif kind == "merge":
            pair = tuple(sorted((a, b)))
            if pair in merge_bases and merge_bases[pair] != value:
                return False
            merge_bases[pair] = value
            positives.add((value, a))
            positives.add((value, b))
        else:
            raise AssertionError("unknown oracle declaration")
    if positives & negatives:
        return False
    known = closure(nodes, positives)
    for a, b in negatives:
        if b in known[a]:
            return False
    # Distinct mutually reachable nodes cannot be in a commit DAG.
    for a, b in itertools.combinations(nodes, 2):
        if b in known[a] and a in known[b]:
            return False
    # A reported unique merge base cannot contradict the stated positive
    # relations. Unrelated or incomparable unknown ancestors stay unknown.
    for (a, b), fork in merge_bases.items():
        if b in known[a] and fork != a:
            return False
        if a in known[b] and fork != b:
            return False
        for other in nodes:
            if other != fork and other in known[fork]:
                if a in known[other] and b in known[other]:
                    return False
    return True


def accepts_ancestry(nodes, declarations, fmt="sha1"):
    observed = audit.RetainedAncestry(fmt)
    try:
        # Register isolated nodes without implying any inter-node relation.
        for n in nodes:
            observed.assertion(oid(n, fmt), oid(n, fmt), True)
        for kind, a, b, value in declarations:
            if kind == "assert":
                observed.assertion(oid(a, fmt), oid(b, fmt), value)
            else:
                observed.merge_base(oid(a, fmt), oid(b, fmt), oid(value, fmt))
        observed.finish()
    except gate.GateError:
        return False
    return True


def test_all_three_node_partial_ancestry_relations():
    nodes = tuple(range(3))
    pairs = [(a, b) for a in nodes for b in nodes if a != b]
    accepted, refused = 0, 0
    for states in itertools.product((None, False, True), repeat=len(pairs)):
        declarations = [
            ("assert", a, b, state)
            for (a, b), state in zip(pairs, states)
            if state is not None
        ]
        expected = ancestry_oracle(nodes, declarations)
        actual = accepts_ancestry(nodes, declarations)
        reversed_actual = accepts_ancestry(nodes, declarations[::-1])
        assert actual == expected, declarations
        assert reversed_actual == expected, declarations
        accepted += int(expected)
        refused += int(not expected)
    assert accepted + refused == 3 ** 6
    assert accepted > 0 and refused > 0


def valid_graph_declarations(rng, nodes):
    order = list(nodes)
    rng.shuffle(order)
    edges = {
        (a, b)
        for i, a in enumerate(order)
        for b in order[i + 1:]
        if rng.random() < 0.42
    }
    actual = closure(nodes, edges)
    claims = [("assert", a, b, True) for a, b in sorted(edges)]
    # Select only some of the real negative relations. In particular,
    # silence is not represented as a negative observation.
    claims.extend(
        ("assert", a, b, False)
        for a in nodes for b in nodes
        if b not in actual[a] and rng.random() < 0.31
    )
    for a, b in itertools.combinations(nodes, 2):
        common = {c for c in nodes if a in actual[c] and b in actual[c]}
        maximal = [
            c for c in common
            if not any(d != c and d in actual[c] for d in common)
        ]
        if len(maximal) == 1 and rng.random() < 0.65:
            claims.append(("merge", a, b, maximal[0]))
    rng.shuffle(claims)
    return claims, actual


@pytest.mark.parametrize("fmt", ["sha1", "sha256"])
def test_valid_random_dags_and_unique_merge_bases(fmt):
    rng = random.Random(160188)
    nodes = tuple(range(6))
    bases = 0
    contradictions = 0
    for case in range(180):
        claims, reach = valid_graph_declarations(rng, nodes)
        bases += sum(kind == "merge" for kind, *_ in claims)
        assert ancestry_oracle(nodes, claims)
        assert accepts_ancestry(nodes, claims, fmt), (case, claims)
        # A known reachable path contradicted by a negative declaration
        # must be refused even if the negative comes before positive edges.
        known_pairs = [(a, b) for a in nodes for b in reach[a] if a != b]
        if known_pairs:
            a, b = rng.choice(sorted(known_pairs))
            bad = [("assert", a, b, False), *claims]
            rng.shuffle(bad)
            assert not ancestry_oracle(nodes, bad)
            assert not accepts_ancestry(nodes, bad, fmt), (case, bad)
            contradictions += 1
        # Duplicate a real declaration exactly. Repeated observations do
        # not change the consistency outcome.
        if claims:
            repeated = claims + [claims[0]]
            assert accepts_ancestry(nodes, repeated, fmt)
    assert bases > 100
    assert contradictions > 100


def test_mixed_partial_merge_base_declarations_match_slow_oracle():
    rng = random.Random(47424311256)
    nodes = tuple(range(5))
    outcomes = set()
    for case in range(400):
        claims = []
        for _ in range(rng.randrange(0, 14)):
            a, b = rng.choice(nodes), rng.choice(nodes)
            if rng.random() < 0.34:
                claims.append(("merge", a, b, rng.choice(nodes)))
            else:
                claims.append(("assert", a, b, rng.choice((True, False))))
        expected = ancestry_oracle(nodes, claims)
        outcomes.add(expected)
        assert accepts_ancestry(nodes, claims) == expected, (case, claims)
        rng.shuffle(claims)
        assert accepts_ancestry(nodes, claims) == expected, (case, claims)
    assert outcomes == {True, False}


class Components:
    """Independent disjoint-set model for equal-entry implications."""

    def __init__(self, nodes):
        self.parents = {n: n for n in nodes}

    def root(self, node):
        while self.parents[node] != node:
            node = self.parents[node]
        return node

    def join(self, left, right):
        self.parents[self.root(left)] = self.root(right)


# Values are ordinary immutable tuples, so the oracle does not depend on
# canonical JSON serialization or Git parser implementation.
def entry_value(n, mode="100644"):
    return mode, "commit" if mode == "160000" else "blob", n


def entry_doc(value, fmt):
    if value is None:
        return None
    mode, kind, n = value
    return {"mode": mode, "type": kind, "oid": oid(n, fmt)}


def delta_oracle(nodes, entries, edges, counts):
    """Check only explicit entries and complete-delta implications.

    Missing observations are not materialized. Equality along paths with
    no declared change is a logical constraint on explicit observations,
    not an inferred actual source tree or a complete provider inventory.
    """
    distinct = {}
    for left, right, paths in edges:
        if list(paths) != sorted(set(paths)):
            return False
        if bool(paths) != (left != right):
            return False
        pair = tuple(sorted((left, right)))
        if pair in distinct and distinct[pair] != tuple(paths):
            return False
        distinct[pair] = tuple(paths)
        for path in paths:
            a, b = (left, path), (right, path)
            if a not in entries or b not in entries:
                return False
            if entries[a] == entries[b]:
                return False
        if left in counts and right in counts:
            balance = sum(
                int(entries[(right, path)] is not None) -
                int(entries[(left, path)] is not None)
                for path in paths
            )
            if counts[right] - counts[left] != balance:
                return False
    for n, count in counts.items():
        observed_present = sum(tree == n and value is not None
                               for (tree, _), value in entries.items())
        if observed_present > count:
            return False
    # Evaluate each path independently using disjoint sets instead of
    # the candidate implementation's per-component graph walks.
    paths = {path for _, path in entries}
    for path in paths:
        components = Components(nodes)
        for (left, right), changed in distinct.items():
            if path not in changed:
                components.join(left, right)
        known = {}
        for (tree, name), value in entries.items():
            if name != path:
                continue
            root = components.root(tree)
            if root in known and known[root] != value:
                return False
            known[root] = value
    return True


def accepts_delta(nodes, entries, edges, counts, fmt="sha1", rng=None):
    observed = audit.RetainedEntries(fmt)
    try:
        for n in nodes:
            observed.tree(oid(n, fmt), tree_digest(n), counts.get(n))
        observations = list(entries.items())
        if rng is not None:
            rng.shuffle(observations)
        for (n, path), value in observations:
            observed.entry(oid(n, fmt), path, entry_doc(value, fmt))
        for left, right, paths in edges:
            observed.delta(oid(left, fmt), oid(right, fmt), list(paths))
        observed.finish()
    except gate.GateError:
        return False
    return True


def sparse_model(rng, nodes):
    paths = ["cases/{}.py".format(i) for i in range(7)]
    marker = "identity.txt"
    full = {}
    for n in nodes:
        # The marker makes distinct synthetic tree commitments consistent
        # with a nonempty complete delta between any two different trees.
        tree = {marker: entry_value(100 + n)}
        for path in paths:
            choice = rng.randrange(6)
            if choice:
                mode = ("100644", "100755", "120000", "160000")[choice % 4]
                tree[path] = entry_value(choice, mode)
        full[n] = tree
    edges = []
    # Connected graph plus selected chords, for transitive equality and
    # direct change constraints. Reverse orientation has no significance.
    pairs = {(a, a + 1) for a in range(len(nodes) - 1)}
    for a, b in itertools.combinations(nodes, 2):
        if rng.random() < 0.35:
            pairs.add((a, b))
    entries = {}
    for a, b in sorted(pairs):
        changed = tuple(sorted(
            p for p in set(full[a]) | set(full[b])
            if full[a].get(p) != full[b].get(p)
        ))
        for path in changed:
            entries[(a, path)] = full[a].get(path)
            entries[(b, path)] = full[b].get(path)
        edges.append((a, b, changed))
        if rng.random() < 0.25:
            edges.append((b, a, changed))
    for n in nodes:
        for path in paths:
            if rng.random() < 0.25:
                entries[(n, path)] = full[n].get(path)
    counts = {n: len(full[n]) for n in nodes if rng.random() < 0.7}
    rng.shuffle(edges)
    return entries, edges, counts, full


@pytest.mark.parametrize("fmt", ["sha1", "sha256"])
def test_sparse_complete_delta_assertions_against_disjoint_set_oracle(fmt):
    rng = random.Random(18854)
    nodes = tuple(range(5))
    for case in range(120):
        entries, edges, counts, _ = sparse_model(rng, nodes)
        assert delta_oracle(nodes, entries, edges, counts)
        assert accepts_delta(nodes, entries, edges, counts, fmt, rng), case
        assert accepts_delta(nodes, entries, edges[::-1], counts, fmt, rng), case


@pytest.mark.parametrize("mutation", [
    "contradict_entry", "omit_changed_path", "drop_endpoint",
    "insert_unobserved_path", "change_path_count", "reversed_roster",
])
def test_mutated_sparse_assertions_against_slow_oracle(mutation):
    rng = random.Random(160 + len(mutation))
    nodes = tuple(range(5))
    outcomes = set()
    for case in range(90):
        entries, edges, counts, full = sparse_model(rng, nodes)
        entries, edges, counts = dict(entries), list(edges), dict(counts)
        left, right, changed = rng.choice(edges)
        if mutation == "contradict_entry":
            key = rng.choice(sorted(entries))
            old = entries[key]
            entries[key] = None if old is not None else entry_value(999, "100755")
        elif mutation == "omit_changed_path":
            index = next(i for i, row in enumerate(edges)
                         if row == (left, right, changed))
            edges[index] = (left, right, changed[:-1])
        elif mutation == "drop_endpoint":
            entries.pop((left, changed[0]))
        elif mutation == "insert_unobserved_path":
            index = next(i for i, row in enumerate(edges)
                         if row == (left, right, changed))
            edges[index] = (left, right, tuple(sorted((*changed, "unknown.txt"))))
        elif mutation == "change_path_count":
            counts[left] = len(full[left]) + 1
            counts[right] = len(full[right])
        else:
            # One reversed occurrence of the same complete delta claims
            # another roster, not a second independent change.
            edges.append((right, left, changed[:-1]))
        expected = delta_oracle(nodes, entries, edges, counts)
        outcomes.add(expected)
        assert accepts_delta(nodes, entries, edges, counts, rng=rng) == expected, (
            mutation, case, entries, edges, counts
        )
    # Some mutations (e.g. changing an isolated explicit observation)
    # can be logically consistent. Every family must also exercise an
    # actual contradiction rather than merely testing valid fixtures.
    assert False in outcomes


def test_unknown_intermediate_values_stay_unknown_in_valid_equality_chain():
    nodes = tuple(range(4))
    # Every edge changes the marker, but never changes the target path.
    entries = {(n, "marker.txt"): entry_value(10 + n) for n in nodes}
    entries[(0, "target.py")] = None
    entries[(3, "target.py")] = None
    edges = [(n, n + 1, ("marker.txt",)) for n in range(3)]
    assert delta_oracle(nodes, entries, edges, {})
    assert accepts_delta(nodes, entries, edges, {})
    entries[(3, "target.py")] = entry_value(8)
    assert not delta_oracle(nodes, entries, edges, {})
    assert not accepts_delta(nodes, entries, edges, {})


def test_declared_delta_breaks_equality_constraint_only_for_changed_path():
    nodes = tuple(range(4))
    entries = {(n, "marker.txt"): entry_value(10 + n) for n in nodes}
    entries[(0, "target.py")] = None
    entries[(1, "target.py")] = None
    entries[(2, "target.py")] = entry_value(8, "100755")
    entries[(3, "target.py")] = entry_value(8, "100755")
    edges = [
        (0, 1, ("marker.txt",)),
        (1, 2, ("marker.txt", "target.py")),
        (2, 3, ("marker.txt",)),
    ]
    assert delta_oracle(nodes, entries, edges, {})
    assert accepts_delta(nodes, entries, edges, {})
    entries[(3, "target.py")] = entry_value(8, "100644")
    assert not delta_oracle(nodes, entries, edges, {})
    assert not accepts_delta(nodes, entries, edges, {})


def test_exact_proposal_state_and_denominator_against_plain_tree_model():
    rng = random.Random(47454234921)
    for case in range(100):
        _, _, _, full = sparse_model(rng, tuple(range(4)))
        fork, head, main, candidate = (full[i] for i in range(4))
        actual = audit._delta(*(
            {path: entry_doc(value, "sha1") for path, value in tree.items()}
            for tree in (fork, head, main, candidate)
        ))
        proposed_paths = sorted(p for p in set(fork) | set(head)
                                if fork.get(p) != head.get(p))
        assert [row["path"] for row in actual] == proposed_paths, case
        for row in actual:
            p = row["path"]
            before, proposed = fork.get(p), head.get(p)
            expected_kind = "added" if before is None else (
                "removed" if proposed is None else "changed")
            assert row["change_kind"] == expected_kind
            for name, value in (("fork_entry", before), ("proposed_entry", proposed),
                                ("main_entry", main.get(p)), ("candidate_entry", candidate.get(p))):
                assert row[name] == entry_doc(value, "sha1")
            for side, tree in (("main", main), ("candidate", candidate)):
                seen = tree.get(p)
                expected_state = ("matches_proposal" if seen == proposed else
                                  "matches_fork_base" if seen == before else
                                  "different_from_both")
                assert row[side + "_state"] == expected_state
        for side in ("main", "candidate"):
            counts = audit._counts(actual, side + "_state")
            assert sum(counts.values()) == len(proposed_paths)
            assert set(counts) == set(audit.STATES)
