"""Offline reconciliation of a frozen issue-160 roster with retained GitHub exports.

The native dependency audit compares exact local Git objects. This companion
checks whether independently retained provider metadata agrees with the
declared source scope. It cannot authenticate the API, prove an exhaustive
provider listing, establish semantic equivalence, or perform GitHub writes.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate

PLAN = "issue160-provider-roster-plan/1"
EXPORT = "issue160-provider-roster-export/1"
REPORT = "issue160-provider-roster-observation/1"
MAX_PAGES = 20
PAGE_SIZE = 100
MAX_OPEN = 1000
MAX_DETAILS = 2 * MAX_OPEN + audit.MAX_BRANCHES + 1
MAX_REF = 512
FLAGS = tuple(sorted(set(audit.FLAGS) | {
    "provider_exports_authenticated",
    "live_pr_roster_verified",
    "provider_listing_completeness_established",
    "independent_review_completed",
    "candidate_code_executed",
    "requirements_closed",
}))
LIMITATIONS = (
    "Input is an independently retained offline export, not live API access.",
    "Two matching listings reduce observed collection inconsistency but cannot prove atomicity or completeness.",
    "A closed or merged PR is not evidence that its proposed changes were preserved.",
    "A refreshed roster is a developer proposal requiring independent review before source replay.",
    "No GitHub changes, semantic review, clinical validation, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _repo(value):
    gate.require(isinstance(value, dict), "repository metadata required")
    name = ci._repo(value.get("full_name"))
    return {"id": ci._id(value.get("id")), "full_name": name}


def _same_repo(observed, expected):
    return observed["id"] == expected["id"] and observed["full_name"].casefold() == expected["full_name"].casefold()


def _ref(value):
    return audit._text(value, MAX_REF)


def _oid(value):
    return gate._oid(value, "sha1")


def _bool(value):
    gate.require(type(value) is bool, "boolean metadata required")
    return value


def _number(value):
    return audit._number(value)


def _object(value):
    gate.require(isinstance(value, dict), "provider object required")
    return value


def _optional_oid(value):
    return None if value is None else _oid(value)


def _scope(roster, roster_pin, identity):
    normalized = audit.normalize(roster)
    same(audit.pin_roster(normalized), gate._digest(roster_pin), "independent source roster pin differs")
    i = ci._identity_fields(identity)
    gate.require(normalized["object_format"] == "sha1", "provider reconciliation requires SHA-1")
    same(normalized["repository"].casefold(), i["repository"].casefold(), "CI and source repository differ")
    same(normalized["candidate_pr"], i["pr_number"], "CI and source candidate differ")
    same(normalized["main_commit"], i["base_sha"], "CI and source main differ")
    gate.require(normalized["candidate_commit"] in (i["head_sha"], i["checkout_sha"]),
                 "source candidate differs from CI head and checkout")
    return normalized, i


def freeze(roster, roster_pin, identity):
    """Bind the existing source roster to the exact CI merge identity."""
    _, i = _scope(roster, roster_pin, identity)
    return gate.seal(PLAN, {"roster_sha256": roster_pin, "identity": i})


def check_plan(plan, plan_pin, roster, roster_pin):
    p = gate.open_envelope(plan, PLAN, plan_pin)
    gate.fields(p, ("roster_sha256", "identity"))
    same(p["roster_sha256"], gate._digest(roster_pin), "retained roster pin differs")
    same(plan, freeze(roster, roster_pin, p["identity"]), "provider roster plan differs")
    return p


def _branch(value):
    row = _object(value)
    return {
        "ref": _ref(row.get("ref")),
        "sha": _oid(row.get("sha")),
        "repository": None if row.get("repo") is None else _repo(row["repo"]),
    }


def _row(raw, expected, *, detail=False, open_only=False):
    """Project exact PR identity, not provider labels, status checks or prose."""
    raw = _object(raw)
    state = raw.get("state")
    gate.require(state in ("open", "closed"), "unsupported pull request state")
    gate.require(not open_only or state == "open", "non-open PR in open listing")
    number = _number(raw.get("number"))
    base = _branch(raw.get("base"))
    head = _branch(raw.get("head"))
    gate.require(base["repository"] is not None and _same_repo(base["repository"], expected),
                 "PR base repository differs")
    result = {
        "number": number,
        "id": ci._id(raw.get("id")),
        "state": state,
        "title": audit._text(raw.get("title"), 512),
        "draft": _bool(raw.get("draft")),
        "base": base,
        "head": head,
    }
    if detail:
        merged = _bool(raw.get("merged"))
        gate.require(not merged or state == "closed", "open PR cannot be reported merged")
        merge_commit = _optional_oid(raw.get("merge_commit_sha"))
        gate.require(not merged or merge_commit is not None, "merged PR missing merge commit")
        result.update(merged=merged, merge_commit_sha=merge_commit)
    return result


def _listing_row(detail):
    return {key: detail[key] for key in ("number", "id", "state", "title", "draft", "base", "head")}


def _main(raw):
    raw = _object(raw)
    same(raw.get("ref"), "refs/heads/main", "main ref export differs")
    obj = _object(raw.get("object"))
    same(obj.get("type"), "commit", "main ref does not identify a commit")
    return _oid(obj.get("sha"))


def _pages(pages, expected):
    """Validate a declared full pagination walk, including the terminal page.

    The page envelope documents the exact query used by the exporter. It
    cannot prove that the exporter actually issued those requests. Do not
    substitute GitHub search, which has independent truncation behavior.
    """
    gate.require(isinstance(pages, list) and 1 <= len(pages) <= MAX_PAGES,
                 "bounded pagination walk required")
    rows = {}
    seen_ids = set()
    order = []
    sizes = []
    for index, page in enumerate(pages, 1):
        gate.fields(page, ("page", "per_page", "state", "sort", "direction", "items"))
        same(page["page"], index, "pagination page sequence differs")
        same(page["per_page"], PAGE_SIZE, "fixed provider page size required")
        same(page["state"], "open", "open PR listing required")
        same(page["sort"], "created", "created-order listing required")
        same(page["direction"], "asc", "ascending listing required")
        items = page["items"]
        gate.require(isinstance(items, list) and len(items) <= PAGE_SIZE, "invalid provider page size")
        if index < len(pages):
            gate.require(len(items) == PAGE_SIZE, "nonterminal page is short")
        else:
            gate.require(len(items) < PAGE_SIZE, "missing terminal pagination page")
        sizes.append(len(items))
        for raw in items:
            row = _row(raw, expected, open_only=True)
            n = row["number"]
            gate.require(n not in rows and row["id"] not in seen_ids, "duplicate PR across provider pages")
            rows[n] = row
            seen_ids.add(row["id"])
            order.append(n)
            gate.require(len(rows) <= MAX_OPEN, "provider roster exceeds limit")
    return rows, sizes, order


def _snapshot(value, expected):
    gate.fields(value, ("main_ref", "pages"))
    rows, sizes, order = _pages(value["pages"], expected)
    return {"main_commit": _main(value["main_ref"]), "rows": rows,
            "page_sizes": sizes, "order": order}


def _details(value, expected, expected_numbers):
    gate.require(isinstance(value, list) and len(value) <= MAX_DETAILS, "bounded detail roster required")
    rows, seen = {}, set()
    for raw in value:
        row = _row(raw, expected, detail=True)
        n = row["number"]
        gate.require(n in expected_numbers, "unexpected PR detail outside review scope")
        gate.require(n not in rows and row["id"] not in seen, "duplicate PR detail")
        rows[n] = row
        seen.add(row["id"])
    return rows


def _consistent_ids(*indexes):
    # A provider database ID cannot identify two PR numbers; likewise, a
    # PR number cannot change database ID across listings and detail reads.
    by_number, by_id = {}, {}
    for index in indexes:
        for n, row in index.items():
            ident = row["id"]
            gate.require(n not in by_number or by_number[n] == ident, "PR number changed provider ID")
            gate.require(ident not in by_id or by_id[ident] == n, "provider ID reused across PRs")
            by_number[n] = ident
            by_id[ident] = n


def export_pin(export):
    gate.fields(export, ("schema", "repository", "before", "after", "details"))
    same(export["schema"], EXPORT, "wrong provider export schema")
    _repo(export["repository"])
    gate.require(len(gate.canonical(export)) <= gate.MAX_DOC_BYTES, "provider export exceeds limit")
    return gate.digest(export)


def _frozen_row(row):
    return {
        "number": row["number"],
        "title": row["title"],
        "draft": row["draft"],
        "base_ref": row["base"]["ref"],
        "base_commit": row["base"]["sha"],
        "head_commit": row["head"]["sha"],
    }


def _differences(old, new):
    gate.require(set(old) == set(new), "comparison field roster differs")
    return [key for key in sorted(old) if gate.canonical(old[key]) != gate.canonical(new[key])]


def _listing_changes(before, after):
    previous, current = before["rows"], after["rows"]
    shared = set(previous) & set(current)
    changed = []
    for number in sorted(shared):
        fields = _differences(previous[number], current[number])
        if fields:
            changed.append({"number": number, "changed_fields": fields})
    return {
        "only_before": sorted(set(previous) - set(current)),
        "only_after": sorted(set(current) - set(previous)),
        "changed": changed,
        "order_identical": before["order"] == after["order"],
        "main_ref_identical": before["main_commit"] == after["main_commit"],
    }


def _match_detail(number, before, after, details):
    old, new, detail = before.get(number), after.get(number), details.get(number)
    blockers = []
    if detail is None:
        blockers.append("detail_not_supplied")
    if old is not None and new is not None and old != new:
        blockers.append("listing_metadata_changed")
    if (old is None) != (new is None):
        blockers.append("listing_membership_changed")
    if detail is not None:
        for name, row in (("before", old), ("after", new)):
            if row is not None and row != _listing_row(detail):
                blockers.append("detail_differs_from_" + name)
        if old is None and new is None and detail["state"] == "open":
            blockers.append("open_detail_omitted_from_both_listings")
        if detail["head"]["repository"] is None:
            blockers.append("head_repository_unavailable")
    return {
        "number": number,
        "listed_before": old is not None,
        "listed_after": new is not None,
        "before": old,
        "after": new,
        "detail": detail,
        "collection_blockers": blockers,
        "observed_open_consistently": old is not None and new is not None and not blockers,
    }


def _dependency(frozen, observation):
    detail = observation["detail"]
    blockers = list(observation["collection_blockers"])
    fields = None
    if detail is not None:
        fields = _differences(frozen, _frozen_row(detail))
        blockers.extend("frozen_field_changed:" + field for field in fields)
        if detail["state"] != "open":
            blockers.append("declared_dependency_not_open")
        if detail["head"]["repository"] is not None and not _same_repo(
                detail["head"]["repository"], detail["base"]["repository"]):
            blockers.append("external_head_repository_requires_review")
    if not observation["listed_before"] or not observation["listed_after"]:
        blockers.append("declared_dependency_not_in_both_listings")
    return {
        "number": frozen["number"],
        "frozen": frozen,
        "observation": observation,
        "changed_frozen_fields": fields,
        "blockers": blockers,
        "exact_open_metadata_observed": not blockers,
        "semantic_review_still_required": True,
        "supersession_authorized": False,
    }


def _candidate(identity, observation):
    detail = observation["detail"]
    blockers = list(observation["collection_blockers"])
    if not observation["listed_before"] or not observation["listed_after"]:
        blockers.append("candidate_not_in_both_open_listings")
    if detail is not None:
        expected = {
            "state": "open", "base_ref": "main",
            "base_sha": identity["base_sha"], "head_sha": identity["head_sha"],
        }
        seen = {"state": detail["state"], "base_ref": detail["base"]["ref"],
                "base_sha": detail["base"]["sha"], "head_sha": detail["head"]["sha"]}
        blockers.extend("candidate_field_changed:" + field for field in _differences(expected, seen))
        if detail["head"]["repository"] is not None and not _same_repo(
                detail["head"]["repository"], detail["base"]["repository"]):
            blockers.append("candidate_external_head_repository")
        if detail["merge_commit_sha"] is None:
            blockers.append("candidate_merge_preview_not_observed")
        elif detail["merge_commit_sha"] != identity["checkout_sha"]:
            blockers.append("candidate_merge_preview_differs_from_tested_checkout")
    return {"number": identity["pr_number"], "observation": observation,
            "blockers": blockers, "exact_candidate_identity_observed": not blockers}


def _proposed_roster(frozen, identity, after, observations, stable):
    """Suggest, but never silently adopt, a fresh declared dependency roster.

    Only generate for a complete consistent declared export with the exact
    current candidate. The reviewer must decide relevance and completeness.
    """
    if not stable:
        return None, "inconsistent_or_incomplete_collection"
    numbers = sorted(set(after["rows"]) - {identity["pr_number"]})
    if not numbers:
        return None, "no_other_open_prs_native_roster_requires_nonempty_scope"
    if len(numbers) > audit.MAX_BRANCHES:
        return None, "open_pr_count_exceeds_native_roster_limit"
    if any(not _same_repo(observations[n]["detail"]["head"]["repository"],
                          observations[n]["detail"]["base"]["repository"]) for n in numbers):
        return None, "external_head_repository_requires_independent_scope_review"
    branches = [_frozen_row(observations[n]["detail"]) for n in numbers]
    proposed = audit.normalize({
        "schema": audit.ROSTER,
        "repository": frozen["repository"],
        "issue": 160,
        "candidate_pr": identity["pr_number"],
        "object_format": "sha1",
        "main_commit": identity["base_sha"],
        "candidate_commit": frozen["candidate_commit"],
        "scope_note": "Developer proposal from the retained two-pass open PR listing. "
                      "Independent relevance, completeness, source and semantic review remain required.",
        "branches": branches,
    })
    return {"roster": proposed, "roster_sha256": audit.pin_roster(proposed),
            "independently_approved": False}, None


def assess(plan, plan_pin, roster, roster_pin, export, retained_export_pin):
    p = check_plan(plan, plan_pin, roster, roster_pin)
    same(export_pin(export), gate._digest(retained_export_pin), "independent provider export pin differs")
    identity = p["identity"]
    frozen = audit.normalize(roster)
    expected = {"id": identity["repository_id"], "full_name": identity["repository"]}
    gate.require(_same_repo(_repo(export["repository"]), expected), "provider export repository differs")
    before = _snapshot(export["before"], expected)
    after = _snapshot(export["after"], expected)
    declared = {row["number"]: row for row in frozen["branches"]}
    candidate_number = identity["pr_number"]
    numbers = set(before["rows"]) | set(after["rows"]) | set(declared) | {candidate_number}
    details = _details(export["details"], expected, numbers)
    _consistent_ids(before["rows"], after["rows"], details)
    observations = {n: _match_detail(n, before["rows"], after["rows"], details) for n in sorted(numbers)}
    changes = _listing_changes(before, after)
    dependencies = [_dependency(declared[n], observations[n]) for n in sorted(declared)]
    candidate = _candidate(identity, observations[candidate_number])
    unclassified = sorted((set(before["rows"]) | set(after["rows"])) - set(declared) - {candidate_number})
    collection_blockers = []
    if before["main_commit"] != identity["base_sha"]:
        collection_blockers.append("main_ref_before_differs_from_tested_base")
    if after["main_commit"] != identity["base_sha"]:
        collection_blockers.append("main_ref_after_differs_from_tested_base")
    if not changes["main_ref_identical"]:
        collection_blockers.append("main_ref_changed_during_collection")
    if changes["only_before"] or changes["only_after"]:
        collection_blockers.append("open_listing_membership_changed")
    if changes["changed"]:
        collection_blockers.append("open_listing_metadata_changed")
    if not changes["order_identical"]:
        collection_blockers.append("open_listing_order_changed")
    for n, row in observations.items():
        collection_blockers.extend("pr:" + str(n) + ":" + blocker for blocker in row["collection_blockers"])
    all_blockers = list(collection_blockers)
    all_blockers.extend("candidate:" + label for label in candidate["blockers"])
    all_blockers.extend("dependency:" + str(row["number"]) + ":" + label
                        for row in dependencies for label in row["blockers"])
    all_blockers.extend("unclassified_open_pr:" + str(n) for n in unclassified)
    # A changed declared dependency may be closed or have a new head; that
    # is exactly when a consistent refreshed *proposal* is useful.
    stable = not collection_blockers and candidate["exact_candidate_identity_observed"]
    stable = stable and all(observations[n]["observed_open_consistently"] for n in after["rows"])
    proposal, reason = _proposed_roster(frozen, identity, after, observations, stable)
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "roster_sha256": roster_pin,
        "provider_export_sha256": retained_export_pin,
        "identity": identity,
        "before": {"main_commit": before["main_commit"], "page_sizes": before["page_sizes"],
                   "open_pr_numbers_in_order": before["order"]},
        "after": {"main_commit": after["main_commit"], "page_sizes": after["page_sizes"],
                  "open_pr_numbers_in_order": after["order"]},
        "listing_changes": changes,
        "candidate": candidate,
        "declared_dependencies": dependencies,
        "unclassified_open_prs": [observations[n] for n in unclassified],
        "missing_detail_numbers": sorted(numbers - set(details)),
        "collection_blockers": collection_blockers,
        "blockers": all_blockers,
        "declared_scope_metadata_matches_observed_export": not all_blockers,
        "refreshed_roster_proposal": proposal,
        "proposal_unavailable_reason": reason,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "provider roster report exceeds limit")
    return result


def verify(report, pin, *inputs):
    gate.open_envelope(report, REPORT, pin)
    result = assess(*inputs)
    same(result, report, "provider roster observation does not reproduce")
    return result


def assemble_export(directory):
    """Assemble minimal retained metadata from a private raw-REST file roster.

    This is an offline ingestion helper. The operator must independently
    establish the capture queries and custody. Filenames are not evidence
    that a request was made. Do not retain response bodies outside approved
    private storage; unrelated PR body, user and credential fields are
    dropped from the assembled export.
    """
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private raw export directory required")
    fixed = {"repository.json", "before-main.json", "after-main.json"}
    entries = {}
    groups = {"before": {}, "after": {}, "detail": {}}
    raw_bytes = 0
    for entry in root.iterdir():
        name = entry.name
        gate.require(name not in entries and not entry.is_symlink() and entry.is_file(),
                     "regular raw export file required")
        if name not in fixed:
            prefix, sep, suffix = name.partition("-")
            gate.require(sep and prefix in groups and suffix.endswith(".json"),
                         "unexpected raw export filename")
            token = suffix[:-5]
            gate.require(token.isascii() and token.isdecimal() and len(token) <= 10,
                         "invalid raw export filename number")
            n = int(token)
            if prefix == "detail":
                _number(n)
                gate.require(token == str(n), "noncanonical PR detail filename")
            else:
                gate.require(1 <= n <= MAX_PAGES and token == "%03d" % n,
                             "noncanonical raw page filename")
            gate.require(n not in groups[prefix], "duplicate raw export number")
            groups[prefix][n] = entry
        entries[name] = entry
        raw_bytes += entry.stat().st_size
        gate.require(len(entries) <= len(fixed) + 2 * MAX_PAGES + MAX_DETAILS and
                     raw_bytes <= gate.MAX_DOC_BYTES, "raw provider export exceeds limit")
    gate.require(fixed <= set(entries), "raw export metadata missing")
    expected = _repo(gate.read_json(entries["repository.json"]))

    def pr_metadata(raw, detail=False):
        row = _row(raw, expected, detail=detail, open_only=not detail)
        # Reconstruct only fields required by the existing native parser.
        result = {key: row[key] for key in ("number", "id", "state", "title", "draft")}
        for side in ("base", "head"):
            value = row[side]
            result[side] = {"ref": value["ref"], "sha": value["sha"], "repo": value["repository"]}
        if detail:
            result.update(merged=row["merged"], merge_commit_sha=row["merge_commit_sha"])
        return result

    def snapshot(name):
        index = groups[name]
        same(sorted(index), list(range(1, len(index) + 1)), "raw page sequence has a gap")
        pages = []
        for n in sorted(index):
            raw = gate.read_json(index[n])
            gate.require(isinstance(raw, list) and len(raw) <= PAGE_SIZE, "raw PR page must be an array")
            pages.append({
                "page": n, "per_page": PAGE_SIZE, "state": "open", "sort": "created",
                "direction": "asc", "items": [pr_metadata(row) for row in raw],
            })
        main = _main(gate.read_json(entries[name + "-main.json"]))
        _pages(pages, expected)
        return {"main_ref": {"ref": "refs/heads/main", "object": {"type": "commit", "sha": main}},
                "pages": pages}

    before, after = snapshot("before"), snapshot("after")
    details = []
    for number, path in sorted(groups["detail"].items()):
        row = pr_metadata(gate.read_json(path), detail=True)
        same(row["number"], number, "PR detail filename differs from provider number")
        details.append(row)
    result = {"schema": EXPORT, "repository": expected, "before": before, "after": after,
              "details": details}
    export_pin(result)
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    assemble = sub.add_parser("assemble-export")
    assemble.add_argument("--directory", required=True)
    assemble.add_argument("--output", required=True)
    pin = sub.add_parser("pin-export")
    pin.add_argument("--export", required=True)
    freeze_cmd = sub.add_parser("freeze")
    for key in ("roster", "roster-sha256", "identity", "output"):
        freeze_cmd.add_argument("--" + key, required=True)
    for action in ("assess", "verify"):
        command = sub.add_parser(action)
        for key in ("roster", "roster-sha256", "plan", "plan-sha256", "export", "export-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "assemble-export":
            target = Path(a.output)
            root = Path(a.directory).resolve(strict=True)
            out = target.resolve()
            gate.require(out != root and root not in out.parents, "write assembled export outside raw input directory")
            gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                         "new assembled export required")
            result = assemble_export(a.directory)
            gate.write_json(target, result)
            print(export_pin(result))
            return 0
        if a.action == "pin-export":
            print(export_pin(gate.read_json(a.export)))
            return 0
        out = Path(a.output)
        gate.require(not out.exists() and not out.is_symlink() and out.parent.is_dir(),
                     "new provider roster output required")
        roster = gate.read_json(a.roster)
        if a.action == "freeze":
            result = freeze(roster, a.roster_sha256, gate.read_json(a.identity))
        else:
            plan = gate.read_json(a.plan)
            check_plan(plan, a.plan_sha256, roster, a.roster_sha256)
            inputs = (plan, a.plan_sha256, roster, a.roster_sha256,
                      gate.read_json(a.export), a.export_sha256)
            result = (verify(gate.read_json(a.report), a.report_sha256, *inputs)
                      if a.action == "verify" else assess(*inputs))
        gate.write_json(out, result)
        print(result["sha256"])
        if a.action == "freeze":
            return 0
        return 0 if result["payload"]["declared_scope_metadata_matches_observed_export"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Provider roster evidence unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
