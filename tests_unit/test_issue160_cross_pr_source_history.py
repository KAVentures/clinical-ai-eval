"""Pinned longitudinal candidate handoffs against real synthetic Git history."""
import copy
import subprocess
import sys

import pytest

from tools import issue160_cross_pr_source_history as history
from tools import issue160_cross_pr_source_handoff as handoff
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_cross_pr_source_handoff import scenario
from tests_unit.test_issue160_dependency_branch_audit import branch, commit, git, put


def make_plan(rosters, pairs):
    return history.freeze("sha1", [history._roster_identity(row, audit.pin_roster(row))
                                  for row in rosters], [row["sha256"] for row in pairs])


def pair(root, old, new):
    return handoff.capture(root, old, audit.pin_roster(old), new, audit.pin_roster(new),
                           authorized=True)


@pytest.fixture
def chain(scenario):
    root, old, current = scenario
    git(root, "checkout", "-b", "third", current["candidate_commit"])
    put(root, "common.py", "old proposal\n")
    (root / "additional.py").unlink()
    final = copy.deepcopy(current)
    final["candidate_pr"] = 171
    final["candidate_commit"] = commit(root, "third candidate restores old proposal")
    final["branches"] = [old["branches"][1], current["branches"][0],
                         branch(170, current["main_commit"], current["candidate_commit"])]
    rosters = [old, current, final]
    pairs = [pair(root, a, b) for a, b in zip(rosters, rosters[1:])]
    plan = make_plan(rosters, pairs)
    return root, plan, plan["sha256"], rosters, pairs


def build(chain):
    return history.capture(*chain, authorized=True)


def ledger(value):
    return {row["pr_number"]: row for row in value["payload"]["pr_ledger"]}


def roles(row):
    return [obs["role"] for obs in row["observations"]]


def test_native_three_candidate_history_preserves_omissions_and_role_changes(chain):
    value = build(chain)
    p = value["payload"]
    assert p["observation_count"] == 3 and p["transition_count"] == 2
    assert [row["pr_number"] for row in p["observations"]] == [168, 170, 171]
    assert p["latest_candidate_pr"] == 171
    assert [row["dependency_count"] for row in p["observations"]] == [3, 3, 3]
    assert p["distinct_pr_count"] == 6
    rows = ledger(value)
    assert roles(rows[168]) == ["candidate", "dependency", "not_listed"]
    assert roles(rows[170]) == ["not_listed", "candidate", "dependency"]
    assert roles(rows[171]) == ["not_listed", "not_listed", "candidate"]
    assert roles(rows[1]) == ["dependency", "dependency", "dependency"]
    assert roles(rows[2]) == ["dependency", "not_listed", "dependency"]
    assert roles(rows[4]) == ["dependency", "dependency", "not_listed"]
    assert rows[2]["dependency_reappeared_after_omission"]
    assert rows[2]["observations"][1]["dependency"] is None
    assert rows[2]["observations"][2]["dependency"]["proposal_path_count"] == 1
    assert rows[4]["dependency_omitted_after_observation"]
    assert rows[4]["observations"][0]["dependency"]["empty_proposal"]
    assert rows[168]["dependency_omitted_after_observation"]
    assert p["dependencies_omitted_after_observation"] == 3
    assert p["dependencies_reappeared_after_omission"] == 1
    assert p["closed_dependency_count"] == p["closed_requirement_count"] == 0
    assert all(not p[key] for key in history.FLAGS)
    assert all(row["independent_review_required"] and not row["historical_obligation_resolved"]
               for row in rows.values())
    assert history.verify(value, value["sha256"], *chain, authorized=True) == value
    assert git(chain[0], "status", "--porcelain") == ""


def test_separate_proposal_denominators_across_adjacent_pairs(chain):
    p = build(chain)["payload"]
    first, second = p["transitions"]
    assert first["from_position"] == 0 and first["to_position"] == 1
    assert second["from_position"] == 1 and second["to_position"] == 2
    assert first["candidate_relation"] == second["candidate_relation"] == "forward"
    assert first["candidate_changed_path_count"] == 3
    assert second["candidate_changed_path_count"] == 2
    assert first["previous_proposal_path_matches_lost"] == 1
    assert first["previous_proposal_path_matches_gained"] == 0
    assert first["current_proposal_path_matches_lost"] == 2
    assert first["current_proposal_path_matches_gained"] == 1
    assert second["previous_proposal_path_matches_gained"] == 2
    assert second["previous_proposal_path_matches_lost"] == 0
    assert second["current_proposal_path_matches_lost"] == 2
    assert second["current_proposal_path_matches_gained"] == 1
    assert first["previous_candidate_listed_as_current_dependency"]
    assert second["previous_candidate_listed_as_current_dependency"]
    assert all(row["independent_review_required"] for row in p["transitions"])


def test_latest_role_is_not_latest_approval(chain):
    value = build(chain)
    row = ledger(value)[1]
    assert row["latest_role"] == "dependency"
    assert row["observations"][-1]["dependency"]["all_nonempty_paths_match_candidate"]
    assert not row["historical_obligation_resolved"]
    assert row["independent_review_required"]
    assert row["observations"][1]["dependency"]["candidate_counts"]["matches_fork_base"] == 1
    assert row["observations"][2]["dependency"]["candidate_counts"]["matches_fork_base"] == 0
    assert all(sum(x["count"] for x in item["role_transitions"]) == 2
               for item in ledger(value).values())


def test_same_commit_distinct_candidate_identities_are_legal(chain):
    root, _, _, rosters, _ = chain
    old, new = copy.deepcopy(rosters[0]), copy.deepcopy(rosters[1])
    new["candidate_commit"] = old["candidate_commit"]
    pairs = [pair(root, old, new)]
    plan = make_plan([old, new], pairs)
    p = history.capture(root, plan, plan["sha256"], [old, new], pairs, authorized=True)["payload"]
    assert p["transitions"][0]["candidate_relation"] == "identical"
    assert p["transitions"][0]["candidate_changed_path_count"] == 0
    assert p["observations"][0]["audit_sha256"] != p["observations"][1]["audit_sha256"]
    assert all(not row["ci_transferred"] for row in p["observations"])


def test_pinned_prefix_extension_requires_both_replays(chain):
    root, plan, pin, rosters, pairs = chain
    prior_plan = make_plan(rosters[:2], pairs[:1])
    prior = history.capture(root, prior_plan, prior_plan["sha256"], rosters[:2], pairs[:1], authorized=True)
    inputs = (prior, prior["sha256"], prior_plan, prior_plan["sha256"], plan, pin, root, rosters, pairs)
    receipt, report = history.extend(*inputs, authorized=True)
    p = receipt["payload"]
    assert p["exact_prefix_reproduced"] and p["appended_observation_count"] == 1
    assert p["current_history_sha256"] == report["sha256"]
    assert report == build(chain)
    assert history.verify_extension(receipt, receipt["sha256"], *inputs, authorized=True) == (receipt, report)
    forged = gate.seal(history.EXTENSION, dict(p, historical_review_carried_forward=True))
    with pytest.raises(gate.GateError, match="extension does not reproduce"):
        history.verify_extension(forged, forged["sha256"], *inputs, authorized=True)
    with pytest.raises(gate.GateError, match="append"):
        history.extend(prior, prior["sha256"], prior_plan, prior_plan["sha256"],
                       prior_plan, prior_plan["sha256"], root, rosters[:2], pairs[:1], authorized=True)


@pytest.mark.parametrize("kind", ["duplicate_pr", "duplicate_roster", "duplicate_pair",
                                  "bad_format", "missing_pair", "bad_oid", "boolean_pr"])
def test_plan_rejects_ambiguous_identity(chain, kind):
    p = chain[1]["payload"]
    rows, pins, fmt = copy.deepcopy(p["observations"]), list(p["adjacent_handoff_sha256"]), p["object_format"]
    if kind == "duplicate_pr":
        rows[1]["pr_number"] = rows[0]["pr_number"]
    elif kind == "duplicate_roster":
        rows[1]["roster_sha256"] = rows[0]["roster_sha256"]
    elif kind == "duplicate_pair":
        pins[1] = pins[0]
    elif kind == "bad_format":
        fmt = "sha512"
    elif kind == "missing_pair":
        pins.pop()
    elif kind == "bad_oid":
        rows[1]["candidate_commit"] = "b" * 64
    else:
        rows[1]["pr_number"] = True
    with pytest.raises(gate.GateError):
        history.freeze(fmt, rows, pins)


@pytest.mark.parametrize("kind", ["bad_pin", "reordered_rosters", "reordered_pairs",
                                  "false_authority", "too_many_bytes", "missing_pair",
                                  "wrong_join", "missing_header"])
def test_invalid_preflight_never_reads_native_source(chain, monkeypatch, kind):
    root, plan, pin, rosters, pairs = chain
    rosters, pairs = list(rosters), list(pairs)
    allowed = True
    if kind == "bad_pin":
        pin = "0" * 64
    elif kind == "reordered_rosters":
        rosters.reverse()
    elif kind == "reordered_pairs":
        pairs.reverse()
    elif kind == "false_authority":
        allowed = 1
    elif kind == "too_many_bytes":
        monkeypatch.setattr(history, "MAX_TOTAL_INPUT_BYTES", 1)
    elif kind == "missing_pair":
        pairs.pop()
    else:
        payload = copy.deepcopy(pairs[0]["payload"])
        if kind == "wrong_join":
            payload["current"]["pr"] = 999
        else:
            del payload["current"]
        pairs[0] = gate.seal(handoff.SCHEMA, payload)
        plan = make_plan(rosters, pairs)
        pin = plan["sha256"]
    def unexpected(*a, **k):
        pytest.fail("native Git replay must not run")
    monkeypatch.setattr(handoff, "_capture_components", unexpected)
    with pytest.raises(gate.GateError):
        history.capture(root, plan, pin, rosters, pairs, authorized=allowed)


@pytest.mark.parametrize("kind", ["role", "omission", "audit", "transition", "approval", "closure", "latest"])
def test_resealed_history_cannot_remove_prior_obligations(chain, kind):
    value = build(chain)
    p = copy.deepcopy(value["payload"])
    if kind == "role":
        p["pr_ledger"][0]["observations"][0]["role"] = "not_listed"
    elif kind == "omission":
        p["pr_ledger"].pop()
    elif kind == "audit":
        p["observations"][1]["audit_sha256"] = "0" * 64
    elif kind == "transition":
        p["transitions"][0]["previous_proposal_path_matches_lost"] = 0
    elif kind == "approval":
        p["historical_candidate_approved"] = True
    elif kind == "closure":
        p["closed_dependency_count"] = 1
    else:
        p["latest_candidate_pr"] = 168
    forged = gate.seal(history.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        history.verify(forged, forged["sha256"], *chain, authorized=True)
    with pytest.raises(gate.GateError):
        history.verify(forged, value["sha256"], *chain, authorized=True)


def test_full_pair_replay_refuses_resealed_nonidentity_mutation(chain):
    root, _, _, rosters, pairs = chain
    pairs = list(pairs)
    payload = copy.deepcopy(pairs[1]["payload"])
    payload["historical_review_transferred"] = True
    pairs[1] = gate.seal(handoff.SCHEMA, payload)
    plan = make_plan(rosters, pairs)
    with pytest.raises(gate.GateError, match="handoff does not reproduce"):
        history.capture(root, plan, plan["sha256"], rosters, pairs, authorized=True)


def test_input_directory_is_exact_and_cli_outputs_are_exclusive(chain, tmp_path):
    root, plan, pin, rosters, pairs = chain
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    for prefix, rows in (("roster", rosters), ("handoff", pairs)):
        for i, row in enumerate(rows):
            gate.write_json(inputs / ("%s-%02d.json" % (prefix, i)), row)
    plan_path = tmp_path / "plan.json"
    gate.write_json(plan_path, plan)
    result, replay = tmp_path / "result.json", tmp_path / "replay.json"
    common = ["--repository", str(root), "--plan", str(plan_path), "--plan-sha256", pin,
              "--input-directory", str(inputs)]
    def run(action, target, *extra):
        return subprocess.run([sys.executable, "-m", "tools.issue160_cross_pr_source_history",
                               action, *common, "--output", str(target), *extra],
                              capture_output=True, text=True, check=False)
    assert run("capture", result).returncode == 2
    assert run("capture", inputs / "unexpected.json", "--confirm-private-custody").returncode == 2
    extra = inputs / "extra.json"
    gate.write_json(extra, {})
    assert run("capture", result, "--confirm-private-custody").returncode == 2
    extra.unlink()
    first = run("capture", result, "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    digest = first.stdout.strip()
    assert digest == gate.read_json(result)["sha256"]
    assert run("capture", result, "--confirm-private-custody").returncode == 2
    assert run("verify", replay, "--confirm-private-custody").returncode == 2
    second = run("verify", replay, "--confirm-private-custody",
                 "--report", str(result), "--report-sha256", digest)
    assert second.returncode == 0, second.stderr
    assert replay.read_bytes() == result.read_bytes()
