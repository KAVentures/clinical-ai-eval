"""Cross-version evidence JSON and stable archive-file read boundary tests."""
import hashlib
import io
import os
import zipfile

import pytest

from tools import issue160_integration_gate as gate


@pytest.mark.parametrize("value", [None, False, True, 0, -1, 123, 1.25, 1e308,
                                   "synthetic", {"a": [1, 2, {"b": "✓"}]}])
def test_decode_json_preserves_ordinary_json(value):
    raw = gate.canonical(value)
    assert gate.canonical(gate.decode_json(raw, len(raw))) == raw


@pytest.mark.parametrize("raw", [
    b'{"a":1,"a":2}', b'{"a":{"b":1,"b":2}}', b'NaN', b'Infinity',
    b'-Infinity', b'1e9999', b'-1e9999', b'{"x":[1e9999]}',
    b'\xff', b'', b'{"unclosed":', b'{}{}', b'[' * 5000 + b']' * 5000,
])
def test_malformed_nonfinite_and_ambiguous_json_refused(raw):
    with pytest.raises(gate.GateError):
        gate.decode_json(raw, len(raw))


@pytest.mark.parametrize("raw", [b'1' * 4301, b'-' + b'1' * 4301,
                                b'0.' + b'1' * 4300,
                                b'1e' + b'0' * 4300])
def test_json_number_token_length_bounded_before_conversion(raw):
    with pytest.raises(gate.GateError, match="invalid JSON"):
        gate.decode_json(raw, len(raw))


def test_json_numeric_boundary():
    raw = b'1' * gate.MAX_JSON_NUMBER_CHARS
    assert gate.decode_json(raw, len(raw)) == int(raw)
    assert gate.decode_json(b'-' + raw, len(raw) + 1) == -int(raw)
    assert gate.decode_json(b'1e308', 5) == 1e308


@pytest.mark.parametrize("limit", [0, -1, True, 1.0, None])
def test_invalid_json_byte_budget_refused(limit):
    with pytest.raises(gate.GateError):
        gate.decode_json(b'1', limit)


def test_json_byte_budget_and_file_reader(tmp_path):
    raw = b'{"a":1}'
    with pytest.raises(gate.GateError):
        gate.decode_json(raw, len(raw) - 1)
    target = tmp_path / "input.json"
    target.write_bytes(raw)
    assert gate.read_json(target) == {"a": 1}
    target.write_bytes(b'1e9999')
    with pytest.raises(gate.GateError):
        gate.read_json(target)


def archive(items):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as out:
        for name, raw in items:
            out.writestr(name, raw)
    return stream.getvalue()


@pytest.mark.parametrize("consumer", ["installed", "citation", "payload"])
@pytest.mark.parametrize("invalid", [b'{"x":1e9999}', b'{"x":1,"x":2}', b'1' * 4301])
def test_provider_archive_json_decoders_share_strict_contract(consumer, invalid):
    from tools import issue160_ci_evidence as ci
    from tools import issue160_citation_ci_evidence as citation
    from tools import issue160_payload_receipts as payload

    if consumer == "payload":
        raw = archive([(payload.REPORT_NAMES[0], invalid)])
        decode = payload.read_archive
    else:
        raw = archive([("manifest.json", invalid), ("report.json", b'{}')])
        decode = ci._read_archive if consumer == "installed" else citation._archive
    with pytest.raises(gate.GateError):
        decode(raw, hashlib.sha256(raw).hexdigest())


@pytest.mark.parametrize("invalid", [b'1e9999', b'{"a":1,"a":2}', b'1' * 4301])
def test_private_replay_and_stage_json_refuse_ambiguous_numbers(invalid):
    from tools import issue160_private_combined_replay as bundle
    from tools import issue160_installed_acceptance as acceptance

    for decode in (bundle._json, acceptance._json):
        with pytest.raises(gate.GateError):
            decode(invalid)


@pytest.mark.parametrize("consumer", ["installed", "citation", "payload"])
@pytest.mark.parametrize("kind", ["replace", "rewrite", "unlink"])
def test_direct_archive_file_read_refuses_mutation(tmp_path, monkeypatch, consumer, kind):
    from tools import issue160_ci_evidence as ci
    from tools import issue160_citation_ci_evidence as citation
    from tools import issue160_payload_receipts as payload

    read = {"installed": ci._archive_bytes, "citation": citation.archive_bytes,
            "payload": payload.archive_bytes}[consumer]
    target = tmp_path / "evidence.zip"
    target.write_bytes(b"fixture")
    assert read(target) == b"fixture"
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"fixture")
    original = os.fstat
    initial = target.stat()
    visits = []

    def interrupted(fd):
        observed = original(fd)
        if (observed.st_dev, observed.st_ino) == (initial.st_dev, initial.st_ino):
            visits.append(True)
            if len(visits) == 2:
                if kind == "replace":
                    replacement.replace(target)
                elif kind == "rewrite":
                    target.write_bytes(b"changed")
                    os.utime(target, ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000))
                else:
                    target.unlink()
                return original(fd)
        return observed

    with monkeypatch.context() as m:
        m.setattr(os, "fstat", interrupted)
        with pytest.raises(gate.GateError):
            read(target)
    assert len(visits) == 2


@pytest.mark.parametrize("opening,closing", [(b"[", b"]"), (b'{"x":', b"}")])
def test_nesting_boundary_independent_of_runtime_recursion_setting(opening, closing):
    import sys
    depth = gate.MAX_JSON_NESTING
    ordinary = opening * depth + b"0" + closing * depth
    excessive = opening * (depth + 1) + b"0" + closing * (depth + 1)
    original = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(max(original, depth * 20))
        assert gate.decode_json(ordinary, len(ordinary)) is not None
        with pytest.raises(gate.GateError) as error:
            gate.decode_json(excessive, len(excessive))
        assert "nesting exceeds limit" in str(error.value.__cause__)
    finally:
        sys.setrecursionlimit(original)


@pytest.mark.parametrize("value", [
    "[" * 1000, "}" * 1000, '"' + "[" * 1000, "\\" + '"' + "{" * 1000,
    "\\\\" + '"' + "]" * 1000, "Unicode ✓ [ ] { }",
    {"quote": '"', "slash": "\\", "many": ["[" * 1000, "\\" * 1000]},
])
def test_json_structure_scanner_does_not_count_quoted_or_escaped_bytes(value):
    raw = gate.canonical(value)
    assert gate.decode_json(raw, len(raw)) == value


@pytest.mark.parametrize("value", [
    [0, 0, 0], {"a": 0, "b": 0, "c": 0}, [[0, 0, 0], [1, 2, 3]],
    {"a": {"b": 0, "c": 0, "d": 0}},
])
def test_container_width_limit_accepts_exact_bound(value, monkeypatch):
    monkeypatch.setattr(gate, "MAX_JSON_CONTAINER_ITEMS", 3)
    raw = gate.canonical(value)
    assert gate.decode_json(raw, len(raw)) == value


@pytest.mark.parametrize("value", [
    [0, 0, 0, 0], {"a": 0, "b": 0, "c": 0, "d": 0},
    {"outer": [1, 2, 3, 4]}, [{"a": 1, "b": 2, "c": 3, "d": 4}],
])
def test_container_width_rejected_before_native_decoder(value, monkeypatch):
    monkeypatch.setattr(gate, "MAX_JSON_CONTAINER_ITEMS", 3)
    raw = gate.canonical(value)
    monkeypatch.setattr(gate.json, "loads", lambda *a, **k: pytest.fail("overwide JSON decoded"))
    with pytest.raises(gate.GateError) as error:
        gate.decode_json(raw, len(raw))
    assert "container item limit" in str(error.value.__cause__)


@pytest.mark.parametrize("raw,budget", [
    (b"[]", 1), (b"[0,0]", 2), (b'{"x":0}', 2),
    (b'[{"x":0},{"y":0}]', 6), (b'{"a":[0,0],"b":{}}', 7),
    (b'{"x":"[[[{{{,,,:::]]]}}}"}', 2),
])
def test_aggregate_structure_exact_budget(raw, budget, monkeypatch):
    monkeypatch.setattr(gate, "MAX_JSON_STRUCTURAL_TOKENS", budget)
    assert gate.decode_json(raw, len(raw)) == gate.json.loads(raw)
    monkeypatch.setattr(gate, "MAX_JSON_STRUCTURAL_TOKENS", budget - 1)
    monkeypatch.setattr(gate.json, "loads", lambda *a, **k: pytest.fail("overbudget JSON decoded"))
    with pytest.raises(gate.GateError) as error:
        gate.decode_json(raw, len(raw))
    assert "aggregate limit" in str(error.value.__cause__)


@pytest.mark.parametrize("raw", [b"[}", b"{]", b"[{]}", b"{[}]", b",", b":"])
def test_mismatched_delimiters_rejected_before_native_decoder(raw, monkeypatch):
    monkeypatch.setattr(gate.json, "loads", lambda *a, **k: pytest.fail("invalid structure decoded"))
    with pytest.raises(gate.GateError):
        gate.decode_json(raw, len(raw))


def test_structural_budget_preserves_large_ordinary_roster():
    # 100,000 actual rows, not a hypothetical line count. Keep the fixture
    # compact while checking the documented integration roster scale.
    value = [{"path": "tests_unit/test_%06d.py" % index,
              "oid": "a" * 40, "mode": "100644", "type": "blob"}
             for index in range(100000)]
    raw = gate.canonical(value)
    assert gate.decode_json(raw, len(raw)) == value


def test_quotes_escapes_and_punctuation_do_not_spend_container_budget(monkeypatch):
    monkeypatch.setattr(gate, "MAX_JSON_CONTAINER_ITEMS", 1)
    monkeypatch.setattr(gate, "MAX_JSON_STRUCTURAL_TOKENS", 2)
    value = {"escaped": ('\\",:[]{}' * 2000) + "✓"}
    raw = gate.canonical(value)
    assert gate.decode_json(raw, len(raw)) == value
