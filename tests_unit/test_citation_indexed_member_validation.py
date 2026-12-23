"""Indexed private reads preserve an authenticated index and exact role roster.

These are real filesystem tests with synthetic JSON. No patient data or
scientific scoring engine is involved. Both descriptor and portable paths
are exercised without relying on concurrent thread scheduling.
"""
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_applicability_cli as io


ROLES = ("frozen", "reference", "report")
ORDER = ("frozen", "reference", "report")
LIMIT = 1024 * 1024


@pytest.fixture(params=[False, True], ids=["native", "portable"])
def reader(request, monkeypatch):
    if request.param:
        monkeypatch.setattr(private, "supported", lambda: False)
    return private.read_indexed_directory


@pytest.fixture
def transport(tmp_path):
    tmp_path.chmod(0o700)
    root = tmp_path / "transport"
    root.mkdir(mode=0o700)
    values = {role: {"role": role, "value": i} for i, role in enumerate(ROLES)}
    index = qual.seal("synthetic-index/1", {
        "roles": list(ROLES), "pins": {role: qual.hash_value("member/1", value)
                                      for role, value in values.items()},
    })
    for name, value in {**values, "index": index}.items():
        io.write(root / (name + ".json"), value)
    return root, index, values


def callbacks(index):
    def roles(value):
        p = qual.open_envelope(value, index["schema"], index["sha256"])
        assert p["roles"] == list(ROLES)
        return ROLES

    def order(value):
        assert value == index
        return ORDER

    def validate(value, role, member):
        assert value == index
        qual.require(qual.hash_value("member/1", member) == index["payload"]["pins"][role],
                     "synthetic member commitment differs")

    return roles, order, validate


def read_trace(monkeypatch):
    names = []
    if private.supported():
        original = private._read_at
        def read(fd, name, stamp):
            names.append(name)
            return original(fd, name, stamp)
        monkeypatch.setattr(private, "_read_at", read)
    else:
        original = io.read
        def read(path):
            names.append(path.name)
            return original(path)
        monkeypatch.setattr(private.io, "read", read)
    return names


def test_index_is_decoded_once_and_members_follow_fixed_order(reader, transport, monkeypatch):
    root, index, values = transport
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    observed = reader(root, roles, LIMIT, order_for_index=order, validate_member=validate)
    assert observed == {**values, "index": index}
    assert names == ["index.json", "frozen.json", "reference.json", "report.json"]


def test_default_order_remains_compatible_without_new_callbacks(reader, transport, monkeypatch):
    root, index, values = transport
    names = read_trace(monkeypatch)
    roles, _, _ = callbacks(index)
    assert reader(root, roles, LIMIT) == {**values, "index": index}
    assert names[0] == "index.json"
    assert names.count("index.json") == 1
    assert set(names[1:]) == {role + ".json" for role in ROLES}


def test_validator_receives_each_member_once_but_not_index(reader, transport):
    root, index, values = transport
    visits = []
    roles, order, validate = callbacks(index)
    def track(i, role, value):
        visits.append((role, value))
        validate(i, role, value)
    reader(root, roles, LIMIT, order_for_index=order, validate_member=track)
    assert visits == [(role, values[role]) for role in ORDER]


@pytest.mark.parametrize("role", ORDER)
def test_mismatched_member_stops_later_reads(reader, transport, monkeypatch, role):
    root, index, _ = transport
    changed = root / (role + ".json")
    changed.unlink()
    io.write(changed, {"unrelated": True})
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    with pytest.raises(ValueError, match="synthetic member commitment differs"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=validate)
    assert names == ["index.json", *[r + ".json" for r in ORDER[:ORDER.index(role)+1]]]


@pytest.mark.parametrize("order", [
    (), ("frozen",), ("frozen", "reference", "reference"),
    ("frozen", "reference", "index"), ("frozen", "reference", "../report"),
    ("frozen", "reference", None), ("frozen", "reference", []),
    {"frozen", "reference", "report"}, "frozen,reference,report",
])
def test_bad_application_read_order_refused_before_any_member(reader, transport, monkeypatch, order):
    root, index, _ = transport
    names = read_trace(monkeypatch)
    roles, _, validate = callbacks(index)
    with pytest.raises(ValueError, match="indexed member read order"):
        reader(root, roles, LIMIT, order_for_index=lambda _: order, validate_member=validate)
    assert names == ["index.json"]


@pytest.mark.parametrize("which,value", [
    ("roles", None), ("roles", []), ("roles", "callback"),
    ("order", []), ("order", True), ("order", "callback"),
    ("validate", {}), ("validate", False), ("validate", "callback"),
])
def test_invalid_callback_types_refused_before_reading_index(reader, transport, monkeypatch, which, value):
    root, index, _ = transport
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    params = {"roles": roles, "order": order, "validate": validate}
    params[which] = value
    with pytest.raises(ValueError, match="callback|validator"):
        reader(root, params["roles"], LIMIT, order_for_index=params["order"],
               validate_member=params["validate"])
    assert not names


def test_all_file_sizes_checked_before_member_content(reader, transport, monkeypatch):
    root, index, _ = transport
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    total = sum(path.stat().st_size for path in root.iterdir())
    with pytest.raises(ValueError, match="aggregate study input"):
        reader(root, roles, total-1, order_for_index=order, validate_member=validate)
    assert names == ["index.json"]
    assert reader(root, roles, total, order_for_index=order, validate_member=validate)["index"] == index


def test_missing_later_file_rejected_before_first_member(reader, transport, monkeypatch):
    root, index, _ = transport
    (root/"report.json").unlink()
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    with pytest.raises(ValueError, match="roster incomplete"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=validate)
    assert names == ["index.json"]


def test_unexpected_later_file_rejected_before_first_member(reader, transport, monkeypatch):
    root, index, _ = transport
    io.write(root/"unexpected.json", {})
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    with pytest.raises(ValueError, match="unexpected study input file"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=validate)
    assert names == ["index.json"]


def test_later_nonregular_file_refused_before_first_member(reader, transport, monkeypatch):
    root, index, _ = transport
    target = root/"report.json"
    target.unlink()
    target.mkdir(mode=0o700)
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    with pytest.raises(ValueError, match="nonregular"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=validate)
    assert names == ["index.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_later_public_file_refused_before_first_member(reader, transport, monkeypatch):
    root, index, _ = transport
    (root/"report.json").chmod(0o644)
    names = read_trace(monkeypatch)
    roles, order, validate = callbacks(index)
    with pytest.raises(ValueError, match="must be private"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=validate)
    assert names == ["index.json"]


def test_index_replacement_during_roster_callback_is_detected(reader, transport):
    root, index, _ = transport
    roles, order, validate = callbacks(index)
    def replaced(value):
        result = roles(value)
        target = root/"replacement.json"
        io.write(target, index)
        target.replace(root/"index.json")
        return result
    with pytest.raises(ValueError, match="index changed|directory changed"):
        reader(root, replaced, LIMIT, order_for_index=order, validate_member=validate)


def test_index_replacement_after_successful_validation_is_detected(reader, transport):
    root, index, _ = transport
    roles, order, validate = callbacks(index)
    def replace(value, role, member):
        validate(value, role, member)
        if role == "report":
            target = root/"replacement.json"
            io.write(target, index)
            target.replace(root/"index.json")
    with pytest.raises(ValueError, match="file changed|directory changed"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=replace)


def test_earlier_member_replacement_is_detected_even_after_callback_accepts_it(reader, transport):
    root, index, values = transport
    roles, order, validate = callbacks(index)
    def replace(value, role, member):
        validate(value, role, member)
        if role == "report":
            target = root/"replacement.json"
            io.write(target, values["frozen"])
            target.replace(root/"frozen.json")
    with pytest.raises(ValueError, match="file changed|directory changed"):
        reader(root, roles, LIMIT, order_for_index=order, validate_member=replace)


def test_validator_failure_releases_descriptor(transport, monkeypatch):
    if not private.supported():
        pytest.skip("descriptor IO unavailable")
    root, index, _ = transport
    roles, order, _ = callbacks(index)
    descriptors = []
    original = private._read_at
    def track(fd, name, stamp):
        descriptors.append(fd)
        return original(fd, name, stamp)
    monkeypatch.setattr(private, "_read_at", track)
    def fail(*args):
        raise ValueError("synthetic callback failure")
    with pytest.raises(ValueError, match="callback failure"):
        private.read_indexed_directory(root, roles, LIMIT, order_for_index=order, validate_member=fail)
    assert len(descriptors) == 2
    for fd in set(descriptors):
        with pytest.raises(OSError):
            os.fstat(fd)
