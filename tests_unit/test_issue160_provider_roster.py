"""Synthetic retained provider exports, never a live GitHub authentication test."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_provider_roster as provider
from tests_unit.test_issue160_dependency_branch_audit import branch, roster


REPO = {"id": 13, "full_name": audit.REPOSITORY}
IDENTITY = {
    "repository": audit.REPOSITORY, "repository_id": 13, "pr_number": 168,
    "head_sha": "1"*40, "base_sha": "2"*40, "checkout_sha": "3"*40,
    "checkout_tree_sha": "4"*40, "run_id": 51, "run_attempt": 2,
}


def raw(number, base, head, *, title=None, draft=False, base_ref="main", state="open", merged=False):
    return {
        "number": number, "id": number + 50000, "title": title or "Synthetic dependency %d" % number,
        "state": state, "draft": draft,
        "base": {"sha": base, "ref": base_ref, "repo": dict(REPO)},
        "head": {"sha": head, "ref": "branch-%d" % number, "repo": dict(REPO)},
        "merged": merged, "merge_commit_sha": "3"*40 if number == 168 else None,
        "body": "Untrusted prose is not interpreted as instructions.",
    }


def snapshot(items, main=IDENTITY["base_sha"]):
    pages = []
    for offset in range(0, len(items)+1, provider.PAGE_SIZE):
        chunk = items[offset:offset+provider.PAGE_SIZE]
        pages.append({
            "page": len(pages)+1, "per_page": provider.PAGE_SIZE, "state": "open",
            "sort": "created", "direction": "asc", "items": copy.deepcopy(chunk),
        })
    return {"main_ref": {"ref": "refs/heads/main", "object": {"type": "commit", "sha": main}},
            "pages": pages}


@pytest.fixture
def frozen():
    value = roster(IDENTITY["base_sha"], IDENTITY["head_sha"], [
        branch(162, IDENTITY["base_sha"], "5"*40),
        branch(163, "5"*40, "6"*40, draft=True, base_ref="branch-162"),
    ])
    value["candidate_pr"] = IDENTITY["pr_number"]
    pin = audit.pin_roster(value)
    plan = provider.freeze(value, pin, IDENTITY)
    return plan, plan["sha256"], value, pin


@pytest.fixture
def export():
    items = [
        raw(162, IDENTITY["base_sha"], "5"*40),
        raw(163, "5"*40, "6"*40, draft=True, base_ref="branch-162"),
        raw(168, IDENTITY["base_sha"], IDENTITY["head_sha"]),
    ]
    return {"schema": provider.EXPORT, "repository": dict(REPO), "before": snapshot(items),
            "after": snapshot(items), "details": copy.deepcopy(items)}


def assess(frozen, export):
    return provider.assess(*frozen, export, provider.export_pin(export))


def update_detail(export, number, **fields):
    row = next(item for item in export["details"] if item["number"] == number)
    row.update(fields)
    return row


def update_all(export, number, **fields):
    update_detail(export, number, **fields)
    for name in ("before", "after"):
        for page in export[name]["pages"]:
            next(item for item in page["items"] if item["number"] == number).update(copy.deepcopy(fields))


def test_exact_scope_matches_without_claiming_provider_authentication(frozen, export):
    result = assess(frozen, export)
    p = result["payload"]
    assert p["identity"] == IDENTITY
    assert p["blockers"] == []
    assert p["declared_scope_metadata_matches_observed_export"]
    assert p["candidate"]["exact_candidate_identity_observed"]
    assert [row["number"] for row in p["declared_dependencies"]] == [162, 163]
    assert all(row["exact_open_metadata_observed"] for row in p["declared_dependencies"])
    assert all(row["semantic_review_still_required"] for row in p["declared_dependencies"])
    assert p["unclassified_open_prs"] == []
    assert p["refreshed_roster_proposal"]["independently_approved"] is False
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in provider.FLAGS)
    assert provider.verify(result, result["sha256"], *frozen, export, provider.export_pin(export)) == result


def test_frozen_source_can_be_exact_tested_checkout(frozen, export):
    roster = copy.deepcopy(frozen[2])
    roster["candidate_commit"] = IDENTITY["checkout_sha"]
    pin = audit.pin_roster(roster)
    plan = provider.freeze(roster, pin, IDENTITY)
    p = assess((plan, plan["sha256"], roster, pin), export)["payload"]
    assert p["declared_scope_metadata_matches_observed_export"]
    assert p["refreshed_roster_proposal"]["roster"]["candidate_commit"] == IDENTITY["checkout_sha"]


@pytest.mark.parametrize("field,value", [
    ("repository", "other/repo"), ("pr_number", 999), ("base_sha", "a"*40),
    ("head_sha", "a"*40),
])
def test_freeze_associates_exact_source_and_ci_scope(frozen, field, value):
    identity = dict(IDENTITY, **{field: value})
    with pytest.raises(ValueError):
        provider.freeze(frozen[2], frozen[3], identity)


def test_wrong_roster_plan_or_export_pin_refused(frozen, export):
    args = [*frozen, export, provider.export_pin(export)]
    for position in (1, 3, 5):
        changed = args.copy()
        changed[position] = "f"*64
        with pytest.raises(ValueError):
            provider.assess(*changed)


def test_stable_new_pr_is_unclassified_not_automatically_relevant(frozen, export):
    new = raw(169, IDENTITY["base_sha"], "7"*40)
    for name in ("before", "after"):
        export[name]["pages"][0]["items"].append(copy.deepcopy(new))
    export["details"].append(new)
    p = assess(frozen, export)["payload"]
    assert p["blockers"] == ["unclassified_open_pr:169"]
    assert p["unclassified_open_prs"][0]["number"] == 169
    assert not p["declared_scope_metadata_matches_observed_export"]
    proposal = p["refreshed_roster_proposal"]
    assert [r["number"] for r in proposal["roster"]["branches"]] == [162, 163, 169]
    assert audit.pin_roster(proposal["roster"]) == proposal["roster_sha256"]
    assert not proposal["independently_approved"]


def test_pr_appearing_mid_collection_is_visible(frozen, export):
    new = raw(169, IDENTITY["base_sha"], "7"*40)
    export["after"]["pages"][0]["items"].append(copy.deepcopy(new))
    export["details"].append(new)
    p = assess(frozen, export)["payload"]
    assert p["listing_changes"]["only_after"] == [169]
    assert "open_listing_membership_changed" in p["collection_blockers"]
    assert "pr:169:listing_membership_changed" in p["collection_blockers"]
    assert p["refreshed_roster_proposal"] is None


def test_closed_merged_dependency_is_not_preservation(frozen, export):
    for name in ("before", "after"):
        export[name]["pages"][0]["items"] = [x for x in export[name]["pages"][0]["items"] if x["number"] != 162]
    update_detail(export, 162, state="closed", merged=True, merge_commit_sha="8"*40)
    p = assess(frozen, export)["payload"]
    row = p["declared_dependencies"][0]
    assert row["observation"]["detail"]["merged"] is True
    assert "declared_dependency_not_open" in row["blockers"]
    assert "declared_dependency_not_in_both_listings" in row["blockers"]
    assert row["semantic_review_still_required"]
    assert row["supersession_authorized"] is False
    assert not p["declared_scope_metadata_matches_observed_export"]
    assert [x["number"] for x in p["refreshed_roster_proposal"]["roster"]["branches"]] == [163]


def test_closed_without_merge_kept_distinct(frozen, export):
    for name in ("before", "after"):
        export[name]["pages"][0]["items"] = [x for x in export[name]["pages"][0]["items"] if x["number"] != 162]
    update_detail(export, 162, state="closed")
    row = assess(frozen, export)["payload"]["declared_dependencies"][0]
    assert row["observation"]["detail"]["merged"] is False
    assert not row["exact_open_metadata_observed"]


@pytest.mark.parametrize("field,expected", [
    ("title", "title"), ("draft", "draft"), ("base", "base_commit"), ("head", "head_commit"),
])
def test_stable_metadata_drift_requires_new_scope(frozen, export, field, expected):
    value = {"title": "Changed title", "draft": True,
             "base": {"sha": "a"*40, "ref": "main", "repo": dict(REPO)},
             "head": {"sha": "a"*40, "ref": "branch-162", "repo": dict(REPO)}}[field]
    update_all(export, 162, **{field: value})
    p = assess(frozen, export)["payload"]
    assert "dependency:162:frozen_field_changed:" + expected in p["blockers"]
    assert p["refreshed_roster_proposal"] is not None


def test_details_disagree_with_listing(frozen, export):
    update_detail(export, 162, title="Changed between reads")
    p = assess(frozen, export)["payload"]
    assert "pr:162:detail_differs_from_before" in p["collection_blockers"]
    assert "pr:162:detail_differs_from_after" in p["collection_blockers"]
    assert p["refreshed_roster_proposal"] is None


def test_open_detail_omitted_from_both_pages_detected(frozen, export):
    for name in ("before", "after"):
        export[name]["pages"][0]["items"] = [x for x in export[name]["pages"][0]["items"] if x["number"] != 162]
    p = assess(frozen, export)["payload"]
    assert "pr:162:open_detail_omitted_from_both_listings" in p["collection_blockers"]


def test_missing_detail_preserved(frozen, export):
    export["details"] = [x for x in export["details"] if x["number"] != 162]
    p = assess(frozen, export)["payload"]
    assert p["missing_detail_numbers"] == [162]
    assert "pr:162:detail_not_supplied" in p["collection_blockers"]
    assert p["declared_dependencies"][0]["changed_frozen_fields"] is None
    assert p["refreshed_roster_proposal"] is None


def test_changed_main_between_reads(frozen, export):
    export["after"]["main_ref"]["object"]["sha"] = "a"*40
    p = assess(frozen, export)["payload"]
    assert "main_ref_after_differs_from_tested_base" in p["collection_blockers"]
    assert "main_ref_changed_during_collection" in p["collection_blockers"]
    assert p["refreshed_roster_proposal"] is None


@pytest.mark.parametrize("mode,blocker", [
    ("head", "candidate_field_changed:head_sha"),
    ("base", "candidate_field_changed:base_sha"),
    ("base_ref", "candidate_field_changed:base_ref"),
    ("preview", "candidate_merge_preview_differs_from_tested_checkout"),
    ("missing_preview", "candidate_merge_preview_not_observed"),
])
def test_exact_candidate_drift_blocks(frozen, export, mode, blocker):
    if mode == "preview":
        update_detail(export, 168, merge_commit_sha="a"*40)
    elif mode == "missing_preview":
        update_detail(export, 168, merge_commit_sha=None)
    else:
        field = "base" if mode == "base_ref" else mode
        data = copy.deepcopy(next(x for x in export["details"] if x["number"] == 168)[field])
        data["ref" if mode == "base_ref" else "sha"] = "other" if mode == "base_ref" else "a"*40
        update_all(export, 168, **{field: data})
    p = assess(frozen, export)["payload"]
    assert blocker in p["candidate"]["blockers"]
    assert p["refreshed_roster_proposal"] is None


def test_external_head_repository_is_explicit(frozen, export):
    data = {"sha": "5"*40, "ref": "branch-162", "repo": {"id": 99, "full_name": "other/fork"}}
    update_all(export, 162, head=data)
    p = assess(frozen, export)["payload"]
    assert "dependency:162:external_head_repository_requires_review" in p["blockers"]


def test_deleted_head_repository_is_not_assumed_same(frozen, export):
    update_all(export, 162, head={"sha": "5"*40, "ref": "branch-162", "repo": None})
    p = assess(frozen, export)["payload"]
    assert "pr:162:head_repository_unavailable" in p["collection_blockers"]
    assert p["refreshed_roster_proposal"] is None


@pytest.mark.parametrize("mode", ["wrong_repo", "wrong_base_repo", "duplicate_detail", "extra_detail",
                                  "id_reused", "number_id_changed", "merged_open", "malformed_sha", "boolean_id"])
def test_invalid_provider_identity_fails_closed(frozen, export, mode):
    if mode == "wrong_repo":
        export["repository"]["id"] = 99
    elif mode == "wrong_base_repo":
        export["details"][0]["base"]["repo"]["id"] = 99
    elif mode == "duplicate_detail":
        export["details"].append(copy.deepcopy(export["details"][0]))
    elif mode == "extra_detail":
        export["details"].append(raw(999, "1"*40, "2"*40))
    elif mode == "id_reused":
        export["details"][1]["id"] = export["details"][0]["id"]
    elif mode == "number_id_changed":
        export["details"][0]["id"] = 99999
    elif mode == "merged_open":
        export["details"][0]["merged"] = True
    elif mode == "malformed_sha":
        export["details"][0]["head"]["sha"] = "HEAD"
    else:
        export["details"][0]["id"] = True
    with pytest.raises(ValueError):
        assess(frozen, export)


def test_full_page_requires_terminal_empty_page(monkeypatch):
    monkeypatch.setattr(provider, "PAGE_SIZE", 2)
    items = [raw(n, "1"*40, "2"*40) for n in (1, 2)]
    pages = snapshot(items)["pages"]
    rows, sizes, order = provider._pages(pages, REPO)
    assert sizes == [2, 0]
    assert sorted(rows) == order == [1, 2]
    with pytest.raises(ValueError, match="terminal"):
        provider._pages(pages[:-1], REPO)


@pytest.mark.parametrize("mode", ["short_middle", "page_gap", "wrong_size", "wrong_state", "wrong_sort",
                                  "wrong_direction", "duplicate_pr", "duplicate_id", "closed_row"])
def test_invalid_pagination_refused(monkeypatch, mode):
    monkeypatch.setattr(provider, "PAGE_SIZE", 2)
    pages = snapshot([raw(n, "1"*40, "2"*40) for n in (1, 2, 3)])["pages"]
    if mode == "short_middle":
        pages[0]["items"].pop()
    elif mode == "page_gap":
        pages[1]["page"] = 3
    elif mode == "wrong_size":
        pages[0]["per_page"] = 1
    elif mode == "wrong_state":
        pages[0]["state"] = "all"
    elif mode == "wrong_sort":
        pages[0]["sort"] = "updated"
    elif mode == "wrong_direction":
        pages[0]["direction"] = "desc"
    elif mode == "duplicate_pr":
        pages[1]["items"][0] = copy.deepcopy(pages[0]["items"][0])
    elif mode == "duplicate_id":
        pages[1]["items"][0]["id"] = pages[0]["items"][0]["id"]
    else:
        pages[1]["items"][0]["state"] = "closed"
    with pytest.raises(ValueError):
        provider._pages(pages, REPO)


def test_listing_resource_limit(monkeypatch):
    monkeypatch.setattr(provider, "MAX_OPEN", 1)
    with pytest.raises(ValueError, match="limit"):
        provider._pages(snapshot([raw(n, "1"*40, "2"*40) for n in (1, 2)])["pages"], REPO)


def test_report_replay_cannot_be_replaced_by_reseal(frozen, export):
    value = assess(frozen, export)
    changed = gate.seal(provider.REPORT, dict(value["payload"], merge_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        provider.verify(changed, changed["sha256"], *frozen, export, provider.export_pin(export))


def test_cli_exact_export_pin_and_replay(frozen, export, tmp_path, capsys):
    plan, plan_pin, value, roster_pin = frozen
    paths = {key: tmp_path / (key+".json") for key in ("plan", "roster", "identity", "export", "out", "verified")}
    for key, doc in (("roster", value), ("identity", IDENTITY), ("export", export)):
        gate.write_json(paths[key], doc)
    roster_args = ["--roster", str(paths["roster"]), "--roster-sha256", roster_pin]
    assert provider.main(["freeze", *roster_args, "--identity", str(paths["identity"]),
                          "--output", str(paths["plan"])]) == 0
    assert gate.read_json(paths["plan"]) == plan
    assert provider.main(["pin-export", "--export", str(paths["export"])]) == 0
    flags = [*roster_args, "--plan", str(paths["plan"]), "--plan-sha256", plan_pin,
             "--export", str(paths["export"]), "--export-sha256", provider.export_pin(export)]
    assert provider.main(["assess", *flags, "--output", str(paths["out"])]) == 0
    report = gate.read_json(paths["out"])
    assert provider.main(["verify", *flags, "--report", str(paths["out"]), "--report-sha256",
                          report["sha256"], "--output", str(paths["verified"])]) == 0
    assert gate.read_json(paths["verified"]) == report
    assert provider.main(["assess", *flags, "--output", str(paths["out"])]) == 2
    assert str(tmp_path) not in capsys.readouterr().out



def write_raw(directory, export):
    directory.mkdir()
    gate.write_json(directory / "repository.json", dict(export["repository"], private_field="drop"))
    for name in ("before", "after"):
        value = export[name]
        gate.write_json(directory / (name+"-main.json"), value["main_ref"])
        for page in value["pages"]:
            gate.write_json(directory / ("%s-%03d.json" % (name, page["page"])), page["items"])
    for row in export["details"]:
        gate.write_json(directory / ("detail-%d.json" % row["number"]), row)


def test_raw_rest_assembly_preserves_assessed_scope_but_drops_unrelated_prose(frozen, export, tmp_path):
    directory = tmp_path / "raw"
    write_raw(directory, export)
    value = provider.assemble_export(directory)
    assert value["schema"] == provider.EXPORT
    assert "private_field" not in value["repository"]
    assert all("body" not in item for item in value["details"])
    assert all("body" not in item for page in value["before"]["pages"] for item in page["items"])
    assert all("merged" not in item for page in value["before"]["pages"] for item in page["items"])
    assert assess(frozen, value)["payload"]["declared_scope_metadata_matches_observed_export"]
    assert provider.export_pin(value) != provider.export_pin(export)


@pytest.mark.parametrize("mode", ["extra", "symlink", "missing_main", "page_gap", "wrong_detail_filename",
                                  "noncanonical_detail_filename", "noncanonical_page_filename", "directory"])
def test_raw_assembly_refuses_unexpected_or_ambiguous_inputs(export, tmp_path, mode):
    directory = tmp_path / "raw"
    write_raw(directory, export)
    if mode == "extra":
        gate.write_json(directory / "notes.json", {})
    elif mode == "symlink":
        (directory / "detail-162.json").unlink()
        (directory / "detail-162.json").symlink_to(directory / "detail-163.json")
    elif mode == "missing_main":
        (directory / "before-main.json").unlink()
    elif mode == "page_gap":
        (directory / "before-001.json").rename(directory / "before-002.json")
    elif mode == "wrong_detail_filename":
        (directory / "detail-162.json").rename(directory / "detail-999.json")
    elif mode == "noncanonical_detail_filename":
        (directory / "detail-162.json").rename(directory / "detail-0162.json")
    elif mode == "noncanonical_page_filename":
        (directory / "before-001.json").rename(directory / "before-1.json")
    else:
        (directory / "unexpected").mkdir()
    with pytest.raises((ValueError, OSError)):
        provider.assemble_export(directory)


def test_missing_detail_remains_visible_after_raw_assembly(frozen, export, tmp_path):
    directory = tmp_path / "raw"
    write_raw(directory, export)
    (directory / "detail-162.json").unlink()
    value = provider.assemble_export(directory)
    assert assess(frozen, value)["payload"]["missing_detail_numbers"] == [162]


def test_raw_assembly_cli_outputs_exact_minimal_export_pin(export, tmp_path, capsys):
    directory = tmp_path / "raw"
    write_raw(directory, export)
    output = tmp_path / "assembled.json"
    assert provider.main(["assemble-export", "--directory", str(directory), "--output", str(output)]) == 0
    value = gate.read_json(output)
    assert value == provider.assemble_export(directory)
    assert capsys.readouterr().out.strip() == provider.export_pin(value)
    assert provider.main(["assemble-export", "--directory", str(directory), "--output", str(output)]) == 2
    assert provider.main(["assemble-export", "--directory", str(directory), "--output",
                          str(directory / "forbidden.json")]) == 2
    assert not (directory / "forbidden.json").exists()


def test_refreshed_proposal_never_loses_external_repository_identity(frozen, export):
    data = {"sha": "5"*40, "ref": "branch-162", "repo": {"id": 99, "full_name": "other/fork"}}
    update_all(export, 162, head=data)
    p = assess(frozen, export)["payload"]
    assert p["refreshed_roster_proposal"] is None
    assert p["proposal_unavailable_reason"] == "external_head_repository_requires_independent_scope_review"
