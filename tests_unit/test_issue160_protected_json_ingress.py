"""Synthetic regression at protected JSON ingestion boundaries."""
import json
import os

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_audit_cli as legacy
from caeval import oversight_replay_io as restricted


READERS = (legacy._read, restricted.read)


@pytest.fixture
def input_file(tmp_path):
    path = tmp_path / "synthetic.json"
    path.touch(mode=0o600)
    return path


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999",
                                     "-1E+999", "9.99e308", "-9.99e308"])
@pytest.mark.parametrize("template", ["{}", '{{"value":{}}}', '[{{"nested":[{}]}}]'])
def test_nonfinite_numeric_literals_rejected_at_ingress(input_file, reader, literal, template):
    input_file.write_text(template.format(literal), encoding="ascii")
    with pytest.raises(audit.AuditError, match="nonfinite JSON value"):
        reader(input_file)


@pytest.mark.parametrize("reader", READERS)
def test_finite_values_and_integer_types_preserved(input_file, reader):
    input_file.write_bytes(b'{"max":1.7976931348623157e308,"min":5e-324,"zero":-0.0,"n":17,"b":true}')
    value = reader(input_file)
    assert value == json.loads(input_file.read_bytes())
    assert type(value["n"]) is int and type(value["b"]) is bool
    assert type(value["zero"]) is float
    assert str(value["zero"]) == "-0.0"


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("raw", [b'{"x":1,"x":2}', b'{"a":[{"x":1,"x":2}]}',
                                 b'{"x":1,"\\u0078":2}'])
def test_nested_and_escaped_duplicate_keys_rejected(input_file, reader, raw):
    input_file.write_bytes(raw)
    with pytest.raises(audit.AuditError, match="duplicate JSON key"):
        reader(input_file)


@pytest.mark.parametrize("reader", READERS)
def test_fdopen_failure_closes_real_descriptor(input_file, reader, monkeypatch):
    input_file.write_bytes(b'{}')
    captured = []

    def fail(fd, mode):
        assert mode == "rb"
        os.fstat(fd)
        captured.append(fd)
        raise OSError("synthetic fdopen failure")

    with monkeypatch.context() as patch:
        patch.setattr(legacy.os, "fdopen", fail)
        with pytest.raises(OSError, match="synthetic fdopen failure"):
            reader(input_file)
        assert len(captured) == 1
        with pytest.raises(OSError):
            os.fstat(captured[0])
    assert reader(input_file) == {}


@pytest.mark.parametrize("limit", [0, -1, True, False, None, 1.5, "10"])
def test_invalid_restricted_byte_limit_rejected_before_io(tmp_path, limit, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("invalid limit reached file open")

    monkeypatch.setattr(legacy, "_open_input", forbidden)
    with pytest.raises(audit.AuditError, match="invalid restricted replay byte limit"):
        restricted.read(tmp_path / "absent", max_bytes=limit)


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_exact_byte_limit_boundary(input_file, reader, delta, monkeypatch):
    raw = b'{"ok":true}'
    input_file.write_bytes(raw)
    limit = len(raw) + delta
    if reader is legacy._read:
        monkeypatch.setattr(legacy, "MAX_BYTES", limit)
        call = lambda: reader(input_file)
    else:
        call = lambda: reader(input_file, max_bytes=limit)
    if delta < 0:
        with pytest.raises(audit.AuditError):
            call()
    else:
        assert call() == {"ok": True}


def test_cli_overflow_refusal_is_private_and_does_not_publish(input_file, tmp_path, capsys):
    input_file.write_bytes(b'{"seed_hex":1e999}')
    output = tmp_path / "output.json"
    assert legacy.main(["commit-seed", "--seed", str(input_file),
                        "--output", str(output)]) == 2
    result = capsys.readouterr()
    assert result.out == ""
    assert result.err == "Protected audit operation rejected or failed.\n"
    assert not output.exists()


@pytest.mark.parametrize("raw", [
    b'{"value":1e999}',
    b'{"nested":[-1e999]}',
    b'{"value":NaN}',
    b'{"value":Infinity}',
    b'{"a":1,"a":2}',
    b'{"a":1,"\\u0061":2}',
    b'{"a":"\xff"}',
])
def test_canonical_ledger_ingress_wraps_invalid_encoding(raw):
    from caeval import oversight_study_ledger as ledger

    with pytest.raises(ledger.LedgerError, match="invalid ledger event encoding"):
        ledger._load(raw)


@pytest.mark.parametrize("raw", [
    b'{"value":1.0e0}',
    b'{"value": 1.0}',
    b'{"value":1e-999}',
    b'{"z":0,"a":1}',
])
def test_canonical_ledger_keeps_exact_byte_rejection(raw):
    from caeval import oversight_study_ledger as ledger

    with pytest.raises(ledger.LedgerError, match="noncanonical ledger event"):
        ledger._load(raw)


def test_canonical_ledger_accepts_its_own_finite_serialization():
    from caeval import oversight_study_ledger as ledger

    value = {"a": [1.0, -0.0, 5e-324, 1.7976931348623157e308],
             "b": "synthetic \u03b1"}
    raw = audit._canonical(value)
    assert ledger._load(raw) == value
    assert audit._canonical(ledger._load(raw)) == raw
