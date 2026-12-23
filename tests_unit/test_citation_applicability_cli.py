"""Private file/CLI contract, with synthetic fixtures only."""
import json
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as cli
from tests_unit.test_citation_applicability import spec, rows_for


def put(root, name, data):
    path = root / name
    cli.write(path, data)
    return path


def test_cli_end_to_end(tmp_path, capsys):
    tmp_path.chmod(0o700)
    spec_path = put(tmp_path, "spec.json", spec())
    plan_path = tmp_path / "plan.json"
    assert cli.main(["freeze", "--spec", str(spec_path), "--out", str(plan_path)]) == 0
    plan = cli.read(plan_path)
    common = ["--plan", str(plan_path), "--plan-pin", plan["sha256"]]
    submissions = []
    for reviewer in ("c-one", "c-two", "s-one", "s-two"):
        packet_path = tmp_path / (reviewer + "-packet.json")
        assert cli.main(["packet", *common, "--reviewer", reviewer,
                         "--out", str(packet_path)]) == 0
        packet = cli.read(packet_path)
        _, rows = rows_for(plan, reviewer)
        rows_path = put(tmp_path, reviewer+"-rows.json", rows)
        submission_path = tmp_path / (reviewer+"-submission.json")
        assert cli.main(["submit", *common, "--reviewer", reviewer,
                         "--packet-pin", packet["sha256"], "--rows", str(rows_path),
                         "--out", str(submission_path)]) == 0
        submissions.extend(["--submission", str(submission_path)])
    report_path = tmp_path / "report.json"
    assert cli.main(["report", *common, *submissions, "--out", str(report_path)]) == 0
    report = cli.read(report_path)
    assert report["payload"]["all_mapped_claims_reviewed_support"]
    assert cli.main(["verify", *common, *submissions, "--report", str(report_path),
                     "--report-pin", report["sha256"]]) == 0
    assert cli.main(["report", *common, *submissions, "--out", str(report_path)]) == 2
    assert cli.read(report_path) == report
    printed = capsys.readouterr()
    assert "Synthetic" not in printed.out + printed.err
    assert str(tmp_path) not in printed.out + printed.err


@pytest.mark.parametrize("raw", [
    b'{"a": 1, "a": 2}', b'{"a": NaN}', b'{"a": Infinity}',
    b'{"a": {"b": 1, "b": 2}}', b'\xff', b'{',
])
def test_bad_json_rejected(tmp_path, raw):
    p = tmp_path / "input.json"
    p.write_bytes(raw)
    with pytest.raises(ValueError):
        cli.read(p)


def test_input_link_rejected(tmp_path):
    p = tmp_path / "regular.json"
    p.write_text("{}")
    linked = tmp_path / "linked.json"
    try:
        linked.symlink_to(p)
    except OSError:
        pytest.skip("symlink not available")
    with pytest.raises(ValueError):
        cli.read(linked)


def test_exclusive_output_and_permissions(tmp_path):
    tmp_path.chmod(0o700)
    path = put(tmp_path, "receipt.json", {"ok": True})
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        cli.write(path, {"ok": False})
    assert cli.read(path) == {"ok": True}


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode check")
def test_public_destination_rejected(tmp_path):
    parent = tmp_path / "public"
    parent.mkdir()
    parent.chmod(0o755)
    with pytest.raises(ValueError):
        cli.write(parent / "receipt.json", {})
    assert not (parent / "receipt.json").exists()


def test_bounded_reads(tmp_path, monkeypatch):
    path = tmp_path / "big.json"
    path.write_text(json.dumps({"large": "a"*100}))
    monkeypatch.setattr(qual, "MAX_JSON", 20)
    with pytest.raises(ValueError):
        cli.read(path)


def test_wrong_plan_pin_does_not_publish(tmp_path):
    tmp_path.chmod(0o700)
    plan = qual.freeze(spec())
    path = put(tmp_path, "plan.json", plan)
    output = tmp_path / "packet.json"
    assert cli.main(["packet", "--plan", str(path), "--plan-pin", "0"*64,
                     "--reviewer", "c-one", "--out", str(output)]) == 2
    assert not output.exists()
