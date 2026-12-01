"""Conservative requalification obligations, including expiry without byte changes."""
import copy
import hashlib

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_change as change
from tests_unit.test_citation_applicability import spec, d


def compare(mutator=lambda s: None):
    first = qual.freeze(spec())
    raw = spec()
    mutator(raw)
    later = qual.freeze(raw)
    report = change.compare(first,first["sha256"],later,later["sha256"])
    assert change.verify(first,first["sha256"],later,later["sha256"],
                         report,report["sha256"]) == report
    return report["payload"]


def test_identical_input_is_not_permission_to_transfer_evidence():
    p = compare()
    assert p["change_counts"]["sources"]["unchanged"] == 2
    assert p["change_counts"]["claims"]["unchanged"] == 2
    assert p["new_coverage_tasks_per_reviewer"] == 3
    assert p["new_source_tasks_per_reviewer"] == 2
    assert p["global_review_reasons"] == []
    assert not p["prior_review_transfer_permitted"]
    assert not p["semantic_equivalence_established"]
    assert not p["clinical_validation"]
    assert all(not x["prior_source_review_transferred"] for x in p["citation_pairs"])


@pytest.mark.parametrize("axis",qual.AXES)
def test_all_scope_axes_propagate_to_entire_review_roster(axis):
    p = compare(lambda s:s["scope"]["axes"].update({axis:"changed synthetic scope"}))
    assert p["scope_axes_changed"] == [axis]
    reason = "scope_axis_"+axis+"_changed"
    for row in p["segments"]+p["claims"]+p["citation_pairs"]:
        assert reason in row["review_reasons"]


@pytest.mark.parametrize("field",["protocol_sha256","response_identity_sha256",
                                  "target_identity_sha256","scope_basis_sha256"])
def test_identity_changes_are_not_ignored(field):
    p = compare(lambda s:s["scope"].update({field:d("different")}))
    assert p["scope_fields_changed"] == [field]
    assert "scope_"+field+"_changed" in p["global_review_reasons"]


def test_effective_expiry_transition_without_modified_source():
    p = compare(lambda s:s["scope"].update(as_of="2027-01-01"))
    assert p["change_counts"]["sources"]["changed"] == 2
    for row in p["sources"]:
        assert row["source_fields_changed"] == []
        assert row["metadata_fields_changed"] == []
        assert row["old_declared_state"] == "current_declared"
        assert row["new_declared_state"] == "expired"
    assert p["new_source_tasks_per_reviewer"] == 0
    assert all("new_source_not_current" in x["review_reasons"] for x in p["citation_pairs"])


def test_source_changed_and_removed():
    def edit(s):
        s["pack"]["sources"][0]["text"] += " Changed."
        s["source_metadata"][0]["text_sha256"] = hashlib.sha256(
            s["pack"]["sources"][0]["text"].encode()).hexdigest()
        s["pack"]["sources"].pop(1)
        s["source_metadata"].pop(1)
    p = compare(edit)
    assert p["sources"][0]["source_fields_changed"] == ["text"]
    assert p["sources"][0]["metadata_fields_changed"] == ["text_sha256"]
    assert p["sources"][1]["change"] == "removed"
    assert p["citation_pairs"][1]["new_state"] == "missing"
    assert p["new_source_tasks_per_reviewer"] == 1
    assert all("cited_source_changed" in x["review_reasons"] for x in p["claims"])


def test_source_provenance_change_without_text_change():
    p = compare(lambda s:s["source_metadata"][0].update(provenance_sha256=d("different provenance")))
    assert p["sources"][0]["source_fields_changed"] == []
    assert p["sources"][0]["metadata_fields_changed"] == ["provenance_sha256"]
    assert p["claims"][0]["changed_cited_sources"] == ["ref-a"]


def test_new_source_and_removed_citation_pairs():
    def edit(s):
        source = copy.deepcopy(s["pack"]["sources"][1])
        source["source_id"]="ref-c"
        metadata = copy.deepcopy(s["source_metadata"][1])
        metadata["source_id"]="ref-c"
        s["pack"]["sources"].append(source)
        s["source_metadata"].append(metadata)
        s["pack"]["claims"][0]["cited_source_ids"]=["ref-c"]
    p = compare(edit)
    assert p["change_counts"]["sources"]["added"] == 1
    assert p["change_counts"]["pairs"]["added"] == 1
    assert p["change_counts"]["pairs"]["removed"] == 1
    assert p["claims"][0]["added_citations"] == ["ref-c"]
    assert p["claims"][0]["removed_citations"] == ["ref-a"]
    assert p["new_source_tasks_per_reviewer"] == 2


def test_unmapped_context_change_propagates_even_to_unchanged_claims():
    def edit(s):
        s["response"] = s["response"].replace("Footer.","Notice.")
    p = compare(edit)
    assert p["response_text_changed"]
    assert p["change_counts"]["claims"]["unchanged"] == 2
    assert p["change_counts"]["segments"]["changed"] == 1
    assert all("whole_response_context_changed" in x["review_reasons"] for x in p["claims"])


def test_removed_claim_keeps_historical_obligation_visible():
    def edit(s):
        s["pack"]["claims"].pop(0)
        s["segments"][0]["claims"]=[]
    p = compare(edit)
    assert p["claims"][0]["change"] == "removed"
    assert not p["claims"][0]["new_claim_review_required"]
    assert not p["claims"][0]["prior_claim_review_transferred"]
    assert p["citation_pairs"][0]["new_state"] is None
    assert p["new_source_tasks_per_reviewer"] == 1


def test_declared_reviewer_roster_change():
    p = compare(lambda s:s["roles"]["source"].__setitem__(0,"replacement"))
    assert p["declared_reviewer_roster_changed"]
    assert "declared_reviewer_roster_changed" in p["global_review_reasons"]


def test_backdated_candidate_refused():
    with pytest.raises(ValueError,match="precedes"):
        compare(lambda s:s["scope"].update(as_of="2026-01-01"))


def test_resealed_change_receipt_mutation_refused():
    p=qual.freeze(spec())
    report=change.compare(p,p["sha256"],p,p["sha256"])
    payload=copy.deepcopy(report["payload"])
    payload["prior_review_transfer_permitted"]=True
    forged=qual.seal(change.SCHEMA,payload)
    with pytest.raises(ValueError,match="does not replay"):
        change.verify(p,p["sha256"],p,p["sha256"],forged,forged["sha256"])
