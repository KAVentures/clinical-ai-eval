"""Canonical traceability extension, exact Git observation and preservation.

Synthetic repositories in this suite prove source-gate wiring, not that
the real clinical source tree or any scientific results were qualified.
The baseline fixture reads the actual protected-lane pinned documents
from the combined checkout; it does not manufacture replacement pins.
"""
import copy
from pathlib import Path

import pytest

from tools import issue160_capability_gate as cap
from tools import issue160_citation_traceability as combined
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_master_traceability as trace
from tests_unit.test_issue160_master_traceability import (
    CHECKLIST_PIN, MAP_PIN, SPEC_PIN, documents, git, write,
)
from tests_unit.test_issue160_dependency_branch_audit import branch, commit, roster

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


@pytest.fixture(scope="module")
def baseline():
    return (
        gate.read_json(DOCS / "issue_160_master_checklist.json"), CHECKLIST_PIN,
        gate.read_json(DOCS / "issue_160_master_requirement_map.json"), MAP_PIN,
        gate.read_json(DOCS / "issue_160_release_capability_spec.json"), SPEC_PIN,
    )


@pytest.fixture(scope="module")
def extension(baseline):
    return combined.extend(*baseline)


def reseal(value, fn):
    p = copy.deepcopy(value["payload"])
    fn(p)
    return gate.seal(value["schema"], p)


def test_extension_preserves_exact_independent_original_pins(baseline, extension):
    original, cp, mapping, mp, spec, sp = baseline
    p = extension["payload"]
    assert trace.pin_checklist(original) == cp == p["checklist_sha256"]
    assert cap.pin_spec(spec) == sp == p["baseline_capability_spec_sha256"]
    assert trace.pin_map(mapping, original, cp, spec, sp) == mp == p["baseline_mapping_sha256"]
    assert combined.verify_extension(extension, extension["sha256"], *baseline) == extension
    assert p["master_requirement_count"] == len(original["requirements"]) == 98
    assert p["baseline_capability_count"] == len(spec["requirements"])
    assert p["added_capability_count"] == len(combined.ADDITIONS)
    assert p["extended_capability_count"] == p["baseline_capability_count"] + p["added_capability_count"]
    assert p["supplemented_requirement_count"] == len(combined.LINKS)
    assert p["baseline_rows_and_remaining_gates_preserved"]
    assert all(p[k] is False for k in combined.FLAGS)


def test_original_capability_rows_preserved_byte_for_byte_after_normalization(baseline, extension):
    original, cp, mapping, mp, spec, sp = baseline
    p = extension["payload"]
    rows = {r["id"]: r for r in p["capability_spec"]["requirements"]}
    for row in cap.normalize_spec(spec)["requirements"]:
        assert rows[row["id"]] == row
    assert set(rows) == {r["id"] for r in spec["requirements"]} | {r["id"] for r in combined.ADDITIONS}
    assert cap.pin_spec(p["capability_spec"]) == p["extended_capability_spec_sha256"]


def test_original_requirement_kinds_prerequisites_gaps_and_links_are_preserved(baseline, extension):
    original, cp, mapping, mp, spec, sp = baseline
    p = extension["payload"]
    old = trace.normalize_map(mapping, original, cp, spec, sp)
    new = trace.normalize_map(p["requirement_map"], original, cp, p["capability_spec"],
                              p["extended_capability_spec_sha256"])
    assert {r["id"] for r in old["rows"]} == {r["id"] for r in new["rows"]}
    assert gate.digest(new) == p["extended_mapping_sha256"]
    assert len(new["rows"]) == len(old["rows"])
    for a, b in zip(old["rows"], new["rows"]):
        assert a["id"] == b["id"]
        assert {k: v for k, v in a.items() if k != "capabilities"} == {
            k: v for k, v in b.items() if k != "capabilities"}
        assert set(b["capabilities"]) == set(a["capabilities"]) | set(combined.LINKS.get(a["id"], ()))
        if a["kind"] in ("process_gate", "external_dependency"):
            assert b["kind"] == a["kind"]


@pytest.mark.parametrize("row", combined.ADDITIONS, ids=lambda r: r["id"])
def test_all_selected_citation_paths_are_real_files_in_combined_checkout(row):
    assert "runtime_acceptance" in row["gate_categories"]
    assert "integration_review" in row["gate_categories"] or "research_method_review" in row["gate_categories"]
    for item in row["artifacts"]:
        assert (ROOT / item["path"]).is_file(), item["path"]
        assert not (ROOT / item["path"]).is_symlink()
        assert cap._kind(item["path"]) == item["kind"]
    assert any(item["kind"] == "test" for item in row["artifacts"])
    assert any(item["kind"] in ("implementation", "tool") for item in row["artifacts"])


def test_supplemental_links_are_exhaustive_for_added_rows(extension):
    p = extension["payload"]
    links = {r["requirement_id"]: r["capability_ids"] for r in p["supplemental_links"]}
    assert links == {k: sorted(v) for k, v in combined.LINKS.items()}
    assert set().union(*(set(x) for x in links.values())) == set(p["added_capability_ids"])


@pytest.mark.parametrize("position", [1, 3, 5])
def test_wrong_independent_baseline_pin_refuses_extension(baseline, position):
    changed = list(baseline)
    changed[position] = "0" * 64
    with pytest.raises(ValueError):
        combined.extend(*changed)


@pytest.mark.parametrize("flag", combined.FLAGS)
def test_resealed_authority_claim_refuses_before_extension_replay(baseline, extension, monkeypatch, flag):
    forged = reseal(extension, lambda p: p.update({flag: True}))
    monkeypatch.setattr(combined, "extend", lambda *a: pytest.fail("extension replay under forged claim"))
    with pytest.raises(ValueError, match="unestablished authority"):
        combined.verify_extension(forged, forged["sha256"], *baseline)


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(master_requirement_count=999),
    lambda p: p["capability_spec"]["requirements"].pop(),
    lambda p: p["requirement_map"]["rows"][0].update(kind="external_dependency"),
    lambda p: p["supplemental_links"].pop(),
    lambda p: p.update(baseline_rows_and_remaining_gates_preserved=False),
])
def test_resealed_changed_extension_does_not_reproduce(baseline, extension, mutation):
    bad = reseal(extension, mutation)
    with pytest.raises(ValueError, match="does not reproduce"):
        combined.verify_extension(bad, bad["sha256"], *baseline)


def test_collision_with_existing_capability_is_refused(baseline, monkeypatch):
    prior = cap.normalize_spec(baseline[4])["requirements"][0]
    monkeypatch.setattr(combined, "ADDITIONS", (prior, *combined.ADDITIONS))
    with pytest.raises(ValueError, match="collides"):
        combined.extend(*baseline)


def test_unknown_checklist_link_refused(baseline, monkeypatch):
    monkeypatch.setattr(combined, "LINKS", {**combined.LINKS, "r999": ("citation-detached-history",)})
    with pytest.raises(ValueError, match="link roster differs"):
        combined.extend(*baseline)


def test_unlinked_new_capability_refuses_entire_extension(baseline, monkeypatch):
    changed = {k: tuple(x for x in v if x != "citation-detached-history") for k, v in combined.LINKS.items()}
    monkeypatch.setattr(combined, "LINKS", changed)
    with pytest.raises(ValueError, match="link roster differs"):
        combined.extend(*baseline)


def test_cannot_silently_promote_unmapped_requirement(monkeypatch):
    original, cp, mapping, mp, spec, sp = documents()
    row = combined._row("synthetic-citation", "A", "Synthetic", "Synthetic only",
                        "Independent review required", ("runtime_acceptance",),
                        ("fixture",), ("fixture",), ())
    monkeypatch.setattr(combined, "ADDITIONS", (row,))
    monkeypatch.setattr(combined, "LINKS", {"r004": ("synthetic-citation",)})
    with pytest.raises(ValueError, match="silently promote"):
        combined.extend(original, cp, mapping, mp, spec, sp)


def test_extension_normalizes_input_order_without_changing_pins(baseline, extension):
    original, cp, mapping, mp, spec, sp = baseline
    shuffled = copy.deepcopy(spec)
    shuffled["requirements"].reverse()
    for row in shuffled["requirements"]:
        row["artifacts"].reverse()
        row["gate_categories"].reverse()
    altered = copy.deepcopy(mapping)
    altered["rows"].reverse()
    for row in altered["rows"]:
        row["capabilities"].reverse()
        row["prerequisites"].reverse()
    assert combined.extend(original, cp, altered, mp, shuffled, sp) == extension


def install_synthetic_citation_registry(monkeypatch):
    """Use the same explicit fixture registry in parent and subprocess tests.

    This is test-only configuration. Production tooling must keep its
    own curated capability registry and must reject this fixture's pins.
    """
    row = combined._row("synthetic-citation", "A", "Synthetic", "Synthetic only",
                        "Independent review required", ("runtime_acceptance",),
                        ("citation_fixture",), ("citation_fixture",), ())
    monkeypatch.setattr(combined, "ADDITIONS", (row,))
    monkeypatch.setattr(combined, "LINKS", {"r001": ("synthetic-citation",)})


@pytest.fixture
def graph(tmp_path, monkeypatch):
    # The canonical source engines operate on actual Git objects, not
    # fixture claims about path presence or ancestry.
    original, cp, mapping, mp, spec, sp = documents()
    install_synthetic_citation_registry(monkeypatch)
    baseline = (original, cp, mapping, mp, spec, sp)
    extension = combined.extend(*baseline)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic reviewer")
    git(root, "config", "user.email", "review@example.invalid")
    for path in ("caeval/old.py", "caeval/other.py", "tests_unit/test_shared.py"):
        write(root, path, "not executed\n")
    main = commit(root, "baseline")
    git(root, "checkout", "-b", "protected")
    write(root, "caeval/old.py", "protected change\n")
    write(root, "caeval/new.py", "protected addition\n")
    first = commit(root, "protected")
    git(root, "checkout", "-b", "citation", main)
    write(root, "caeval/citation_fixture.py", "raise RuntimeError('must never execute')\n")
    write(root, "tests_unit/test_citation_fixture.py", "not executed\n")
    second = commit(root, "citation")
    git(root, "checkout", "-b", "combined", first)
    git(root, "merge", "--no-edit", "citation")
    candidate = git(root, "rev-parse", "HEAD")
    value = roster(main, candidate, [branch(1, main, first), branch(2, main, second)])
    return root, value, extension, baseline


def observe(graph):
    root, value, extension, baseline = graph
    return combined.capture(root, value, audit.pin_roster(value), extension, extension["sha256"], *baseline)


def test_combined_source_observation_composes_native_audit_and_traceability(graph):
    root, value, extension, baseline = graph
    result = observe(graph)
    p = result["payload"]
    assert p["main_commit"] == value["main_commit"]
    assert p["candidate_commit"] == value["candidate_commit"]
    assert p["candidate_tree_sha256"] == p["dependency_report"]["payload"]["candidate_tree_sha256"]
    assert p["candidate_tree_sha256"] == p["master_traceability"]["payload"]["candidate_tree_sha256"]
    assert p["dependency_report_sha256"] == p["dependency_report"]["sha256"]
    assert p["master_traceability_sha256"] == p["master_traceability"]["sha256"]
    assert p["all_declared_branch_proposals_match_candidate"]
    assert p["dependency_prs_requiring_source_review"] == []
    assert p["master_requirements_with_unavailable_anchors"] == []
    # The synthetic original deliberately retains an unmapped gap.
    assert not p["all_selected_requirement_anchors_available"]
    assert p["closed_requirement_count"] == 0
    assert all(row["semantic_review_still_required"] for row in p["dependency_branches"])
    assert all(p[k] is False for k in combined.FLAGS)
    assert combined.verify(result, result["sha256"], root, value, audit.pin_roster(value),
                           extension, extension["sha256"], *baseline) == result
    assert git(root, "status", "--porcelain") == ""


def test_reverted_dependency_source_remains_adverse_even_with_ancestry(graph):
    root, value, extension, baseline = graph
    write(root, "caeval/old.py", "not executed\n")
    value["candidate_commit"] = commit(root, "revert protected change")
    p = observe(graph)["payload"]
    assert p["dependency_prs_requiring_source_review"] == [1]
    row = p["dependency_branches"][0]
    assert row["head_is_ancestor_of_candidate"]
    assert row["candidate_counts"]["matches_fork_base"] == 1
    assert not p["all_declared_branch_proposals_match_candidate"]
    assert not p["supersession_authorized"]


def test_missing_citation_source_anchor_remains_visible(graph):
    root, value, extension, baseline = graph
    (root / "caeval/citation_fixture.py").unlink()
    value["candidate_commit"] = commit(root, "remove selected citation anchor")
    p = observe(graph)["payload"]
    assert p["dependency_prs_requiring_source_review"] == [2]
    assert "r001" in p["master_requirements_with_unavailable_anchors"]
    assert not p["all_selected_requirement_anchors_available"]
    assert p["closed_requirement_count"] == 0


def test_wrong_roster_pin_refused_before_any_source_capture(graph, monkeypatch):
    root, value, extension, baseline = graph
    monkeypatch.setattr(audit, "capture", lambda *a: pytest.fail("unexpected dependency capture"))
    with pytest.raises(ValueError, match="roster pin differs"):
        combined.capture(root, value, "0"*64, extension, extension["sha256"], *baseline)


def test_wrong_extension_pin_refused_before_any_source_capture(graph, monkeypatch):
    root, value, extension, baseline = graph
    monkeypatch.setattr(audit, "capture", lambda *a: pytest.fail("unexpected dependency capture"))
    with pytest.raises(ValueError):
        combined.capture(root, value, audit.pin_roster(value), extension, "0"*64, *baseline)


def test_combined_native_reports_must_bind_same_candidate_tree(graph, monkeypatch):
    original = trace.capture
    def changed(*args):
        return reseal(original(*args), lambda p: p.update(candidate_tree_sha256="0"*64))
    monkeypatch.setattr(trace, "capture", changed)
    with pytest.raises(ValueError, match="source observations disagree"):
        observe(graph)


def test_resealed_combined_observation_cannot_hide_missing_branch(graph):
    root, value, extension, baseline = graph
    result = observe(graph)
    bad = reseal(result, lambda p: p["dependency_branches"].pop())
    with pytest.raises(ValueError, match="does not reproduce"):
        combined.verify(bad, bad["sha256"], root, value, audit.pin_roster(value),
                        extension, extension["sha256"], *baseline)


@pytest.mark.parametrize("flag", combined.FLAGS)
def test_combined_receipt_authority_cannot_be_promoted(graph, monkeypatch, flag):
    root, value, extension, baseline = graph
    # A minimal forged envelope should fail before touching the source
    # repo; a correct envelope must replay the full native reports.
    p = {"extension_sha256": extension["sha256"], "dependency_roster_sha256": audit.pin_roster(value),
         **{k: False for k in combined.FLAGS}}
    p[flag] = True
    bad = gate.seal(combined.REPORT, p)
    monkeypatch.setattr(combined, "capture", lambda *a: pytest.fail("unexpected capture"))
    with pytest.raises(ValueError, match="unestablished authority"):
        combined.verify(bad, bad["sha256"], root, value, audit.pin_roster(value),
                        extension, extension["sha256"], *baseline)


def flags(root, baseline):
    result = []
    for name, value, pin in zip(("checklist", "mapping", "spec"), baseline[::2], baseline[1::2]):
        path = root / (name + ".json")
        gate.write_json(path, value)
        result.extend(("--" + name, str(path), "--" + name + "-sha256", pin))
    return result


def test_cli_extends_and_replays_original_document_pins(tmp_path, baseline, extension):
    args = flags(tmp_path, baseline)
    out = tmp_path / "extension.json"
    assert combined.main(["extend", *args, "--output", str(out)]) == 0
    assert gate.read_json(out) == extension
    checked = tmp_path / "checked.json"
    assert combined.main(["verify-extension", *args, "--extension", str(out),
                          "--extension-sha256", extension["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == extension


def test_cli_capture_and_verify_exact_synthetic_git_candidate(tmp_path, graph):
    root, value, extension, baseline = graph
    args = flags(tmp_path, baseline)
    ext = tmp_path / "extension.json"
    gate.write_json(ext, extension)
    r = tmp_path / "roster.json"
    gate.write_json(r, value)
    args += ["--extension", str(ext), "--extension-sha256", extension["sha256"],
             "--repository", str(root), "--roster", str(r), "--roster-sha256", audit.pin_roster(value)]
    out = tmp_path / "capture.json"
    assert combined.main(["capture", *args, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == observe(graph)
    checked = tmp_path / "checked.json"
    assert combined.main(["verify", *args, "--report", str(out), "--report-sha256", result["sha256"],
                          "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    inside = root / "forbidden.json"
    assert combined.main(["capture", *args, "--output", str(inside)]) == 2
    assert not inside.exists()


def test_existing_output_refused_before_baseline_read(tmp_path, baseline, monkeypatch):
    args = flags(tmp_path, baseline)
    out = tmp_path / "existing.json"
    out.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(gate, "read_json", lambda *a: pytest.fail("unexpected read"))
    assert combined.main(["extend", *args, "--output", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "unchanged"
