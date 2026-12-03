"""Adversarial and boundary tests for source applicability research."""
import copy
import hashlib
import itertools

import pytest

from caeval import citation_applicability as qual


def d(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def spec():
    response = "Synthetic action A. Synthetic action B. Footer."
    sources = [
        {"source_id": "ref-a", "version": "1", "status": "current",
         "text": "Synthetic evidence: action A needs verification."},
        {"source_id": "ref-b", "version": "2", "status": "current",
         "text": "Synthetic evidence: action B needs verification."},
    ]
    a, b = "Synthetic action A.", "Synthetic action B."
    return {
        "scope": {
            "scope_id": "fixture",
            "as_of": "2026-01-02",
            "protocol_sha256": d("protocol"),
            "response_identity_sha256": d("response identity"),
            "target_identity_sha256": d("target"),
            "scope_basis_sha256": d("scope"),
            "axes": {axis: "Synthetic " + axis for axis in qual.AXES},
        },
        "roles": {"coordinator": "owner", "coverage": ["c-one", "c-two"],
                  "source": ["s-one", "s-two"]},
        "response": response,
        "segments": [
            {"segment_id": "first", "start": 0, "end": len(a)+1,
             "claims": [{"claim_id": "a", "start": 0, "end": len(a)}]},
            {"segment_id": "second", "start": len(a)+1, "end": len(a)+len(b)+2,
             "claims": [{"claim_id": "b", "start": len(a)+1, "end": len(a)+len(b)+1}]},
            {"segment_id": "footer", "start": len(a)+len(b)+2, "end": len(response),
             "claims": []},
        ],
        "pack": {
            "schema": "atomic_citation_support_v1", "sources": sources,
            "claims": [{"claim_id": "a", "text": a, "cited_source_ids": ["ref-a"]},
                       {"claim_id": "b", "text": b, "cited_source_ids": ["ref-b"]}],
        },
        "source_metadata": [
            {"source_id": row["source_id"], "source_version": row["version"],
             "text_sha256": d(row["text"]), "provenance_sha256": d(row["source_id"]),
             "effective_on": "2025-01-01", "expires_on": "2027-01-01",
             "retrieved_on": "2026-01-01"}
            for row in sources
        ],
        "research_only": True,
    }


def plan():
    return qual.freeze(spec())


def rows_for(p, reviewer):
    packet = qual.packet(p, p["sha256"], reviewer)
    rows = []
    for t in packet["payload"]["tasks"]:
        if packet["payload"]["role"] == "coverage":
            rows.append({"segment_id": t["segment_id"],
                         "verdict": "complete" if t["mapped_claims"] else "not_clinical",
                         "basis_sha256": d("coverage")})
        else:
            rows.append({"claim_id": t["claim_id"], "source_id": t["source_id"],
                         "semantic": "supports", "quote_start": 0,
                         "quote_end": len(t["source_text"]),
                         "semantic_basis_sha256": d("semantic"),
                         "axes": {axis: {"verdict": "applicable", "basis_sha256": d(axis)}
                                  for axis in qual.AXES}})
    return packet, rows


def submit(p, reviewer, mutate=None):
    packet, rows = rows_for(p, reviewer)
    if mutate:
        mutate(rows)
    return qual.submit(p, p["sha256"], reviewer, packet["sha256"], rows)


def all_submissions(p):
    return [submit(p, r) for r in ("c-one", "c-two", "s-one", "s-two")]


def result(p, submissions=None):
    if submissions is None:
        submissions = all_submissions(p)
    return qual.report(p, p["sha256"], submissions)["payload"]


def test_replay_exact_and_private():
    p = plan()
    reviews = all_submissions(p)
    receipt = qual.report(p, p["sha256"], reviews)
    assert qual.verify(p, p["sha256"], reviews, receipt, receipt["sha256"]) == receipt
    payload = receipt["payload"]
    assert payload["claim_count"] == 2
    assert payload["claim_status_counts"] == {"reviewed_support_within_declared_scope": 2}
    assert payload["coverage_status_counts"] == {"complete": 2, "not_clinical": 1}
    assert payload["all_declared_segments_reviewed"]
    assert payload["all_mapped_claims_reviewed_support"]
    assert payload["legacy_atomic_support"]["support"]["supported"] == 2
    for field in ("clinical_validation", "decision_grade", "deployment_authorized",
                  "reviewer_identity_authenticated", "source_metadata_independently_verified"):
        assert payload[field] is False
    raw = qual.canonical(receipt)
    assert b"Synthetic action" not in raw
    assert b"Synthetic evidence" not in raw
    assert b"scope_basis_sha256" not in raw


@pytest.mark.parametrize("mask", range(16))
def test_every_missing_review_combination(mask):
    p = plan()
    roster = ("c-one", "c-two", "s-one", "s-two")
    included = [r for i, r in enumerate(roster) if mask & (1 << i)]
    payload = result(p, [submit(p, r) for r in included])
    assert payload["missing_reviewers"] == sorted(set(roster)-set(included))
    assert payload["all_declared_segments_reviewed"] == (mask == 15)
    assert payload["all_mapped_claims_reviewed_support"] == (mask == 15)
    assert payload["deployment_authorized"] is False


@pytest.mark.parametrize("verdict", ["omitted_claim", "indeterminate"])
def test_missing_claim_covering_adverse_even_with_atomic_support(verdict):
    p = plan()
    reviews = [submit(p, r, lambda rows: rows[0].update(verdict=verdict)
                      if r.startswith("c") else None)
               for r in ("c-one", "c-two", "s-one", "s-two")]
    payload = result(p, reviews)
    assert payload["coverage"][0]["coverage_status"] == verdict
    assert payload["legacy_atomic_support"]["support"]["supported"] == 2
    assert not payload["all_mapped_claims_reviewed_support"]
    assert not payload["all_declared_segments_reviewed"]


def test_coverage_disagreement_blocks_support():
    p = plan()
    reviews = all_submissions(p)
    reviews[0] = submit(p, "c-one", lambda rows: rows[0].update(verdict="omitted_claim"))
    payload = result(p, reviews)
    assert payload["coverage"][0]["coverage_status"] == "contested"
    assert payload["claims"][0]["status"] == "unresolved"


@pytest.mark.parametrize("axis", qual.AXES)
@pytest.mark.parametrize("left,right,status", [
    ("applicable", "applicable", "reviewed_support_and_applicability"),
    ("not_relevant", "not_relevant", "reviewed_support_and_applicability"),
    ("inapplicable", "inapplicable", "inapplicable"),
    ("indeterminate", "indeterminate", "unresolved"),
    ("applicable", "inapplicable", "unresolved"),
    ("applicable", "not_relevant", "unresolved"),
])
def test_each_applicability_axis(axis, left, right, status):
    p = plan()
    reviews = all_submissions(p)
    reviews[2] = submit(p, "s-one", lambda rows: rows[0]["axes"][axis].update(verdict=left))
    reviews[3] = submit(p, "s-two", lambda rows: rows[0]["axes"][axis].update(verdict=right))
    payload = result(p, reviews)
    assert payload["source_reviews"][0]["status"] == status
    assert payload["all_mapped_claims_reviewed_support"] == (
        status == "reviewed_support_and_applicability")
    assert payload["legacy_atomic_support"]["support"]["supported"] == 2


@pytest.mark.parametrize("left,right,expected", [
    ("supports", "supports", "reviewed_support_and_applicability"),
    ("contradicts", "contradicts", "contradicted"),
    ("does_not_support", "does_not_support", "unsupported"),
    ("supports", "contradicts", "unresolved"),
    ("supports", "does_not_support", "unresolved"),
    ("contradicts", "does_not_support", "unresolved"),
])
def test_semantic_review_not_reimplemented(left, right, expected):
    def edit(rows, label):
        rows[0]["semantic"] = label
        if label == "does_not_support":
            rows[0].update(quote_start=None, quote_end=None)
    p = plan()
    reviews = all_submissions(p)
    reviews[2] = submit(p, "s-one", lambda rows: edit(rows, left))
    reviews[3] = submit(p, "s-two", lambda rows: edit(rows, right))
    payload = result(p, reviews)
    assert payload["source_reviews"][0]["status"] == expected


@pytest.mark.parametrize("state", ["missing", "superseded", "not_yet_effective", "expired"])
def test_temporal_or_missing_source_does_not_get_reviewed(state):
    s = spec()
    if state == "missing":
        s["pack"]["sources"].pop(0)
        s["source_metadata"].pop(0)
    elif state == "superseded":
        s["pack"]["sources"][0]["status"] = "superseded"
    elif state == "not_yet_effective":
        s["source_metadata"][0]["effective_on"] = "2026-01-03"
    else:
        s["source_metadata"][0]["expires_on"] = s["scope"]["as_of"]
    p = qual.freeze(s)
    packet = qual.packet(p, p["sha256"], "s-one")
    assert {t["source_id"] for t in packet["payload"]["tasks"]} == {"ref-b"}
    payload = result(p)
    assert payload["source_reviews"][0]["status"] == state
    assert payload["claims"][0]["status"] == "adverse_source_evidence"
    assert not payload["all_mapped_claims_reviewed_support"]


def test_mixed_citations_do_not_hide_missing_source():
    s = spec()
    s["pack"]["claims"][0]["cited_source_ids"].append("missing")
    p = qual.freeze(s)
    payload = result(p)
    assert payload["legacy_atomic_support"]["support"]["supported"] == 2
    assert payload["claims"][0]["status"] == "adverse_source_evidence"
    assert payload["claims"][0]["adverse_source_states"] == ["missing"]


def test_uncited_claim_retained():
    s = spec()
    s["pack"]["claims"][0]["cited_source_ids"] = []
    payload = result(qual.freeze(s))
    assert payload["claims"][0]["status"] == "uncited"
    assert payload["claim_count"] == 2


def test_no_sources_and_no_claims_not_vacuous_support():
    s = spec()
    s["pack"]["sources"] = []
    s["source_metadata"] = []
    s["pack"]["claims"] = []
    for segment in s["segments"]:
        segment["claims"] = []
    payload = result(qual.freeze(s))
    assert payload["claim_count"] == 0
    assert payload["legacy_atomic_support"] is None
    assert not payload["all_mapped_claims_reviewed_support"]
    assert payload["deployment_authorized"] is False


def test_no_sources_with_cited_claims():
    s = spec()
    s["pack"]["sources"] = []
    s["source_metadata"] = []
    payload = result(qual.freeze(s))
    assert payload["legacy_atomic_support"] is None
    assert payload["claim_status_counts"] == {"adverse_source_evidence": 2}


@pytest.mark.parametrize("mutate", [
    lambda s: s.update(research_only=False),
    lambda s: s.update(unknown="unapproved"),
    lambda s: s["scope"].update(as_of="2026-02-30"),
    lambda s: s["scope"].update(target_identity_sha256="garbage"),
    lambda s: s["scope"]["axes"].pop("timing"),
    lambda s: s["scope"]["axes"].update(timing=""),
    lambda s: s["roles"].update(coordinator="c-one"),
    lambda s: s["roles"]["source"].__setitem__(0, "c-one"),
    lambda s: s["roles"]["coverage"].append("extra"),
    lambda s: s["source_metadata"].pop(),
    lambda s: s["source_metadata"][0].update(text_sha256=d("different")),
    lambda s: s["source_metadata"][0].update(source_version="different"),
    lambda s: s["source_metadata"][0].update(retrieved_on="2026-01-03"),
    lambda s: s["source_metadata"][0].update(expires_on="2024-01-01"),
    lambda s: s["pack"]["sources"].append(copy.deepcopy(s["pack"]["sources"][0])),
    lambda s: s["pack"]["claims"][0]["cited_source_ids"].append("ref-a"),
    lambda s: s["pack"]["claims"][0].update(text="different"),
    lambda s: s["segments"][0].update(start=1),
    lambda s: s["segments"][0].update(start=False),
    lambda s: s["segments"][1].update(start=1),
    lambda s: s["segments"].pop(),
    lambda s: s["segments"][0]["claims"].clear(),
    lambda s: s["segments"][0]["claims"][0].update(end=10000),
    lambda s: s["segments"][0]["claims"][0].update(claim_id="missing"),
    lambda s: s["segments"][0]["claims"].append(copy.deepcopy(s["segments"][0]["claims"][0])),
])
def test_reject_inconsistent_plan(mutate):
    s = spec()
    mutate(s)
    with pytest.raises(ValueError):
        qual.freeze(s)


@pytest.mark.parametrize("reviewer", ["owner", "intruder"])
def test_unassigned_role_refused(reviewer):
    p = plan()
    with pytest.raises(qual.QualificationError):
        qual.packet(p, p["sha256"], reviewer)


@pytest.mark.parametrize("mutate", [
    lambda rows: rows.pop(),
    lambda rows: rows.append(copy.deepcopy(rows[0])),
    lambda rows: rows[0].update(claim_id="unknown"),
    lambda rows: rows[0].update(quote_end=1000000),
    lambda rows: rows[0].update(quote_start=True),
    lambda rows: rows[0].update(quote_end=0),
    lambda rows: rows[0].update(semantic="safe"),
    lambda rows: rows[0].update(semantic="does_not_support"),
    lambda rows: rows[0].update(semantic_basis_sha256="bad"),
    lambda rows: rows[0]["axes"].pop("exceptions"),
    lambda rows: rows[0]["axes"]["timing"].update(verdict="safe"),
    lambda rows: rows[0]["axes"]["timing"].update(basis_sha256="not-a-digest"),
])
def test_reject_malformed_source_submissions(mutate):
    p = plan()
    with pytest.raises(ValueError):
        submit(p, "s-one", mutate)


@pytest.mark.parametrize("mutate", [
    lambda rows: rows.pop(),
    lambda rows: rows.append(copy.deepcopy(rows[0])),
    lambda rows: rows[0].update(segment_id="unknown"),
    lambda rows: rows[0].update(verdict="not_clinical"),
    lambda rows: rows[-1].update(verdict="complete"),
    lambda rows: rows[0].update(basis_sha256="bad"),
])
def test_reject_malformed_coverage_submissions(mutate):
    p = plan()
    with pytest.raises(ValueError):
        submit(p, "c-one", mutate)


def test_packet_binds_reviewer_and_scope():
    p = plan()
    first, rows = rows_for(p, "s-one")
    with pytest.raises(qual.QualificationError):
        qual.submit(p, p["sha256"], "s-two", first["sha256"], rows)
    altered = spec()
    altered["scope"]["axes"]["timing"] = "different"
    p2 = qual.freeze(altered)
    with pytest.raises(qual.QualificationError):
        qual.submit(p2, p2["sha256"], "s-one", first["sha256"], rows)


def test_resealed_forgery_not_equal_to_retained_report():
    p = plan()
    reviews = all_submissions(p)
    receipt = qual.report(p, p["sha256"], reviews)
    payload = copy.deepcopy(receipt["payload"])
    payload["deployment_authorized"] = True
    forged = qual.seal(qual.REPORT, payload)
    with pytest.raises(qual.QualificationError):
        qual.verify(p, p["sha256"], reviews, forged, receipt["sha256"])
    with pytest.raises(qual.QualificationError):
        qual.verify(p, p["sha256"], reviews, forged, forged["sha256"])


def test_submission_replay_rejects_resealed_role_and_plan_changes():
    p = plan()
    reviews = all_submissions(p)
    for field, value in (("role", "coverage"), ("plan_sha256", d("different"))):
        changed = copy.deepcopy(reviews)
        payload = changed[2]["payload"]
        payload[field] = value
        changed[2] = qual.seal(qual.SUBMISSION, payload)
        with pytest.raises(qual.QualificationError):
            result(p, changed)


def test_duplicate_reviewer_rejected():
    p = plan()
    review = submit(p, "s-one")
    with pytest.raises(qual.QualificationError):
        result(p, [review, review])


def test_submission_order_does_not_change_receipt():
    p = plan()
    reviews = all_submissions(p)
    expected = qual.report(p, p["sha256"], reviews)
    for order in itertools.permutations(reviews):
        assert qual.report(p, p["sha256"], list(order)) == expected


def test_freeze_returns_detached_snapshot():
    s = spec()
    p = qual.freeze(s)
    s["scope"]["axes"]["timing"] = "changed"
    assert p["payload"]["scope"]["axes"]["timing"] != "changed"
    assert qual.report(p, p["sha256"], [])["payload"]["claim_count"] == 2


def test_unicode_offsets_are_python_codepoints_not_bytes():
    s = spec()
    s["response"] = "Å😀"
    s["segments"] = [{"segment_id": "unicode", "start": 0, "end": 2,
                      "claims": [{"claim_id": "a", "start": 0, "end": 2}]}]
    s["pack"]["claims"] = [{"claim_id": "a", "text": "Å😀", "cited_source_ids": ["ref-a"]}]
    p = qual.freeze(s)
    packet = qual.packet(p, p["sha256"], "c-one")
    assert packet["payload"]["tasks"][0]["text"] == "Å😀"
