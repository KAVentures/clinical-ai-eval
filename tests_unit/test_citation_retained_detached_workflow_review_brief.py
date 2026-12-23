"""Human-readable companion preserves aggregate denominators and boundaries."""
import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow_review as review
from caeval import citation_retained_detached_workflow_review_brief as brief
from caeval import citation_retained_detached_workflow_review_cli as cli
from caeval import citation_retained_detached_workflow_cli as dossier_cli
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal
from tests_unit.test_citation_retained_detached_workflow_continuity import sequence, optional_changes
from tests_unit.test_citation_retained_detached_workflow_review_cli import prepared


@pytest.fixture(scope="module")
def summaries(sequence):
    _, current = sequence
    value = review.review(*current)
    overview = brief.brief(*current)
    complete = brief.brief(*current, mode="complete")
    return current, value, overview, complete


def stratum_count(value):
    return sum(len(row["strata"])
               for pair in value["payload"]["by_adjacent_pair"]
               for view in pair["views"]
               for domain in view["domains"]
               for field in ("by_fixed_evaluator_prediction", "by_fixed_policy_route")
               for row in domain[field])


def domain_count(value):
    return sum(len(view["domains"]) for pair in value["payload"]["by_adjacent_pair"] for view in pair["views"])


def test_overview_displays_all_aggregate_rows_and_explicitly_counts_omitted_strata(summaries):
    current, value, overview, complete = summaries
    p = overview["payload"]
    assert p["review_sha256"] == value["sha256"]
    assert p["workflow_index_sha256"] == current[1]
    assert p["workflow_plan_sha256"] == current[3]
    assert p["view_mode"] == "overview"
    assert p["all_declared_pair_and_historical_aggregate_views_displayed"]
    assert p["conditioned_strata_displayed"] == 0
    assert p["conditioned_strata_omitted_from_text"] == stratum_count(value)
    assert p["text"].count("ADJACENT PAIR ") == value["payload"]["adjacent_pair_count"]
    assert p["text"].count("    Planned semantic tasks: ") == domain_count(value)
    assert p["text"].count("    Fixed semantic tasks: ") == sum(len(v["domains"]) for v in value["payload"]["historical_views"])
    assert "RESTRICTED RESEARCH METADATA" in p["text"]
    assert "NOT A CLINICAL DECISION" in p["text"]
    assert "not independent patients" in p["text"]
    assert all(p[k] is False for k in review.FLAGS)


def test_complete_mode_shows_every_conditioned_stratum_without_changing_review(summaries):
    current, value, overview, complete = summaries
    p = complete["payload"]
    assert p["review_sha256"] == overview["payload"]["review_sha256"] == value["sha256"]
    assert p["view_mode"] == "complete"
    assert p["conditioned_strata_displayed"] == stratum_count(value)
    assert p["conditioned_strata_omitted_from_text"] == 0
    assert p["text"].count("Fixed outcome: ") == stratum_count(value)
    assert "Overlapping strata below; never sum across evaluator/policy views." in p["text"]
    assert len(p["text"]) > len(overview["payload"]["text"])


def test_brief_uses_explicit_count_ranges_not_percentages_or_clinical_scores(summaries):
    _, _, overview, _ = summaries
    text = overview["payload"]["text"]
    assert "necessary range | flow range | exact search range | reconciled range | disclosed exact count" in text
    assert "Tasks ever changing label, necessary count range:" in text
    assert "Task-transition instances (not unique tasks):" in text
    assert "Unknown task rosters:" in text
    assert "Current labels:" in text
    assert "Joint aggregate search: not_requested" in text
    assert "Feasible aggregate tables: not established" in text
    assert "clinical safety score:" not in text.lower()
    assert "risk percentage:" not in text.lower()


def test_brief_preserves_protected_partition_labels(summaries):
    _, value, overview, _ = summaries
    text = overview["payload"]["text"]
    if value["payload"]["scope"] == "protected":
        assert "Partition: qualification;" in text
        assert "Partition: external;" in text
        assert "Partition: matched;" not in text
    else:
        assert "Partition: matched;" in text
        assert "Partition: external;" not in text


def test_exact_matrix_display_is_present_only_when_native_change_selected(optional_changes):
    included = brief.brief(*optional_changes["exact"])["payload"]["text"]
    omitted = brief.brief(*optional_changes["none"])["payload"]["text"]
    assert "Disclosed exact matrix (previous label -> current label):" in included
    assert "Native exact matrix comparison: checked_disclosed_matrices" in included
    assert "Disclosed exact matrix (previous label -> current label):" not in omitted
    assert "Native exact matrix comparison: not_supplied" in omitted
    assert "Joint aggregate search: not_selected" in omitted
    assert "not supplied" in omitted


def test_brief_text_is_deterministic_and_verification_mode_bound(summaries):
    current, _, overview, complete = summaries
    assert brief.brief(*current) == overview
    assert brief.verify(*current, overview, overview["sha256"]) == overview
    assert brief.verify(*current, complete, complete["sha256"], mode="complete") == complete
    with pytest.raises(ValueError, match="different dossier or presentation mode"):
        brief.verify(*current, overview, overview["sha256"], mode="complete")


@pytest.mark.parametrize("bad", [None, True, "", "clinical_decision"])
def test_mode_refused_before_any_dossier_replay(sequence, monkeypatch, bad):
    _, current = sequence
    monkeypatch.setattr(review, "review", lambda *a: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="brief mode"):
        brief.brief(*current, mode=bad)


def test_budget_exhaustion_refuses_instead_of_truncating(summaries, monkeypatch):
    _, value, _, _ = summaries
    monkeypatch.setattr(brief, "MAX_TEXT_BYTES", 10)
    with pytest.raises(ValueError, match="text budget"):
        brief._render(value["payload"], "overview")


def test_text_budget_counts_actual_utf8_bytes_and_final_newline(monkeypatch):
    monkeypatch.setattr(brief, "MAX_TEXT_BYTES", 3)
    builder = brief._Text()
    builder.add("å")
    assert builder.finish() == "å\n"
    assert builder.bytes == 3
    with pytest.raises(ValueError, match="text budget"):
        builder.add()


@pytest.mark.parametrize("bad", [True, -1, 1.0, None, "1"])
def test_renderer_does_not_coerce_invalid_counts(bad):
    with pytest.raises(ValueError, match="brief count"):
        brief._count(bad)


@pytest.mark.parametrize("bad", [
    {"lower": 2, "upper": 1}, {"lower": -1, "upper": 1},
    {"lower": True, "upper": 1}, {"lower": 0, "upper": 1.0},
    {"lower": 0, "upper": 1, "extra": False},
])
def test_renderer_does_not_coerce_invalid_intervals(bad):
    with pytest.raises(ValueError):
        brief._range(bad)


def test_resealed_text_change_is_detected_by_full_replay(summaries):
    current, _, overview, _ = summaries
    bad = reseal(overview, lambda p: p.update(text=p["text"] + "Unsupported clinical claim\n"))
    with pytest.raises(ValueError, match="does not reproduce"):
        brief.verify(*current, bad, bad["sha256"])


@pytest.mark.parametrize("flag", review.FLAGS)
def test_authority_cannot_be_promoted_in_resealed_brief(summaries, monkeypatch, flag):
    current, _, overview, _ = summaries
    bad = reseal(overview, lambda p: p.update({flag: True}))
    monkeypatch.setattr(brief, "brief", lambda *a, **kw: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="unestablished authority"):
        brief.verify(*current, bad, bad["sha256"])


def test_cli_brief_and_verify_preserve_private_text_receipt(prepared, tmp_path, capsys):
    current, args, _, _ = prepared
    out = tmp_path / "brief.json"
    assert cli.main(["brief", *args, "--out", str(out)]) == 0
    receipt = private.read_private_file(out)
    assert receipt == brief.brief(*current)
    checked = tmp_path / "checked-brief.json"
    assert cli.main(["verify-brief", *args, "--receipt", str(out), "--receipt-pin", receipt["sha256"],
                     "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == receipt
    output = capsys.readouterr()
    assert "RESTRICTED RESEARCH METADATA" not in output.out + output.err
    assert str(tmp_path) not in output.out + output.err


def test_cli_complete_brief_is_explicit_and_wrong_mode_refuses_before_dossier_access(prepared, tmp_path, monkeypatch):
    current, args, _, _ = prepared
    out = tmp_path / "complete.json"
    assert cli.main(["brief", *args, "--view-mode", "complete", "--out", str(out)]) == 0
    receipt = private.read_private_file(out)
    assert receipt == brief.brief(*current, mode="complete")
    monkeypatch.setattr(dossier_cli, "_read_dossier", lambda *a: pytest.fail("dossier opened"))
    refused = tmp_path / "refused.json"
    assert cli.main(["verify-brief", *args, "--receipt", str(out), "--receipt-pin", receipt["sha256"],
                     "--out", str(refused)]) == 2
    assert not refused.exists()
