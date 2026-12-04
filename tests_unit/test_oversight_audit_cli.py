"""Local file and command contracts without external credentials."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_audit_cli as cli


def dump(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def invoke(*args):
    return cli.main([str(arg) for arg in args])


def test_full_cli_replay(tmp_path):
    seed = dump(tmp_path / "seed.json", {"seed_hex": "11" * 32})
    commitment = tmp_path / "commitment.json"
    assert invoke("commit-seed", "--seed", seed, "--output", commitment) == 0
    spec = dump(tmp_path / "spec.json", {
        "study_id": "synthetic", "scope_sha256": digest("scope"),
        "endpoint_id": "harm",
        "frame": [{"unit_id": "u%d" % i, "source_sha256": digest(str(i)),
                   "stratum_id": "all", "priority": i,
                   "estimated_review_seconds": 10} for i in range(4)],
        "strata": [{"stratum_id": "all", "sample_size": 2}],
        "discovery_budget": 1,
        "seed_commitment": load(commitment)["seed_commitment"],
        "alpha_basis_points": 500, "ceiling_basis_points": 500,
        "primary_reviewers": ["a", "b"], "adjudicator": "c"})
    plan = tmp_path / "plan.json"
    draw = tmp_path / "draw.json"
    report = tmp_path / "report.json"
    packet = tmp_path / "packet.json"
    assert invoke("freeze", "--spec", spec, "--output", plan) == 0
    plan_args = ("--plan", plan, "--plan-sha256", load(plan)["sha256"])
    assert invoke("draw", *plan_args, "--seed", seed, "--output", draw) == 0
    draw_args = (*plan_args, "--draw", draw, "--draw-sha256", load(draw)["sha256"])
    assert invoke("packet", *draw_args, "--reviewer", "a", "--output", packet) == 0
    assignments = load(packet)["payload"]["assignments"]
    reviews = dump(tmp_path / "reviews.json", [
        {"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
         "reviewer_id": reviewer, "label": "non_event", "duration_seconds": 30,
         "draw_sha256": load(draw)["sha256"]}
        for row in assignments for reviewer in ("a", "b")])
    assert invoke("analyze", *draw_args, "--reviews", reviews, "--output", report) == 0
    assert load(report)["payload"]["audit"]["unknown"] == 0
    assert invoke("verify", *draw_args, "--reviews", reviews, "--report", report,
                  "--report-sha256", load(report)["sha256"]) == 0
    assert invoke("verify", *draw_args, "--reviews", reviews, "--report", report,
                  "--report-sha256", "0" * 64) == 2
    if os.name == "posix":
        assert plan.stat().st_mode & 0o077 == 0


def test_existing_output_never_overwritten(tmp_path):
    seed = dump(tmp_path / "seed.json", {"seed_hex": "12" * 32})
    output = tmp_path / "existing.json"
    output.write_text("original")
    assert invoke("commit-seed", "--seed", seed, "--output", output) == 2
    assert output.read_text() == "original"


@pytest.mark.parametrize("value", ['{"seed_hex":"a","seed_hex":"b"}',
                                   '{"seed_hex": NaN}', 'not json'])
def test_invalid_json_does_not_create_output(tmp_path, value, capsys):
    seed = tmp_path / "secret-path.json"
    seed.write_text(value)
    output = tmp_path / "out.json"
    assert invoke("commit-seed", "--seed", seed, "--output", output) == 2
    assert not output.exists()
    assert "secret-path" not in capsys.readouterr().err


def test_bounded_input(tmp_path, monkeypatch):
    seed = dump(tmp_path / "seed.json", {"seed_hex": "12" * 32})
    monkeypatch.setattr(cli, "MAX_BYTES", 10)
    with pytest.raises(audit.AuditError, match="input"):
        cli._read(seed)


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="no nofollow flag")
def test_symlink_input_rejected(tmp_path):
    seed = dump(tmp_path / "seed.json", {"seed_hex": "12" * 32})
    link = tmp_path / "link.json"
    link.symlink_to(seed)
    with pytest.raises(OSError):
        cli._read(link)


def test_nonregular_input_rejected(tmp_path):
    with pytest.raises((OSError, audit.AuditError)):
        cli._read(tmp_path)
