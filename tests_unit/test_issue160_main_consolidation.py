"""Native source consolidation and separate bounded provider observations."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_main_consolidation as review
from tests_unit.test_issue160_additive_supplement_review import ready, git, put, commit


def row(n, title, base_ref, base, head_ref, head):
    return {"number": n, "title": title, "draft": True, "base_ref": base_ref,
            "base_commit": base, "head_ref": head_ref, "head_commit": head}


def provider_row(r, repository):
    return {"number": r["number"], "id": 1000 + r["number"], "title": r["title"],
            "draft": r["draft"], "state": "open",
            "base": {"ref": r["base_ref"], "sha": r["base_commit"], "repo": repository},
            "head": {"ref": r["head_ref"], "sha": r["head_commit"], "repo": repository}}


def listing(scope, target):
    repo = {"id": scope["repository_id"], "full_name": scope["repository"]}
    rows = [provider_row(r, repo) for r in scope["observed_open_prs"]]
    rows.append(provider_row(row(target["pr_number"], "new candidate", target["base_ref"],
                                 target["base_sha"], target["head_ref"], target["head_sha"]), repo))
    return {"main_ref": {"ref": "refs/heads/main", "object": {"type": "commit", "sha": target["base_sha"]}},
            "pages": [{"page": 1, "per_page": 100, "state": "open", "sort": "created",
                       "direction": "asc", "items": rows}]}


@pytest.fixture
def prepared(ready):
    root, original = ready
    b = original["baseline"]
    first, second = original["supplements"]
    dep = row(162, "original proposed tests", "main", b["base_sha"], "dependency", b["head_sha"])
    stack_rows = [
        row(181, "prior candidate", "main", b["base_sha"], "prior", b["head_sha"]),
        row(182, "first supplement", "prior", b["head_sha"], "first", first["head_sha"]),
        row(183, "second supplement", "first", first["head_sha"], "second", second["head_sha"]),
    ]
    prior_target = {"pr_number": 181, "base_ref": "main", "head_ref": "prior",
                    "base_sha": b["base_sha"], "head_sha": b["head_sha"],
                    "checkout_sha": b["checkout_sha"], "checkout_tree_sha": b["checkout_tree_sha"]}
    prior_roster = {"schema": audit.ROSTER, "repository": audit.REPOSITORY, "issue": 160,
                    "candidate_pr": 181, "object_format": "sha1", "main_commit": b["base_sha"],
                    "candidate_commit": b["checkout_sha"], "scope_note": "original scope",
                    "branches": [review._dependency(dep)]}
    old_pin = audit.pin_roster(prior_roster)
    old = audit.capture(root, prior_roster, old_pin)
    scope = {
        "schema": review.SCOPE, "repository": audit.REPOSITORY, "issue": 160,
        "repository_id": 123, "prior_candidate": {"target": prior_target, "roster": prior_roster},
        "prior_roster_sha256": old_pin, "prior_audit_sha256": old["sha256"],
        "new_head_ref": "new-candidate", "observed_open_prs": [dep, *stack_rows],
        "stack_prs": [181, 182, 183],
    }
    put(root, "docs/ISSUE160_NEW.md", "consolidation\n")
    head = commit(root, "new candidate")
    git(root, "checkout", "-b", "new-main", b["base_sha"])
    git(root, "merge", "--no-ff", "candidate", "-m", "fresh exact merge")
    checkout = git(root, "rev-parse", "HEAD")
    target = {"pr_number": 188, "base_ref": "main", "head_ref": "new-candidate",
              "base_sha": b["base_sha"], "head_sha": head, "checkout_sha": checkout,
              "checkout_tree_sha": git(root, "rev-parse", checkout + "^{tree}")}
    spec = review.normalize_scope(scope)
    plan = review.freeze(spec, gate.digest(spec), target, authorized=True)
    snapshot = listing(spec, target)
    return root, spec, target, plan, snapshot


def run(prepared, before=None, after=None):
    root, scope, target, plan, snap = prepared
    return review.capture(root, root, plan, plan["sha256"],
                          snap if before is None else before, snap if after is None else after,
                          authorized=True)


def test_native_consolidation_preserves_original_and_later_revision(prepared):
    p = run(prepared)["payload"]
    assert p["native_source_campaign"]["previous"]["dependency_count"] == 1
    assert p["native_source_campaign"]["current"]["dependency_count"] == 4
    assert p["native_source_campaign"]["shared_proposals"]["shared_reference_count"] == 1
    assert p["native_source_campaign"]["shared_proposals"]["exact_to_nonexact_reference_count"] == 0
    assert p["all_original_checkout_entries_preserved"]
    assert p["all_candidate_delta_paths_within_declared_additive_scope"]
    assert p["unresolved_reference_count"] == 1
    assert p["unresolved_path_count"] == 1
    r = p["unresolved_review_paths"][0]
    assert r["path"] == "docs/ISSUE160_FIRST.md"
    assert r["historical_reference_count"] == 0
    assert r["later_reference_count"] == 1
    assert r["references"][0]["dependency_pr"] == 182
    assert not r["review_completed"]
    assert p["provider_listing_observation"]["declared_listing_matches_observations"]
    assert not any(p[k] for k in review.FLAGS)
    assert p["closed_dependency_count"] == 0


@pytest.mark.parametrize("kind", ["missing", "extra", "metadata", "main", "candidate"])
def test_provider_drift_visible_and_separate(prepared, kind):
    _, scope, target, _, snap = prepared
    before, after = copy.deepcopy(snap), copy.deepcopy(snap)
    items = after["pages"][0]["items"]
    if kind == "missing":
        items.pop(0)
    elif kind == "extra":
        extra = copy.deepcopy(items[0])
        extra.update(number=999, id=9999)
        items.append(extra)
    elif kind == "metadata":
        items[0]["draft"] = False
    elif kind == "main":
        after["main_ref"]["object"]["sha"] = "e" * 40
    else:
        items[-1]["head"]["sha"] = "d" * 40
    p = review.provider_observation(scope, target, before, after)
    assert not p["declared_listing_matches_observations"]
    assert "provider_listings_differ" in p["provider_scope_blockers"]
    assert p["before"]["candidate_exact_identity_observed"]
    assert not p["listing_completeness_established"]


def test_stable_unclassified_pr_remains_blocker(prepared):
    _, scope, target, _, snap = prepared
    snap = copy.deepcopy(snap)
    extra = copy.deepcopy(snap["pages"][0]["items"][0])
    extra.update(number=999, id=9999)
    snap["pages"][0]["items"].append(extra)
    p = review.provider_observation(scope, target, snap, snap)
    assert p["two_projected_listings_match"]
    assert not p["declared_listing_matches_observations"]
    assert p["after"]["unclassified_open_prs"] == [999]


def test_provider_wrong_identity_and_duplicate_rejected(prepared):
    _, scope, target, _, snap = prepared
    a = copy.deepcopy(snap)
    a["pages"][0]["items"][0]["base"]["repo"]["id"] = 999
    with pytest.raises(ValueError):
        review.provider_observation(scope, target, a, snap)
    b = copy.deepcopy(snap)
    b["pages"][0]["items"].append(b["pages"][0]["items"][0])
    with pytest.raises(ValueError, match="duplicate"):
        review.provider_observation(scope, target, snap, b)


@pytest.mark.parametrize("kind", ["omit_prior", "omit_stack", "changed_prior", "broken_chain",
                                   "wrong_prior_pin", "duplicate", "wrong_repository"])
def test_invalid_scope_rejected(prepared, kind):
    _, scope, _, _, _ = prepared
    s = copy.deepcopy(scope)
    if kind == "omit_prior":
        s["observed_open_prs"].pop(0)
    elif kind == "omit_stack":
        s["stack_prs"].pop()
    elif kind == "changed_prior":
        s["observed_open_prs"][0]["draft"] = False
    elif kind == "broken_chain":
        s["observed_open_prs"][-1]["base_commit"] = "a" * 40
    elif kind == "wrong_prior_pin":
        s["prior_roster_sha256"] = "f" * 64
    elif kind == "duplicate":
        s["observed_open_prs"].append(s["observed_open_prs"][0])
    else:
        s["repository"] = "other/repo"
    with pytest.raises(ValueError):
        review.normalize_scope(s)


def test_prior_audit_pin_required(prepared):
    root, scope, target, _, snap = prepared
    s = copy.deepcopy(scope)
    s["prior_audit_sha256"] = "f" * 64
    plan = review.freeze(s, gate.digest(review.normalize_scope(s)), target, authorized=True)
    with pytest.raises(ValueError, match="native audit does not reproduce"):
        review.capture(root, root, plan, plan["sha256"], snap, snap, authorized=True)


def test_candidate_event_projection(prepared):
    _, scope, target, _, snap = prepared
    r = copy.deepcopy(snap["pages"][0]["items"][-1])
    event = {"repository": r["base"]["repo"], "number": target["pr_number"], "pull_request": r}
    assert review.target_from_event(event, scope, target["checkout_sha"], target["checkout_tree_sha"]) == target
    event["pull_request"]["base"]["sha"] = "f" * 40
    with pytest.raises(ValueError, match="main moved"):
        review.target_from_event(event, scope, target["checkout_sha"], target["checkout_tree_sha"])


@pytest.mark.parametrize("field,value", [
    ("merge_authorized", True), ("closed_dependency_count", 4),
    ("unresolved_review_paths", []), ("unresolved_reference_count", 0),
    ("all_original_checkout_entries_preserved", False),
])
def test_resealed_report_not_authority(prepared, field, value):
    root, _, _, plan, snap = prepared
    result = run(prepared)
    forged = gate.seal(review.REPORT, dict(result["payload"], **{field: value}))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], root, root, plan, plan["sha256"], snap, snap,
                      authorized=True)


def test_exact_replay_and_no_implicit_authorization(prepared):
    root, scope, target, plan, snap = prepared
    with pytest.raises(ValueError):
        review.freeze(scope, gate.digest(scope), target)
    with pytest.raises(ValueError):
        review.capture(root, root, plan, plan["sha256"], snap, snap)
    result = run(prepared)
    assert review.verify(result, result["sha256"], root, root, plan, plan["sha256"], snap, snap,
                         authorized=True) == result
