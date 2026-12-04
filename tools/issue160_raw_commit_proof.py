"""Verify original raw Git commit object bytes and bounded ancestry proofs.

GitHub's parsed JSON commit metadata is not the original commit object.
This verifier deliberately requires raw commit bytes, including any
signature headers. A hash-valid object does not authenticate its author.
Positive ancestry requires an actual chain of supplied objects; negative
ancestry and unique merge-base results require complete reachable
history. Unknown parents are never treated as roots.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
import hashlib
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-raw-commit-proof-plan/1"
REPORT = "issue160-raw-commit-proof/1"
MAX_COMMITS = 10000
MAX_COMMIT_BYTES = 256 * 1024
MAX_BYTES = 64 * 1024 * 1024
MAX_PARENTS = 128
MAX_QUERIES = 256
MAX_TRAVERSAL = 5_000_000
FLAGS = (
    "commit_authors_authenticated", "commit_signatures_verified", "provider_origin_authenticated",
    "all_referenced_trees_replayed", "all_blob_contents_verified", "native_source_audit_replayed",
    "semantic_source_preservation_established", "independent_review_completed",
    "merge_authorized", "deployment_authorized", "clinical_qualification_established",
)
LIMITATIONS = (
    "Raw Git commit bodies are rehashed using the original object serialization.",
    "Commit author and signature headers are not authenticated by an object hash.",
    "A positive ancestry path is supported by original supplied parent links.",
    "Negative ancestry and unique merge bases require all reachable parent objects for the queried scope.",
    "Incomplete ancestry remains unknown; missing parents are not roots.",
    "Commit tree identities are commitments, not independent reconstruction of those trees or blob contents.",
    "Native Git source audit, independent review and clinical qualification remain separate.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _oid(value):
    return gate._oid(value, "sha1")


def _commit_oid(raw):
    return hashlib.sha1(("commit %d\0" % len(raw)).encode("ascii") + raw, usedforsecurity=False).hexdigest()


def parse_commit(raw, oid):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_COMMIT_BYTES,
                 "bounded original raw commit body required")
    same(_commit_oid(raw), _oid(oid), "raw commit object hash differs")
    head, sep, _ = raw.partition(b"\n\n")
    gate.require(bool(sep) and b"\0" not in head and b"\r" not in head,
                 "unsupported raw commit header")
    lines = head.split(b"\n")
    gate.require(lines and lines[0].startswith(b"tree "), "raw commit lacks initial tree header")

    def header_oid(line, label):
        try:
            return _oid(line[len(label):].decode("ascii"))
        except UnicodeError as exc:
            raise gate.GateError("invalid commit header object ID") from exc

    tree = header_oid(lines[0], b"tree ")
    parents = []
    pos = 1
    while pos < len(lines) and lines[pos].startswith(b"parent "):
        parents.append(header_oid(lines[pos], b"parent "))
        gate.require(len(parents) <= MAX_PARENTS, "raw commit parent roster exceeds limit")
        pos += 1
    gate.require(len(set(parents)) == len(parents) and oid not in parents, "duplicate or self parent")
    # Remaining opaque headers may include multiline gpg signatures.
    # Never interpret a continuation as a second tree or parent header.
    prior = False
    author = committer = 0
    for line in lines[pos:]:
        if line.startswith(b" "):
            gate.require(prior, "orphan continuation in commit header")
            continue
        key, space, value = line.partition(b" ")
        gate.require(bool(space) and bool(value) and bool(key) and
                     all(33 <= c <= 126 for c in key), "invalid raw commit header field")
        gate.require(key not in (b"tree", b"parent"), "duplicate or out-of-order commit tree or parent")
        author += key == b"author"
        committer += key == b"committer"
        prior = True
    gate.require(author == 1 and committer == 1, "raw commit requires one author and committer")
    return {"commit_oid": oid, "root_tree_oid": tree, "ordered_parent_oids": parents,
            "size_bytes": len(raw), "raw_body_sha256": hashlib.sha256(raw).hexdigest()}


def _queries(value):
    gate.require(isinstance(value, list) and 1 <= len(value) <= MAX_QUERIES, "bounded commit query roster required")
    rows, seen = [], set()
    for row in value:
        gate.fields(row, ("kind", "left", "right"))
        kind = row["kind"]
        gate.require(kind in ("ancestor", "merge_base"), "unsupported commit proof query")
        left, right = _oid(row["left"]), _oid(row["right"])
        key = (kind, left, right)
        gate.require(key not in seen, "duplicate commit proof query")
        seen.add(key)
        rows.append({"kind": kind, "left": left, "right": right})
    return rows


def freeze(commits, queries):
    gate.require(isinstance(commits, list) and 1 <= len(commits) <= MAX_COMMITS,
                 "bounded independently retained commit roster required")
    rows, seen = [], set()
    for row in commits:
        gate.fields(row, ("commit_oid", "raw_body_sha256"))
        oid = _oid(row["commit_oid"])
        gate.require(oid not in seen, "duplicate raw commit commitment")
        seen.add(oid)
        rows.append({"commit_oid": oid, "raw_body_sha256": gate._digest(row["raw_body_sha256"])})
    queries = _queries(queries)
    gate.require(all(row["left"] in seen and row["right"] in seen for row in queries),
                 "every query endpoint must have a frozen raw commit commitment")
    return gate.seal(PLAN, {"commit_commitments": sorted(rows, key=lambda row: row["commit_oid"]),
                            "queries": queries, "private_custody_required": True,
                            **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("commit_commitments", "queries", "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["commit_commitments"], p["queries"]), "raw commit proof plan differs")
    return p


class Graph:
    def __init__(self, rows):
        self.parents = {row["commit_oid"]: row["ordered_parent_oids"] for row in rows}
        self.cost = 0
        self.cache = {}
        # Check the supplied subgraph is acyclic without following missing
        # objects. A hash collision is not presumed impossible by this check.
        indegree = {oid: 0 for oid in self.parents}
        children = defaultdict(list)
        for oid, parents in self.parents.items():
            for parent in parents:
                if parent in indegree:
                    indegree[oid] += 1
                    children[parent].append(oid)
        ready = deque(sorted(oid for oid, n in indegree.items() if not n))
        count = 0
        while ready:
            oid = ready.popleft()
            count += 1
            for child in children[oid]:
                indegree[child] -= 1
                if not indegree[child]:
                    ready.append(child)
        gate.require(count == len(self.parents), "cycle in retained commit parent graph")

    def _charge(self, n=1):
        self.cost += n
        gate.require(self.cost <= MAX_TRAVERSAL, "commit graph traversal budget exceeded")

    def reachable(self, start):
        if start in self.cache:
            return self.cache[start]
        gate.require(start in self.parents, "query endpoint object missing")
        seen, missing, predecessor = {start}, set(), {}
        queue = deque([start])
        while queue:
            oid = queue.popleft()
            self._charge()
            for parent in self.parents[oid]:
                self._charge()
                if parent not in self.parents:
                    missing.add(parent)
                    continue
                if parent not in seen:
                    seen.add(parent)
                    predecessor[parent] = oid
                    queue.append(parent)
        # Cache only queried endpoint closures and charge their storage
        # against the same traversal budget.
        self._charge(len(seen) + len(missing))
        result = seen, missing, predecessor
        self.cache[start] = result
        return result

    def _chain(self, ancestor, descendant, previous):
        result = [ancestor]
        while result[-1] != descendant:
            self._charge()
            result.append(previous[result[-1]])
        return list(reversed(result))

    def query(self, row):
        left, right = row["left"], row["right"]
        b, missing_b, prev = self.reachable(right)
        if row["kind"] == "ancestor":
            positive = left in b
            return {**row, "state": "ancestor_proven" if positive else
                    "not_ancestor_proven" if not missing_b else "unknown_incomplete_history",
                    "ancestor": True if positive else None if missing_b else False,
                    "verified_descendant_to_ancestor_path": self._chain(left, right, prev) if positive else None,
                    "right_history_complete": not missing_b, "right_missing_parent_count": len(missing_b),
                    "right_missing_parent_oids": sorted(missing_b)}
        a, missing_a, _ = self.reachable(left)
        if missing_a or missing_b:
            state, bases = "unknown_incomplete_history", None
        else:
            common = a & b
            # Every common ancestor having a common child is nonmaximal.
            # All vertices on a path between common ancestors are common,
            # so this finds *all* maximal common ancestors, not a heuristic.
            nonmaximal = set()
            for oid in common:
                self._charge()
                for parent in self.parents[oid]:
                    self._charge()
                    if parent in common:
                        nonmaximal.add(parent)
            bases = sorted(common - nonmaximal)
            state = "unique_merge_base_proven" if len(bases) == 1 else (
                "multiple_merge_bases_proven" if bases else "no_common_ancestor_proven")
        return {**row, "state": state, "merge_base_oids": bases,
                "left_history_complete": not missing_a, "right_history_complete": not missing_b,
                "left_missing_parent_oids": sorted(missing_a), "right_missing_parent_oids": sorted(missing_b)}


def capture(plan, plan_pin, objects, *, authorized=False):
    gate.require(authorized is True, "explicit private raw commit proof authorization required")
    p = check_plan(plan, plan_pin)
    commitments = {row["commit_oid"]: row["raw_body_sha256"] for row in p["commit_commitments"]}
    gate.require(isinstance(objects, dict), "original commit bytes keyed by object ID required")
    same(sorted(objects), sorted(commitments), "exact raw commit object roster required")
    rows, total = [], 0
    for oid in sorted(commitments):
        raw = objects[oid]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_COMMIT_BYTES,
                     "bounded original raw commit body required")
        total += len(raw)
        gate.require(total <= MAX_BYTES, "aggregate raw commit byte budget exceeded")
        row = parse_commit(raw, oid)
        same(row["raw_body_sha256"], commitments[oid], "independently retained raw commit body digest differs")
        rows.append(row)
    graph = Graph(rows)
    queries, output_bytes = [], 0
    for row in p["queries"]:
        result = graph.query(row)
        output_bytes += len(gate.canonical(result))
        gate.require(output_bytes <= gate.MAX_DOC_BYTES, "raw commit query output budget exceeded")
        queries.append(result)
    missing = sorted({parent for row in rows for parent in row["ordered_parent_oids"] if parent not in commitments})
    result = gate.seal(REPORT, {"plan_sha256": plan_pin, "commit_count": len(rows),
                                "aggregate_commit_bytes": total, "commits": rows,
                                "missing_parent_count": len(missing), "missing_parent_oids": missing,
                                "all_supplied_commit_hashes_reproduced": True,
                                "all_supplied_parent_histories_complete": not missing,
                                "queries": queries, "query_count": len(queries),
                                "private_custody_required": True, "independent_review_required": True,
                                "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
                                "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "raw commit proof exceeds output budget")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private raw commit proof authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "raw commit proof does not reproduce")
    return result


def _read_objects(directory, p):
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private raw commit directory required")
    oids = [row["commit_oid"] for row in p["commit_commitments"]]
    names = [oid + ".commit" for oid in oids]
    found = []
    for path in root.iterdir():
        gate.require(len(found) < len(names), "raw commit directory contains extra members")
        found.append(path.name)
    same(sorted(found), names, "raw commit directory roster differs")
    result, total = {}, 0
    for oid in oids:
        raw = bundle._read_regular(root / (oid + ".commit"), min(MAX_COMMIT_BYTES, MAX_BYTES - total))
        total += len(raw)
        gate.require(total <= MAX_BYTES, "aggregate raw commit byte budget exceeded")
        result[oid] = raw
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("commitments", "queries", "plan", "plan-sha256", "objects", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private raw commit proof authorization required")
        locations = (args.commitments, args.queries, args.plan, args.objects, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        if args.action == "freeze":
            gate.require(all(locations[:2]) and all(x is None for x in
                         (*locations[2:], args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained raw commit and query commitments")
            value = freeze(gate.read_json(args.commitments), gate.read_json(args.queries))
        else:
            gate.require(all(x is None for x in locations[:2]) and args.plan and args.plan_sha256 and args.objects,
                         "capture and verify require exact raw commit proof plan and original bodies")
            plan = gate.read_json(args.plan)
            p = check_plan(plan, args.plan_sha256)
            inputs = (plan, args.plan_sha256, _read_objects(args.objects, p))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                value = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained raw commit proof pin required")
                value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private raw commit proof refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
