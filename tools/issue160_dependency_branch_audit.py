"""Audit selected changes from pinned dependency PRs without closing or merging them.

Exact Git object comparisons are not semantic equivalence, test success or
approval to supersede a branch. No candidate code or remote Git is executed.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

if __package__:
    from . import issue160_integration_gate as gate
else:
    import issue160_integration_gate as gate

ROSTER = "issue160-dependency-branch-roster/1"
REPORT = "issue160-dependency-branch-audit/1"
REPOSITORY = "KAVentures/clinical-ai-eval"
MAX_BRANCHES = 128
MAX_REFERENCES = 120_000
STATES = ("matches_proposal", "matches_fork_base", "different_from_both")
FLAGS = ("semantic_equivalence_established", "full_integration_tests_verified",
         "external_review_verified", "supersession_authorized", "merge_authorized",
         "clinical_validation", "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(a, b, message):
    require(gate.canonical(a) == gate.canonical(b), message)


def _text(value, limit):
    require(isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
            and all(32 <= ord(ch) != 127 for ch in value), "bounded single-line text required")
    return value


def _number(value):
    require(type(value) is int and 0 < value <= 2**31 - 1, "invalid PR number")
    return value


def normalize(roster):
    gate.fields(roster, ("schema", "repository", "issue", "candidate_pr", "object_format",
                         "main_commit", "candidate_commit", "scope_note", "branches"))
    require(roster["schema"] == ROSTER and roster["repository"] == REPOSITORY
            and type(roster["issue"]) is int and roster["issue"] == 160, "wrong roster scope")
    fmt = roster["object_format"]
    require(fmt in ("sha1", "sha256"), "unsupported Git object format")
    candidate_pr = _number(roster["candidate_pr"])
    main = gate._oid(roster["main_commit"], fmt)
    candidate = gate._oid(roster["candidate_commit"], fmt)
    branches = roster["branches"]
    require(isinstance(branches, list) and 0 < len(branches) <= MAX_BRANCHES, "invalid branch roster")
    seen, rows = set(), []
    for row in branches:
        gate.fields(row, ("number", "title", "draft", "base_ref", "base_commit", "head_commit"))
        n = _number(row["number"])
        require(n != candidate_pr and n not in seen and type(row["draft"]) is bool,
                "duplicate, candidate or invalid dependency PR")
        seen.add(n)
        rows.append({"number": n, "title": _text(row["title"], 512), "draft": row["draft"],
                     "base_ref": _text(row["base_ref"], 512),
                     "base_commit": gate._oid(row["base_commit"], fmt),
                     "head_commit": gate._oid(row["head_commit"], fmt)})
    return {"schema": ROSTER, "repository": REPOSITORY, "issue": 160, "candidate_pr": candidate_pr,
            "object_format": fmt, "main_commit": main, "candidate_commit": candidate,
            "scope_note": _text(roster["scope_note"], 2000), "branches": sorted(rows, key=lambda x: x["number"])}


def pin_roster(roster):
    return gate.digest(normalize(roster))


def _merge_base(git, base, head):
    """Never choose arbitrarily among multiple merge bases."""
    raw = git._run("merge-base", "--all", git.commit(base), git.commit(head))
    try:
        values = raw.decode("ascii").splitlines()
    except UnicodeError as exc:
        raise gate.GateError("invalid merge-base output") from exc
    require(len(values) == 1, "dependency branch has ambiguous or unavailable merge base")
    result = git.commit(values[0])
    require(git.ancestor(result, base) and git.ancestor(result, head), "invalid merge base ancestry")
    return result


def _state(before, proposed, observed):
    require(before != proposed, "unchanged path is not a proposed change")
    if observed == proposed:
        return "matches_proposal"
    if observed == before:
        return "matches_fork_base"
    return "different_from_both"


def _counts(rows, key):
    counts = Counter(row[key] for row in rows)
    require(set(counts) <= set(STATES), "unexpected source comparison state")
    return {state: counts[state] for state in STATES}


def _delta(fork, head, main, candidate):
    rows = []
    for path in sorted(set(fork) | set(head)):
        before, proposal = fork.get(path), head.get(path)
        if before == proposal:
            continue
        on_main, on_candidate = main.get(path), candidate.get(path)
        rows.append({"path": path, "fork_entry": before, "proposed_entry": proposal,
                     "main_entry": on_main, "candidate_entry": on_candidate,
                     "change_kind": "added" if before is None else "removed" if proposal is None else "changed",
                     "main_state": _state(before, proposal, on_main),
                     "candidate_state": _state(before, proposal, on_candidate)})
    return rows


def _summarize(branch, fork, changes, git, main, candidate):
    main_counts, candidate_counts = _counts(changes, "main_state"), _counts(changes, "candidate_state")
    count = len(changes)
    head = branch["head_commit"]
    return {**branch, "fork_commit": fork, "fork_is_declared_base": fork == branch["base_commit"],
            "head_is_ancestor_of_main": git.ancestor(head, main),
            "head_is_ancestor_of_candidate": git.ancestor(head, candidate),
            "changed_path_count": count, "main_counts": main_counts, "candidate_counts": candidate_counts,
            "all_proposed_paths_match_main": bool(count) and main_counts["matches_proposal"] == count,
            "all_proposed_paths_match_candidate": bool(count) and candidate_counts["matches_proposal"] == count,
            "empty_proposal": count == 0, "paths": changes,
            "semantic_review_still_required": True, "supersession_authorized": False}


def _overlap(rows):
    """Detect overlapping proposals, not automatic merge conflicts.

    File/directory proposals can be incompatible even at distinct paths. Only
    proposed existing entries are considered for prefix overlap; deletions
    remain explicitly represented in the exact-path groups.
    """
    paths = defaultdict(list)
    for branch in rows:
        for change in branch["paths"]:
            paths[change["path"]].append({"number": branch["number"], "entry": change["proposed_entry"]})
    shared = []
    for path, refs in sorted(paths.items()):
        if len(refs) > 1:
            shared.append({"path": path, "proposals": refs,
                           "different_proposed_entries": len({gate.canonical(x["entry"]) for x in refs}) > 1})
    prefixes = []
    for path, refs in sorted(paths.items()):
        descendants = [x["number"] for x in refs if x["entry"] is not None]
        if not descendants:
            continue
        parts = path.split("/")
        for index in range(1, len(parts)):
            prefix = "/".join(parts[:index])
            ancestors = [x["number"] for x in paths.get(prefix, []) if x["entry"] is not None]
            if any(a != b for a in ancestors for b in descendants):
                prefixes.append({"prefix": prefix, "descendant": path,
                                 "prefix_proposing_prs": ancestors, "descendant_proposing_prs": descendants})
                require(len(prefixes) <= MAX_REFERENCES, "prefix overlap limit exceeded")
    return shared, prefixes


def capture(repository, roster, roster_pin):
    frozen = normalize(roster)
    same(gate.digest(frozen), gate._digest(roster_pin), "independent roster pin differs")
    git = gate.Git(repository)
    require(git.object_format == frozen["object_format"], "repository object format differs")
    main, candidate = (git.commit(frozen[key]) for key in ("main_commit", "candidate_commit"))
    require(git.ancestor(main, candidate), "candidate must descend from pinned main")
    # Cache only the two common large trees. Each branch's fork and head
    # are read sequentially to bound the number of retained full trees.
    main_tree, candidate_tree = git.tree(main), git.tree(candidate)
    rows, reference_count = [], 0
    for branch in frozen["branches"]:
        base, head = (git.commit(branch[key]) for key in ("base_commit", "head_commit"))
        fork = _merge_base(git, base, head)
        fork_tree, head_tree = git.tree(fork), git.tree(head)
        changes = _delta(fork_tree, head_tree, main_tree, candidate_tree)
        reference_count += len(changes)
        require(reference_count <= MAX_REFERENCES, "branch source reference limit exceeded")
        row = _summarize(branch, fork, changes, git, main, candidate)
        row.update(fork_tree_sha256=gate._tree_digest(fork_tree), head_tree_sha256=gate._tree_digest(head_tree))
        rows.append(row)
    return _report(frozen, roster_pin, main_tree, candidate_tree, rows)


def _report(frozen, roster_pin, main_tree, candidate_tree, rows):
    """Seal the canonical audit from native tree observations.

    Internal callers must obtain rows through exact Git reads and the
    canonical delta/summarizer; this is not a public metadata-only verifier.
    Sharing this projection preserves the existing receipt schema.
    """
    same([row["number"] for row in rows], [row["number"] for row in frozen["branches"]],
         "dependency branch report roster differs")
    reference_count = sum(row["changed_path_count"] for row in rows)
    require(reference_count <= MAX_REFERENCES, "branch source reference limit exceeded")
    shared, prefix = _overlap(rows)
    result = gate.seal(REPORT, {"issue": 160, "repository": REPOSITORY, "roster_sha256": roster_pin,
        "candidate_pr": frozen["candidate_pr"], "main_commit": frozen["main_commit"], "candidate_commit": frozen["candidate_commit"],
        "main_tree_sha256": gate._tree_digest(main_tree), "candidate_tree_sha256": gate._tree_digest(candidate_tree),
        "scope_note": frozen["scope_note"], "branch_count": len(rows), "source_reference_count": reference_count,
        "branches": rows, "shared_proposal_paths": shared, "file_directory_proposal_overlaps": prefix,
        "branches_with_all_proposed_paths_matching_candidate": sum(x["all_proposed_paths_match_candidate"] for x in rows),
        "branches_with_all_proposed_paths_matching_main": sum(x["all_proposed_paths_match_main"] for x in rows),
        "branches_with_empty_proposal": sum(x["empty_proposal"] for x in rows),
        "live_pr_roster_verified": False, "candidate_code_executed": False,
        **{flag: False for flag in FLAGS}})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "dependency branch report exceeds limit")
    return result


ROSTER_FIELDS = ("number", "title", "draft", "base_ref", "base_commit", "head_commit")
AUDIT_FIELDS = (
    "issue", "repository", "roster_sha256", "candidate_pr", "main_commit",
    "candidate_commit", "main_tree_sha256", "candidate_tree_sha256", "scope_note",
    "branch_count", "source_reference_count", "branches", "shared_proposal_paths",
    "file_directory_proposal_overlaps", "branches_with_all_proposed_paths_matching_candidate",
    "branches_with_all_proposed_paths_matching_main", "branches_with_empty_proposal",
    "live_pr_roster_verified", "candidate_code_executed", *FLAGS,
)
BRANCH_FIELDS = (
    *ROSTER_FIELDS, "fork_commit", "fork_is_declared_base", "head_is_ancestor_of_main",
    "head_is_ancestor_of_candidate", "changed_path_count", "main_counts", "candidate_counts",
    "all_proposed_paths_match_main", "all_proposed_paths_match_candidate", "empty_proposal",
    "paths", "semantic_review_still_required", "supersession_authorized",
    "fork_tree_sha256", "head_tree_sha256",
)
PATH_FIELDS = ("path", "fork_entry", "proposed_entry", "main_entry", "candidate_entry",
               "change_kind", "main_state", "candidate_state")


def retained_roster(payload, object_format):
    """Reconstruct the declared scope, not the actual provider PR roster."""
    return normalize({
        "schema": ROSTER, "repository": payload["repository"], "issue": payload["issue"],
        "candidate_pr": payload["candidate_pr"], "object_format": object_format,
        "main_commit": payload["main_commit"], "candidate_commit": payload["candidate_commit"],
        "scope_note": payload["scope_note"],
        "branches": [{key: row[key] for key in ROSTER_FIELDS} for row in payload["branches"]],
    })


MAX_RETAINED_COMMITS = 8 * MAX_BRANCHES + 8
MAX_DELTA_REFERENCES = 4 * MAX_REFERENCES
MAX_DELTA_COMPARISONS = 16 * MAX_REFERENCES
MAX_DELTA_CHAIN_STEPS = 64 * MAX_REFERENCES


class RetainedAncestry:
    """Check implications of retained assertions, not native Git ancestry.

    Unknown relations stay unknown. Positive observations form a DAG,
    and negatives must agree with the transitive closure of that DAG.
    """
    def __init__(self, object_format, *, maximum=MAX_RETAINED_COMMITS):
        self.object_format = object_format
        require(type(maximum) is int and 0 < maximum <= MAX_RETAINED_COMMITS,
                "invalid retained ancestry node limit")
        self.maximum = maximum
        self.nodes = set()
        self.positive = defaultdict(set)
        self.negative = set()
        self.merge_bases = {}

    def _node(self, value):
        oid = gate._oid(value, self.object_format)
        if oid not in self.nodes:
            require(len(self.nodes) < self.maximum, "retained ancestry node budget exceeded")
            self.nodes.add(oid)
        return oid

    def assertion(self, ancestor, descendant, observed):
        ancestor, descendant = self._node(ancestor), self._node(descendant)
        require(type(observed) is bool, "retained ancestry assertion must be Boolean")
        if ancestor == descendant:
            require(observed, "retained commit is not its own ancestor")
        elif observed:
            require((ancestor, descendant) not in self.negative,
                    "contradictory retained ancestry assertions")
            self.positive[ancestor].add(descendant)
        else:
            require(descendant not in self.positive.get(ancestor, ()),
                    "contradictory retained ancestry assertions")
            self.negative.add((ancestor, descendant))

    def relation(self, before, after, relation):
        require(relation in ("identical", "forward", "rewound", "diverged"),
                "invalid retained ancestry relation")
        same(relation == "identical", before == after, "retained ancestry relation equality differs")
        self.assertion(before, after, relation in ("identical", "forward"))
        self.assertion(after, before, relation in ("identical", "rewound"))

    def merge_base(self, base, head, fork):
        key = tuple(sorted((gate._oid(base, self.object_format), gate._oid(head, self.object_format))))
        fork = gate._oid(fork, self.object_format)
        require(key not in self.merge_bases or self.merge_bases[key] == fork,
                "same retained commit pair has contradictory unique merge bases")
        self.assertion(fork, base, True)
        self.assertion(fork, head, True)
        self.merge_bases[key] = fork

    def finish(self):
        ordered = sorted(self.nodes)
        index = {oid: i for i, oid in enumerate(ordered)}
        indegree = {oid: 0 for oid in ordered}
        for destinations in self.positive.values():
            for oid in destinations:
                indegree[oid] += 1
        ready = [oid for oid in ordered if indegree[oid] == 0]
        topology = []
        while ready:
            oid = ready.pop()
            topology.append(oid)
            for dst in sorted(self.positive.get(oid, ())):
                indegree[dst] -= 1
                if indegree[dst] == 0:
                    ready.append(dst)
        require(len(topology) == len(ordered), "retained ancestry contains a directed cycle")
        # A bounded bitset per node avoids repeated graph walks.
        reachable = {}
        for oid in reversed(topology):
            mask = 1 << index[oid]
            for dst in self.positive.get(oid, ()):
                mask |= reachable[dst]
            reachable[oid] = mask

        def reaches(a, b):
            return bool(reachable[a] & (1 << index[b]))

        for a, b in self.negative:
            require(not reaches(a, b), "retained negative ancestry contradicts a positive path")
        for (base, head), fork in self.merge_bases.items():
            require(not reaches(base, head) or fork == base,
                    "retained merge base contradicts known base ancestry")
            require(not reaches(head, base) or fork == head,
                    "retained merge base contradicts known head ancestry")
            for other in ordered:
                if other != fork and reaches(fork, other):
                    require(not (reaches(other, base) and reaches(other, head)),
                            "retained merge base has a known better common ancestor")


class RetainedEntries:
    """Check consistency of partial observations of immutable Git trees.

    Only entries explicitly present in retained path rows are recorded.
    Missing observations are never inferred to mean missing files.
    The tree digests and ancestry claims still require native replay.
    """
    def __init__(self, object_format, *, maximum=4 * MAX_REFERENCES):
        require(object_format in ("sha1", "sha256"), "unsupported Git object format")
        self.object_format = object_format
        self.maximum = maximum
        self.digests = {}
        self.entries = {}
        self.path_counts = {}
        self.count = 0
        self.ancestry = RetainedAncestry(object_format)
        self.deltas = {}
        self.delta_references = 0

    def tree(self, commit, digest, path_count=None):
        commit = gate._oid(commit, self.object_format)
        digest = gate._digest(digest)
        if commit in self.digests:
            same(self.digests[commit], digest, "same retained commit has different tree commitments")
        else:
            self.digests[commit] = digest
        if path_count is not None:
            require(type(path_count) is int and 0 <= path_count <= gate.MAX_PATHS,
                    "invalid retained tree path count")
            if digest in self.path_counts:
                same(self.path_counts[digest], path_count, "same retained tree has different path counts")
            else:
                self.path_counts[digest] = path_count

    def entry(self, commit, path, value):
        require(commit in self.digests, "retained entry has no tree commitment")
        path = gate._path(path)
        entry = gate._entry(value, self.object_format)
        # Index by tree commitment as well as by commit: distinct commits
        # can retain identical trees. Equality of commitments implies equal
        # observed entries, not proof that either commitment is genuine.
        tree = self.digests[commit]
        known = self.entries.setdefault(tree, {})
        if path in known:
            same(known[path], entry, "same retained tree/path has contradictory entries")
        else:
            require(self.count < self.maximum, "retained source observation budget exceeded")
            self.count += 1
            known[path] = entry

    def delta(self, before, after, paths):
        """Check a claimed complete delta against retained observations only."""
        require(before in self.digests and after in self.digests, "retained delta lacks tree commitment")
        a, b = self.digests[before], self.digests[after]
        names = [gate._path(path) for path in paths]
        require(len(names) <= MAX_REFERENCES and names == sorted(set(names)),
                "invalid retained delta path roster")
        require(bool(names) == (a != b), "retained delta/tree digest equality differs")
        left, right = self.entries.get(a, {}), self.entries.get(b, {})
        for path in names:
            require(path in left and path in right and left[path] != right[path],
                    "retained delta path lacks distinct endpoint entries")
        key = tuple(sorted((a, b)))
        roster = frozenset(names)
        if key in self.deltas:
            require(self.deltas[key] == roster, "same retained tree pair has contradictory delta rosters")
        else:
            require(self.delta_references + len(roster) <= MAX_DELTA_REFERENCES,
                    "retained delta reference budget exceeded")
            self.delta_references += len(roster)
            self.deltas[key] = roster

    def _finish_deltas(self):
        comparisons = 0
        for (a, b), paths in self.deltas.items():
            left, right = self.entries.get(a, {}), self.entries.get(b, {})
            if a in self.path_counts and b in self.path_counts:
                balance = sum((right[path] is not None) - (left[path] is not None) for path in paths)
                same(self.path_counts[b] - self.path_counts[a], balance,
                     "retained delta does not reconcile endpoint path counts")
            small, large = (left, right) if len(left) <= len(right) else (right, left)
            comparisons += len(small)
            require(comparisons <= MAX_DELTA_COMPARISONS, "retained delta comparison budget exceeded")
            for path, entry in small.items():
                if path in large and entry != large[path]:
                    require(path in paths, "known changed tree entry omitted from retained delta")

    def _finish_delta_chains(self):
        """Check equality implications of the claimed complete delta rosters.

        A path not in a complete delta is claimed equal at both endpoint
        trees. If that path is unchanged along a chain, contradictory
        explicit observations at its endpoints cannot both be true.
        No absent or present value is synthesized for unobserved paths.
        Each connected component is checked separately, and the total
        work is bounded. An exhausted budget is an unavailable check,
        not evidence of consistency.
        """
        adjacency = defaultdict(dict)
        for (a, b), paths in self.deltas.items():
            if a != b:
                adjacency[a][b] = paths
                adjacency[b][a] = paths
        unseen = set(adjacency)
        steps = 0

        def charge(count):
            nonlocal steps
            steps += count
            require(steps <= MAX_DELTA_CHAIN_STEPS, "retained delta chain comparison budget exceeded")

        while unseen:
            first = min(unseen)
            queue = [first]
            component = {first}
            unseen.remove(first)
            while queue:
                current = queue.pop()
                for neighbor in adjacency[current]:
                    charge(1)
                    if neighbor not in component:
                        component.add(neighbor)
                        unseen.remove(neighbor)
                        queue.append(neighbor)
            # Direct comparisons already covered two-tree components.
            if len(component) <= 2:
                continue
            by_path = defaultdict(dict)
            for tree in sorted(component):
                for path, entry in self.entries.get(tree, {}).items():
                    charge(1)
                    by_path[path][tree] = entry
            for path, explicit in sorted(by_path.items()):
                if len(explicit) <= 1:
                    continue
                values = {gate.canonical(value) for value in explicit.values()}
                if len(values) <= 1:
                    # Equality components cannot contradict a common
                    # explicit value even when the path is changed.
                    continue
                pending = set(explicit)
                visited = set()
                while pending:
                    start = min(pending)
                    queue = [start]
                    visited.add(start)
                    expected = explicit[start]
                    pending.remove(start)
                    while queue:
                        current = queue.pop()
                        for neighbor, changes in adjacency[current].items():
                            charge(1)
                            if path in changes or neighbor in visited:
                                continue
                            visited.add(neighbor)
                            queue.append(neighbor)
                            if neighbor in explicit:
                                same(explicit[neighbor], expected,
                                     "retained unchanged delta chain contradicts explicit tree entries")
                                pending.discard(neighbor)

    def finish(self):
        self.ancestry.finish()
        for digest, entries in self.entries.items():
            present = {path for path, entry in entries.items() if entry is not None}
            require(len(present) <= self.path_counts.get(digest, gate.MAX_PATHS),
                    "retained tree present path budget exceeded")
            require(not any(gate._paths(present)), "retained tree contains file/directory collision")
        self._finish_deltas()
        self._finish_delta_chains()


def _retained_branch(row, payload, object_format, observed):
    gate.fields(row, BRANCH_FIELDS)
    fmt = object_format
    fork = gate._oid(row["fork_commit"], fmt)
    head = gate._oid(row["head_commit"], fmt)
    base = gate._oid(row["base_commit"], fmt)
    main, candidate = payload["main_commit"], payload["candidate_commit"]
    observed.tree(fork, row["fork_tree_sha256"])
    observed.tree(head, row["head_tree_sha256"])
    same(row["fork_is_declared_base"], fork == base, "retained fork/base equality differs")
    for key in ("head_is_ancestor_of_main", "head_is_ancestor_of_candidate"):
        require(type(row[key]) is bool, "retained ancestry observation must be Boolean")
    # Identity implications can be checked without invoking Git. Positive
    # claims about different commit IDs are not independently verified.
    require(head != main or row["head_is_ancestor_of_main"],
            "identical main/head cannot lack ancestry")
    require(head != candidate or row["head_is_ancestor_of_candidate"],
            "identical candidate/head cannot lack ancestry")
    require(not row["head_is_ancestor_of_main"] or row["head_is_ancestor_of_candidate"],
            "retained main ancestor absent from descendant candidate")
    observed.ancestry.merge_base(base, head, fork)
    observed.ancestry.assertion(head, main, row["head_is_ancestor_of_main"])
    observed.ancestry.assertion(head, candidate, row["head_is_ancestor_of_candidate"])
    require(row["semantic_review_still_required"] is True and row["supersession_authorized"] is False,
            "retained branch claims review authority")
    paths = row["paths"]
    require(isinstance(paths, list) and len(paths) <= MAX_REFERENCES, "invalid retained path roster")
    same(row["changed_path_count"], len(paths), "retained changed path denominator differs")
    require(fork != head or not paths, "identical fork/head cannot have changed paths")
    require(row["fork_tree_sha256"] != row["head_tree_sha256"] or not paths,
            "identical retained fork/head tree cannot have changed paths")
    names = []
    for path in paths:
        gate.fields(path, PATH_FIELDS)
        name = gate._path(path["path"])
        names.append(name)
        for commit, key in ((fork, "fork_entry"), (head, "proposed_entry"),
                            (main, "main_entry"), (candidate, "candidate_entry")):
            observed.entry(commit, name, path[key])
        before, proposal = path["fork_entry"], path["proposed_entry"]
        require(before != proposal, "retained unchanged path is not a proposal")
        kind = "added" if before is None else "removed" if proposal is None else "changed"
        same(path["change_kind"], kind, "retained proposal change kind differs")
        same(path["main_state"], _state(before, proposal, path["main_entry"]),
             "retained main source state differs")
        same(path["candidate_state"], _state(before, proposal, path["candidate_entry"]),
             "retained candidate source state differs")
    same(names, sorted(set(names)), "retained source path order or identity differs")
    observed.delta(fork, head, names)
    for side in ("main", "candidate"):
        counts = _counts(paths, side + "_state")
        same(row[side + "_counts"], counts, "retained source state denominator differs")
        same(row["all_proposed_paths_match_" + side], bool(paths) and counts["matches_proposal"] == len(paths),
             "retained whole proposal observation differs")
    same(row["empty_proposal"], not paths, "retained empty proposal observation differs")


def validate_retained(value, pin, object_format, *, observed=None):
    """Reconcile a retained source audit without pretending to replay Git.

    Returns the checked payload. If a shared partial-entry index is
    supplied, the caller must finish it after all relevant receipts.
    Neither the complete tree contents nor ancestry can be authenticated
    from this compact receipt. Native verify remains mandatory.
    """
    p = gate.open_envelope(value, REPORT, pin)
    gate.fields(p, AUDIT_FIELDS)
    rows = p["branches"]
    require(isinstance(rows, list) and 0 < len(rows) <= MAX_BRANCHES, "invalid retained branch roster")
    roster = retained_roster(p, object_format)
    same(p["roster_sha256"], pin_roster(roster), "retained source audit roster commitment differs")
    same([row["number"] for row in rows], [row["number"] for row in roster["branches"]],
         "retained source branch order differs")
    same(p["branch_count"], len(rows), "retained source branch denominator differs")
    require(p["live_pr_roster_verified"] is False and p["candidate_code_executed"] is False
            and all(p[key] is False for key in FLAGS), "retained source audit claims authority")
    local = observed is None
    if local:
        observed = RetainedEntries(object_format)
    else:
        same(observed.object_format, object_format, "retained source object format differs")
    observed.tree(p["main_commit"], p["main_tree_sha256"])
    observed.tree(p["candidate_commit"], p["candidate_tree_sha256"])
    observed.ancestry.assertion(p["main_commit"], p["candidate_commit"], True)
    total = 0
    for row in rows:
        _retained_branch(row, p, object_format, observed)
        total += len(row["paths"])
        require(total <= MAX_REFERENCES, "retained source reference budget exceeded")
    same(p["source_reference_count"], total, "retained source reference denominator differs")
    for key, field in (
        ("branches_with_all_proposed_paths_matching_candidate", "all_proposed_paths_match_candidate"),
        ("branches_with_all_proposed_paths_matching_main", "all_proposed_paths_match_main"),
        ("branches_with_empty_proposal", "empty_proposal"),
    ):
        same(p[key], sum(row[field] for row in rows), "retained source branch count differs")
    shared, prefix = _overlap(rows)
    same(p["shared_proposal_paths"], shared, "retained shared proposal roster differs")
    same(p["file_directory_proposal_overlaps"], prefix, "retained prefix proposal roster differs")
    if local:
        observed.finish()
    return p


def verify(report, report_pin, repository, roster, roster_pin):
    gate.open_envelope(report, REPORT, report_pin)
    result = capture(repository, roster, roster_pin)
    same(report, result, "dependency branch audit differs from pinned replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("pin-roster")
    p.add_argument("--roster", required=True)
    for action in ("capture", "verify"):
        p = commands.add_parser(action)
        for field in ("repository", "roster", "roster-sha256", "output"):
            p.add_argument("--" + field, required=True)
        if action == "verify":
            p.add_argument("--report", required=True)
            p.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        roster = gate.read_json(args.roster)
        if args.action == "pin-roster":
            print(pin_roster(roster))
            return 0
        root = Path(args.repository).resolve(strict=True)
        output = Path(args.output).resolve()
        require(output != root and root not in output.parents, "write outside reviewed repository")
        inputs = (args.repository, roster, args.roster_sha256)
        result = (verify(gate.read_json(args.report), args.report_sha256, *inputs)
                  if args.action == "verify" else capture(*inputs))
        gate.write_json(args.output, result)
        print(result["sha256"])
        return 0  # Receipt generation/replay only, even when branches differ.
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Dependency branch evidence unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
