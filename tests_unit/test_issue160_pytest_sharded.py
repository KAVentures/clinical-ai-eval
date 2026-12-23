"""Sharded runs keep every file, every outcome and any failure."""
from pathlib import Path

import pytest
import yaml

from tools import issue160_integration_gate as gate
from tools import issue160_pytest_event_junit as events
from tools import issue160_pytest_sharded as sharded

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "tests_unit" / "nested").mkdir(parents=True)
    # The child processes import the real plugin from this checkout.
    (root / "tools").symlink_to(ROOT / "tools", target_is_directory=True)
    (root / "caeval").symlink_to(ROOT / "caeval", target_is_directory=True)
    (root / "tests_unit" / "test_a.py").write_text("def test_one(): pass\ndef test_two(): pass\n")
    (root / "tests_unit" / "nested" / "test_b.py").write_text(
        "import pytest\n@pytest.mark.skip\ndef test_three(): pass\n")
    return root


def test_merged_report_equals_the_events_of_every_file(project, tmp_path):
    out = tmp_path / "events.xml"
    assert sharded.run(project, out, 2) == 0
    raw = out.read_bytes()
    assert events._canonical_events(raw) == [
        ("setup", "skipped", "tests_unit/nested/test_b.py"),
        ("call", "passed", "tests_unit/test_a.py"), ("call", "passed", "tests_unit/test_a.py")]


@pytest.mark.parametrize("source", ["def test_bad(): assert False\n", "import does_not_exist\n"])
def test_any_failure_fails_the_run_and_is_retained(project, tmp_path, source, capsys):
    (project / "tests_unit" / "test_c.py").write_text(source)
    out = tmp_path / "events.xml"
    assert sharded.run(project, out, 2) == 1
    assert "FAILED tests_unit/test_c.py" in capsys.readouterr().out
    assert {e[1] for e in events._canonical_events(out.read_bytes())} & {"failed", "error"}


def test_crashed_process_fails_without_a_partial_report(project, tmp_path):
    (project / "tests_unit" / "test_c.py").write_text("import os\ndef test_crash(): os._exit(0)\n")
    out = tmp_path / "events.xml"
    assert sharded.run(project, out, 2) == 1
    assert not out.exists()


def test_noncanonical_shard_refused(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_bytes(b"<testsuites><testsuite name='x' tests='0'/></testsuites>")
    with pytest.raises(gate.GateError):
        sharded.merge([bad])


def test_ci_shards_only_python_39_and_selects_every_file():
    steps = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]["test"]["steps"]
    script = next(s for s in steps if s.get("name") == "Run the full self-test suite")["run"]
    assert 'if [ "${{ matrix.python-version }}" = "3.9" ]' in script
    assert "python -m pytest tests_unit -q" in script
    assert set(sharded.test_files(ROOT)) == {
        p.relative_to(ROOT).as_posix() for p in (ROOT / "tests_unit").rglob("test_*.py")}
