"""Integration briefs bind independently retained provider and source observations."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_integration_review_brief as brief
from tools import issue160_provider_roster as provider
from tools import issue160_source_review_packets as packets
from tests_unit.test_issue160_combined_candidate_evidence import prepared, observe, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_provider_roster import raw, snapshot


def build(prepared, *, new_open=False, moved_head=False):
    root, combined_plan, cp, roster, rp = prepared[:5]
    value = observe(prepared)
    ident = combined_plan["payload"]["identity"]
    repo = {"id": ident["repository_id"], "full_name": ident["repository"]}
    items = [raw(row["number"], row["base_commit"], row["head_commit"],
                 title=row["title"], draft=row["draft"], base_ref=row["base_ref"])
             for row in roster["branches"]]
    if moved_head:
        items[0]["head"]["sha"] = "9"*40
    candidate = raw(ident["pr_number"], ident["base_sha"], ident["head_sha"])
    candidate["merge_commit_sha"] = ident["checkout_sha"]
    items.append(candidate)
    if new_open:
        items.append(raw(999, ident["base_sha"], "8"*40))
    for row in items:
        for side in ("base", "head"):
            row[side]["repo"] = dict(repo)
    items.sort(key=lambda row: row["number"])
    exported = {"schema": provider.EXPORT, "repository": repo,
                "before": snapshot(items, ident["base_sha"]),
                "after": snapshot(items, ident["base_sha"]),
                "details": copy.deepcopy(items)}
    ep = provider.export_pin(exported)
    plan = provider.freeze(roster, rp, ident)
    observed = provider.assess(plan, plan["sha256"], roster, rp, exported, ep)
    retained = audit.capture(root, roster, rp)
    packet = packets.capture(root, retained, retained["sha256"], roster, rp)
    return (root, combined_plan, cp, value, value["sha256"], roster, rp,
            plan, plan["sha256"], observed, observed["sha256"], exported, ep,
            retained, retained["sha256"], packet, packet["sha256"])


def test_same_candidate_brief_replays_source_and_provider_without_claiming_native_ci_replay(prepared):
    args = build(prepared)
    report = brief.capture(*args)
    p = report["payload"]
    assert p["combined_observation_sha256"] == args[4]
    assert p["source_roster_sha256"] == args[6]
    assert p["dependency_audit_sha256"] == args[14]
    assert p["source_packet_sha256"] == args[16]
    assert p["provider_observation_sha256"] == args[10]
    assert p["dependency_review_count"] == 2
    assert [r["dependency_pr"] for r in p["dependency_reviews"]] == [1, 2]
    assert p["no_reported_combined_or_provider_blockers"]
    assert p["source_path_review_task_count"] == 0
    assert p["closed_requirement_count"] == 0
    assert all(r["independent_review_required"] for r in p["dependency_reviews"])
    assert all(p[key] is False for key in brief.FLAGS)
    assert brief.verify(report, report["sha256"], *args) == report


def test_new_open_pr_blocks_brief_even_with_complete_combined_observation(prepared):
    p = brief.capture(*build(prepared, new_open=True))["payload"]
    assert p["combined_reported_observation_complete"]
    assert not p["declared_provider_scope_metadata_matches_export"]
    assert not p["no_reported_combined_or_provider_blockers"]
    assert p["unclassified_open_pr_numbers"] == [999]
    assert p["observed_blockers"] == [{"origin": "provider_metadata", "label": "unclassified_open_pr:999"}]
    assert not p["provider_refreshed_roster_proposal"]["independently_approved"]


def test_source_match_does_not_override_provider_head_drift(prepared):
    p = brief.capture(*build(prepared, moved_head=True))["payload"]
    row = p["dependency_reviews"][0]
    assert row["candidate_exact_proposal_observed"]
    assert not row["provider_exact_metadata_observed"]
    assert row["frozen_head"] != row["observed_head"]
    assert "frozen_field_changed:head_commit" in row["provider_metadata_blockers"]
    assert not row["supersession_authorized"]
    assert not p["no_reported_combined_or_provider_blockers"]


def test_missing_archives_retained_separately_from_provider_metadata(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    p = brief.capture(*build(changed))["payload"]
    assert p["declared_provider_scope_metadata_matches_export"]
    assert not p["combined_reported_observation_complete"]
    assert not p["no_reported_combined_or_provider_blockers"]
    assert {row["origin"] for row in p["observed_blockers"]} == {"combined"}
    assert p["observed_blocker_count"] == 3
    assert all(value is None for value in p["archive_report_pins"].values())


@pytest.mark.parametrize("position", [2, 4, 6, 8, 10, 14, 16])
def test_bad_independent_input_pin_refused_before_replay(prepared, monkeypatch, position):
    args = list(build(prepared))
    args[position] = "f"*64
    monkeypatch.setattr(packets, "verify", lambda *a: pytest.fail("source replay under wrong pin"))
    monkeypatch.setattr(provider, "verify", lambda *a: pytest.fail("provider replay under wrong pin"))
    with pytest.raises(ValueError):
        brief.capture(*args)


def test_bad_export_pin_is_refused_before_source_replay(prepared, monkeypatch):
    args = list(build(prepared))
    args[12] = "f"*64
    monkeypatch.setattr(packets, "verify", lambda *a: pytest.fail("source replay under wrong export pin"))
    with pytest.raises(ValueError):
        brief.capture(*args)


@pytest.mark.parametrize("position,edit", [
    (3, lambda p: p.update(plan_sha256="f"*64)),
    (3, lambda p: p["identity"].update(run_attempt=999)),
    (3, lambda p: p["source"].update(dependency_report_sha256="f"*64)),
    (3, lambda p: p.update(core_release_id="f"*64)),
    (9, lambda p: p["identity"].update(pr_number=999)),
    (9, lambda p: p.update(plan_sha256="f"*64)),
    (13, lambda p: p.update(candidate_commit="f"*40)),
    (15, lambda p: p.update(audit_sha256="f"*64)),
    (15, lambda p: p.update(candidate_tree_sha256="f"*64)),
    (15, lambda p: p.update(requirements_closed=True)),
])
def test_cross_candidate_or_authority_reseal_refused(prepared, monkeypatch, position, edit):
    args = list(build(prepared))
    args[position] = reseal(args[position], edit)
    args[position+1] = args[position]["sha256"]
    monkeypatch.setattr(packets, "verify", lambda *a: pytest.fail("inconsistent receipt replayed"))
    monkeypatch.setattr(provider, "verify", lambda *a: pytest.fail("inconsistent receipt replayed"))
    with pytest.raises(ValueError):
        brief.capture(*args)


def test_forged_provider_observation_needs_original_export(prepared):
    args = list(build(prepared))
    args[9] = reseal(args[9], lambda p: p.update(blockers=["forged"]))
    args[10] = args[9]["sha256"]
    with pytest.raises(ValueError, match="does not reproduce"):
        brief.capture(*args)


def test_resealed_brief_does_not_authorize_merge(prepared):
    args = build(prepared)
    report = brief.capture(*args)
    bad = reseal(report, lambda p: p.update(merge_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        brief.verify(bad, bad["sha256"], *args)


def test_cli_brief_exclusive_output_and_replay(prepared, tmp_path, capsys):
    args = build(prepared, new_open=True)
    names = ("combined-plan", "combined-observation", "roster", "provider-plan",
             "provider-observation", "provider-export", "dependency-audit", "source-packet")
    flags = ["--repository", str(args[0])]
    for name, value, pin in zip(names, args[1::2], args[2::2]):
        path = tmp_path / (name+".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    output = tmp_path / "brief.json"
    assert brief.main(["capture", *flags, "--output", str(output)]) == 3
    value = gate.read_json(output)
    replayed = tmp_path / "verified.json"
    assert brief.main(["verify", *flags, "--report", str(output), "--report-sha256",
                       value["sha256"], "--output", str(replayed)]) == 3
    assert gate.read_json(replayed) == value
    assert brief.main(["capture", *flags, "--output", str(output)]) == 2
    assert brief.main(["capture", *flags, "--output", str(args[0] / "forbidden.json")]) == 2
    assert str(args[0]) not in capsys.readouterr().out
