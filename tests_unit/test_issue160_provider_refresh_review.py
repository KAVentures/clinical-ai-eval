"""Provider refresh must reproduce both provider metadata and actual source task context."""
import copy
from pathlib import Path
import subprocess
import sys

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_dependency_roster_transition as transition
from tools import issue160_integration_gate as gate
from tools import issue160_provider_refresh_review as refresh
from tools import issue160_provider_roster as provider
from tools import issue160_source_review_packets as packets
from tests_unit.test_issue160_citation_traceability import reseal
from tests_unit.test_issue160_dependency_branch_audit import branch, commit, git, put, roster
from tests_unit.test_issue160_dependency_roster_transition import refreshed, start
from tests_unit.test_issue160_provider_roster import IDENTITY, REPO, raw, snapshot


def provider_inputs(root, old, current, *, omitted_merged=False):
    """Build a stable synthetic provider observation of one frozen candidate."""
    old, current = copy.deepcopy(old), copy.deepcopy(current)
    old["candidate_pr"] = current["candidate_pr"] = 168
    # Provider refresh is scoped to one tested candidate, not an arbitrary
    # promotion of a newer source checkout. Keep the candidate fixed here.
    old["main_commit"] = current["main_commit"]
    old["candidate_commit"] = current["candidate_commit"]
    main, head = old["main_commit"], old["candidate_commit"]
    tree = git(root, "rev-parse", head + "^{tree}")
    checkout = git(root, "commit-tree", tree, "-p", main, "-p", head, "-m", "synthetic checkout")
    identity = dict(IDENTITY, base_sha=main, head_sha=head, checkout_sha=checkout, checkout_tree_sha=tree)
    pin = audit.pin_roster(old)
    plan = provider.freeze(old, pin, identity)
    candidate = raw(168, main, head, title="Synthetic candidate", draft=True)
    candidate["merge_commit_sha"] = checkout
    def pr(row, **kwargs):
        return raw(row["number"], row["base_commit"], row["head_commit"],
                   title=row["title"], draft=row["draft"], base_ref=row["base_ref"], **kwargs)
    active = [pr(row) for row in current["branches"]] + [candidate]
    active.sort(key=lambda row: row["number"])
    current_numbers = {row["number"] for row in current["branches"]}
    omitted = [pr(row, state="closed", merged=omitted_merged)
               for row in old["branches"] if row["number"] not in current_numbers]
    if omitted_merged:
        for row in omitted:
            row["merge_commit_sha"] = head
    export = {"schema": provider.EXPORT, "repository": dict(REPO),
              "before": snapshot(active, main), "after": snapshot(active, main),
              "details": copy.deepcopy(active + omitted)}
    ep = provider.export_pin(export)
    report = provider.assess(plan, plan["sha256"], old, pin, export, ep)
    proposed = report["payload"]["refreshed_roster_proposal"]
    assert proposed is not None
    return (root, old, pin, plan, plan["sha256"], report, report["sha256"],
            export, ep, proposed["roster"], proposed["roster_sha256"])


@pytest.fixture
def ready_refresh(refreshed):
    return provider_inputs(*refreshed, omitted_merged=True)


def capture(args):
    return refresh.capture(*args, authorized=True)


def branches(value):
    return {row["dependency_pr"]: row for row in value["payload"]["branch_review_links"]}


def links(row):
    return {link["path"]: link for link in row["path_review_links"]}


def test_provider_refresh_reproduces_canonical_source_audits_and_task_ids(ready_refresh):
    root, old, op, plan, pp, report, rp, export, ep, new, np = ready_refresh
    value = capture(ready_refresh)
    p = value["payload"]
    before, after = audit.capture(root, old, op), audit.capture(root, new, np)
    before_packets, after_packets = packets._project(before), packets._project(after)
    delta = transition.capture(root, old, op, new, np)
    assert p["provider_plan_sha256"] == pp
    assert p["provider_report_sha256"] == rp
    assert p["provider_export_sha256"] == ep
    assert p["identity"] == report["payload"]["identity"]
    assert p["previous_roster_sha256"] == op
    assert p["proposed_roster_sha256"] == np
    assert p["dependency_roster_transition_sha256"] == delta["sha256"]
    assert p["previous_source_audit_sha256"] == before["sha256"]
    assert p["proposed_source_audit_sha256"] == after["sha256"]
    assert p["previous_source_review_packets_sha256"] == before_packets["sha256"]
    assert p["proposed_source_review_packets_sha256"] == after_packets["sha256"]
    assert p["provider_metadata_blockers"] == report["payload"]["blockers"]
    assert p["newly_listed_pr_numbers"] == [3]
    assert p["no_longer_listed_pr_numbers"] == [2]
    assert p["previous_branch_count"] == p["proposed_branch_count"] == 3
    assert p["distinct_branch_count"] == 4
    assert p["source_transition_changed_reference_count"] == delta["payload"]["expanded_changed_source_reference_count"]
    all_links = [link for row in p["branch_review_links"] for link in row["path_review_links"]]
    assert p["linked_path_reference_count"] == len(all_links)
    assert sum(p["previous_review_link_state_counts"].values()) == len(all_links)
    assert sum(p["current_review_link_state_counts"].values()) == len(all_links)
    for row in p["branch_review_links"]:
        n = row["dependency_pr"]
        if row["previous_branch_review_task_id"] is not None:
            assert row["previous_branch_review_task_id"] == packets._branch_task_id(before["sha256"], n)
        if row["current_branch_review_task_id"] is not None:
            assert row["current_branch_review_task_id"] == packets._branch_task_id(after["sha256"], n)
        for link in row["path_review_links"]:
            for side, source in (("previous", before), ("current", after)):
                context = link[side + "_review_link"]
                if context["state"] == "specific_path_task":
                    assert context["specific_path_task_id"] == packets._path_task_id(source["sha256"], n, link["path"])
                    assert context["source_task_id"] == context["specific_path_task_id"]
                elif context["state"] != "branch_not_in_roster":
                    assert context["source_task_id"] == context["branch_review_task_id"]
                else:
                    assert context["source_task_id"] is None
            assert link["prior_review_carried_forward"] is False
    assert p["provider_report_reproduced_from_retained_export"]
    assert p["local_source_audits_reproduced"]
    assert p["source_review_packet_projections_reproduced"]
    assert p["closed_dependency_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in refresh.FLAGS)
    assert refresh.verify(value, value["sha256"], *ready_refresh, authorized=True) == value
    assert git(root, "status", "--porcelain") == ""


def test_exact_tip_backport_links_to_current_branch_only_without_closing_other_paths(ready_refresh):
    first = branches(capture(ready_refresh))[1]
    assert first["head_relation"] == "forward"
    assert first["all_nonempty_tip_delta_paths_match_current_candidate"]
    assert not first["all_nonempty_current_proposed_paths_match_candidate"]
    by_path = links(first)
    for path in ("new.py", "delete.py"):
        link = by_path[path]
        assert link["previous_review_link"]["state"] == "branch_context_only_outside_proposal"
        assert not link["previous_review_link"]["path_proposed"]
        assert link["current_review_link"]["state"] == "branch_review_only"
        assert link["current_review_link"]["path_proposed"]
        assert link["specific_task_transition"] == "no_specific_task"
        assert link["source_transition_path_sha256"] is not None
    # The prior candidate already had a reverted base.py; the changed
    # dependency head changes its exact specific review context too.
    assert by_path["base.py"]["previous_review_link"]["state"] == "specific_path_task"
    assert by_path["base.py"]["current_review_link"]["state"] == "specific_path_task"
    assert by_path["base.py"]["specific_task_transition"] == "changed_context"
    assert by_path["base.py"]["source_transition_path_sha256"] is None
    assert first["independent_review_required"]


def test_removed_dependency_is_historical_even_if_provider_reports_merged(ready_refresh):
    p = capture(ready_refresh)["payload"]
    omitted = next(row for row in p["branch_review_links"] if row["dependency_pr"] == 2)
    assert omitted["historical_scope_only"]
    assert omitted["current_branch_review_task_id"] is None
    assert omitted["previous_branch_review_task_id"] is not None
    assert omitted["previous_specific_path_task_count"] == 1
    assert omitted["current_specific_path_task_count"] == 0
    link = links(omitted)["omitted.py"]
    assert link["specific_task_transition"] == "no_longer_specific_task"
    assert link["previous_review_link"]["state"] == "specific_path_task"
    assert link["current_review_link"]["state"] == "branch_not_in_roster"
    assert link["current_review_link"]["source_task_id"] is None
    assert not omitted["dependency_closed"]
    assert not p["refreshed_roster_adopted"]
    assert "dependency:2:declared_dependency_not_open" in p["provider_metadata_blockers"]


def test_new_dependency_can_create_path_task_on_unchanged_existing_proposal(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "first")
    put(root, "shared.py", "same proposal\n")
    first = commit(root, "first")
    git(root, "checkout", "-b", "second", base)
    put(root, "shared.py", "same proposal\n")
    second = commit(root, "same bytes different commit")
    old = roster(base, first, [branch(1, base, first)])
    new = roster(base, first, [branch(1, base, first), branch(2, base, second)])
    args = provider_inputs(root, old, new)
    value = capture(args)
    row = branches(value)[1]
    assert row["head_relation"] == "identical"
    assert row["tip_delta_path_count"] == 0
    assert row["previous_specific_path_task_count"] == 0
    assert row["current_specific_path_task_count"] == 1
    link = links(row)["shared.py"]
    assert link["source_transition_path_sha256"] is None
    assert link["source_transition_reasons"] == []
    assert link["specific_task_transition"] == "new_specific_task"
    assert link["previous_review_link"]["state"] == "branch_review_only"
    assert link["current_review_link"]["state"] == "specific_path_task"
    assert "shared_proposal_path" in link["current_specific_review_reasons"]
    assert value["payload"]["source_task_context_only_link_count"] == 1


def test_disappearing_overlap_does_not_close_prior_specific_review(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "first")
    put(root, "shared.py", "same proposal\n")
    first = commit(root, "first")
    git(root, "checkout", "-b", "second", base)
    put(root, "shared.py", "same proposal\n")
    second = commit(root, "second")
    old = roster(base, first, [branch(1, base, first), branch(2, base, second)])
    new = roster(base, first, [branch(1, base, first)])
    link = links(branches(capture(provider_inputs(root, old, new)))[1])["shared.py"]
    assert link["source_transition_path_sha256"] is None
    assert link["specific_task_transition"] == "no_longer_specific_task"
    assert link["current_review_link"]["state"] == "branch_review_only"
    assert link["previous_review_link"]["state"] == "specific_path_task"
    assert link["independent_review_required"]
    assert link["prior_review_carried_forward"] is False


def test_fork_change_withdraws_path_proposal_but_branch_context_remains(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "dependency")
    put(root, "base.py", "changed\n")
    first = commit(root, "first")
    put(root, "shared.py", "later\n")
    head = commit(root, "later")
    old = roster(base, head, [branch(1, base, head)])
    new = roster(base, head, [branch(1, first, head, base_ref="stacked")])
    link = links(branches(capture(provider_inputs(root, old, new)))[1])["base.py"]
    assert link["proposal_transition"] == "withdrawn"
    assert link["previous_review_link"]["state"] == "branch_review_only"
    assert link["current_review_link"]["state"] == "branch_context_only_outside_proposal"
    assert link["current_review_link"]["source_task_id"] == link["current_review_link"]["branch_review_task_id"]
    assert link["current_review_link"]["specific_path_task_id"] is None


@pytest.mark.parametrize("index", [2, 4, 6, 8, 10])
def test_every_independent_pin_checked_before_git_access(ready_refresh, monkeypatch, index):
    args = list(ready_refresh)
    args[index] = "f"*64
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("wrong refresh pin reached Git"))
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("kind", ["narrowed", "head", "scope_note", "metadata"])
def test_explicit_refreshed_roster_cannot_silently_change_provider_proposal(ready_refresh, monkeypatch, kind):
    args = list(ready_refresh)
    proposed = copy.deepcopy(args[9])
    if kind == "narrowed":
        proposed["branches"].pop()
    elif kind == "head":
        proposed["branches"][0]["head_commit"] = "a"*40
    elif kind == "scope_note":
        proposed["scope_note"] = "Different explicit proposal"
    else:
        proposed["branches"][0]["draft"] = not proposed["branches"][0]["draft"]
    args[9:11] = [proposed, audit.pin_roster(proposed)]
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("substituted refresh reached Git"))
    with pytest.raises(ValueError, match="refreshed roster pin differs"):
        capture(args)


def test_unstable_retained_provider_export_cannot_supply_a_refresh(ready_refresh, monkeypatch):
    args = list(ready_refresh)
    export = copy.deepcopy(args[7])
    export["details"][0]["title"] = "Changed between reads"
    pin = provider.export_pin(export)
    report = provider.assess(args[3], args[4], args[1], args[2], export, pin)
    assert report["payload"]["refreshed_roster_proposal"] is None
    args[5:9] = [report, report["sha256"], export, pin]
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("unstable provider refresh reached Git"))
    with pytest.raises(ValueError, match="stable provider refresh proposal unavailable"):
        capture(args)


def test_private_authorization_and_resealed_provider_authority(ready_refresh, monkeypatch):
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid authority reached Git"))
    with pytest.raises(ValueError, match="authorization"):
        refresh.capture(*ready_refresh)
    args = list(ready_refresh)
    changed = reseal(args[5], lambda p: p["refreshed_roster_proposal"].update(independently_approved=True))
    args[5:7] = [changed, changed["sha256"]]
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("kind", ["authority", "task", "branch", "scope"])
def test_resealed_refresh_cannot_promote_or_reassign_review(ready_refresh, kind):
    value = capture(ready_refresh)
    def edit(p):
        if kind == "authority":
            p["refreshed_roster_adopted"] = True
        elif kind == "task":
            p["branch_review_links"][0]["path_review_links"][0]["current_review_link"]["source_task_id"] = "f"*64
        elif kind == "branch":
            p["branch_review_links"].pop()
        else:
            p["proposed_roster_sha256"] = "f"*64
    altered = reseal(value, edit)
    with pytest.raises(ValueError, match="does not reproduce"):
        refresh.verify(altered, altered["sha256"], *ready_refresh, authorized=True)


def test_cli_replays_provider_refresh_without_writing_to_source(ready_refresh, tmp_path):
    root, old, op, plan, pp, report, rp, export, ep, proposed, np = ready_refresh
    args = ["--repository", str(root), "--confirm-private-custody"]
    for name, value, pin in (("previous-roster", old, op), ("provider-plan", plan, pp),
                             ("provider-report", report, rp), ("provider-export", export, ep),
                             ("proposed-roster", proposed, np)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        args += ["--" + name, str(path), "--" + name + "-sha256", pin]
    out = tmp_path / "refresh.json"
    assert refresh.main(["capture", *args, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(ready_refresh)
    verified = tmp_path / "checked.json"
    assert refresh.main(["verify", *args, "--report", str(out), "--report-sha256", value["sha256"],
                         "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    assert refresh.main(["capture", *args, "--output", str(out)]) == 2
    assert refresh.main(["capture", *args, "--output", str(root / "forbidden.json")]) == 2
    assert git(root, "status", "--porcelain") == ""



def test_refresh_reuses_shared_native_audit_components(ready_refresh, monkeypatch):
    expected = capture(ready_refresh)
    original = transition.capture_components
    seen = []

    def counted(*args, **kwargs):
        seen.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(transition, "capture_components", counted)
    monkeypatch.setattr(audit, "capture", lambda *a, **k: pytest.fail("duplicate canonical Git audit read"))
    assert capture(ready_refresh) == expected
    assert seen == [1]
