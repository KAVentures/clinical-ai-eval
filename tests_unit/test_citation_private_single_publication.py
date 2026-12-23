"""Single-file retained evidence publication: actual filesystem operations.

All examples are synthetic. Deterministic hooks exercise the boundaries
between exclusive creation, writing, identity checks and completion.
No test depends on racing background threads or on clinical fixtures.
"""
import os
from pathlib import Path
import stat

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_applicability_cli as io


@pytest.fixture
def parent(tmp_path):
    tmp_path.chmod(0o700)
    path=tmp_path/"private"
    path.mkdir(mode=0o700)
    return path


@pytest.fixture(params=[False,True],ids=["native","portable"])
def mode(request,monkeypatch):
    if request.param:
        monkeypatch.setattr(private,"supported",lambda:False)
        monkeypatch.setattr(private,"publication_supported",lambda:False)
    return request.param


descriptor=pytest.mark.skipif(not private.publication_supported(),reason="descriptor publication unavailable")


@pytest.mark.parametrize("value",[
    None, [], {}, True, 0, "text", {"x":"räksmörgås"}, {"nested":[1,2,{"x":False}]},
    {"z":1,"a":2}, {"line":"a\nb","quote":"\"","backslash":"\\"},
])
def test_exact_canonical_bytes_and_native_reader_parity(parent,mode,value):
    target=parent/"receipt.json"
    private.check_output_available(target)
    assert not target.exists()
    private.write_private_file(target,value)
    assert target.read_bytes()==qual.canonical(value)
    assert private.read_private_file(target)==value
    assert io.read(target)==value
    if os.name=="posix":
        assert stat.S_IMODE(target.stat().st_mode)==0o600
        assert target.stat().st_nlink==1


def test_preflight_leaves_other_private_artifacts_unchanged(parent,mode):
    neighbor=parent/"existing.json"
    io.write(neighbor,{"existing":True})
    before=neighbor.stat()
    target=parent/"receipt.json"
    private.check_output_available(target)
    assert set(parent.iterdir())=={neighbor}
    assert neighbor.read_bytes()==qual.canonical({"existing":True})
    assert neighbor.stat().st_ino==before.st_ino


@pytest.mark.parametrize("kind",["file","directory","symlink","dangling"])
def test_occupied_names_never_replaced(parent,mode,kind):
    target=parent/"receipt.json"
    other=parent/"existing.json"
    io.write(other,{"existing":True})
    if kind=="file":
        io.write(target,{"prior":True})
    elif kind=="directory":
        target.mkdir(mode=0o700)
    else:
        try:
            target.symlink_to(other if kind=="symlink" else parent/"missing.json")
        except OSError:
            pytest.skip("symlink unavailable")
    before=target.lstat()
    with pytest.raises(FileExistsError):
        private.check_output_available(target)
    with pytest.raises(OSError):
        private.write_private_file(target,{"new":True})
    after=target.lstat()
    assert private._identity(before)==private._identity(after)
    if kind=="file":
        assert io.read(target)=={"prior":True}
    assert io.read(other)=={"existing":True}


def test_preflight_does_not_reserve_or_authorize_later_replacement(parent,mode):
    target=parent/"receipt.json"
    private.check_output_available(target)
    io.write(target,{"intervening":True})
    with pytest.raises(FileExistsError):
        private.write_private_file(target,{"attempt":True})
    assert io.read(target)=={"intervening":True}


def test_missing_parent_never_created(parent,mode):
    target=parent/"missing"/"receipt.json"
    with pytest.raises(OSError):
        private.check_output_available(target)
    with pytest.raises(OSError):
        private.write_private_file(target,{})
    assert not target.parent.exists()


def test_non_directory_parent_refused(parent,mode):
    candidate=parent/"regular.json"
    io.write(candidate,{})
    target=candidate/"receipt.json"
    with pytest.raises(ValueError):
        private.check_output_available(target)
    with pytest.raises(ValueError):
        private.write_private_file(target,{})
    assert io.read(candidate)=={}


@pytest.mark.skipif(os.name!="posix",reason="POSIX permission bits")
def test_shared_parent_never_receives_output(parent,mode):
    parent.chmod(0o755)
    target=parent/"receipt.json"
    with pytest.raises(ValueError,match="directory must be private"):
        private.check_output_available(target)
    with pytest.raises(ValueError,match="directory must be private"):
        private.write_private_file(target,{"restricted":True})
    assert not target.exists()


@pytest.mark.skipif(os.name!="posix",reason="POSIX symlink support")
def test_symlink_parent_refused(parent,mode):
    link=parent.parent/"linked"
    link.symlink_to(parent,target_is_directory=True)
    target=link/"receipt.json"
    with pytest.raises(ValueError):
        private.check_output_available(target)
    with pytest.raises(ValueError):
        private.write_private_file(target,{})
    assert not (parent/"receipt.json").exists()


@pytest.mark.parametrize("value",[float("nan"),float("inf"),{"value":set()}, {"x":object()}])
def test_noncanonical_values_fail_before_creation(parent,mode,value,monkeypatch):
    target=parent/"receipt.json"
    monkeypatch.setattr(private,"_publish_single_descriptor",lambda *a:pytest.fail("unexpected publication"))
    monkeypatch.setattr(private,"_publish_single_path",lambda *a:pytest.fail("unexpected publication"))
    with pytest.raises(ValueError):
        private.write_private_file(target,value)
    assert not target.exists()


def test_canonical_budget_boundary_checked_before_creating_file(parent,mode,monkeypatch):
    value={"x":"0123456789"}
    raw=qual.canonical(value)
    monkeypatch.setattr(qual,"MAX_JSON",len(raw))
    private.write_private_file(parent/"accepted.json",value)
    assert (parent/"accepted.json").read_bytes()==raw
    monkeypatch.setattr(qual,"MAX_JSON",len(raw)-1)
    target=parent/"refused.json"
    with pytest.raises(ValueError,match="canonical JSON exceeds limit"):
        private.write_private_file(target,value)
    assert not target.exists()


def test_short_writes_are_reassembled_exactly(parent,mode,monkeypatch):
    value={"text":"0123456789"*30}
    original=os.write
    writes=[]
    def short(fd,raw):
        n=original(fd,raw[:3])
        writes.append(n)
        return n
    monkeypatch.setattr(private.os,"write",short)
    target=parent/"receipt.json"
    private.write_private_file(target,value)
    assert target.read_bytes()==qual.canonical(value)
    assert sum(writes)==len(qual.canonical(value))
    assert len(writes)>1


def test_zero_write_refuses_and_removes_created_entry(parent,mode,monkeypatch):
    target=parent/"receipt.json"
    monkeypatch.setattr(private.os,"write",lambda *a:0)
    with pytest.raises(ValueError,match="short study output write"):
        private.write_private_file(target,{"value":1})
    assert not target.exists()


def test_midwrite_failure_cleans_up_own_entry(parent,mode,monkeypatch):
    target=parent/"receipt.json"
    original=os.write
    calls=[]
    def fail(fd,raw):
        if calls:
            raise OSError("synthetic write failure")
        calls.append(1)
        return original(fd,raw[:2])
    monkeypatch.setattr(private.os,"write",fail)
    with pytest.raises(OSError,match="synthetic write failure"):
        private.write_private_file(target,{"value":1})
    assert not target.exists()
    assert calls==[1]


def test_file_fsync_failure_cleans_up_own_entry(parent,mode,monkeypatch):
    target=parent/"receipt.json"
    original=os.fsync
    def fail(fd):
        if stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("synthetic sync failure")
        return original(fd)
    monkeypatch.setattr(private.os,"fsync",fail)
    with pytest.raises(OSError,match="synthetic sync failure"):
        private.write_private_file(target,{"value":1})
    assert not target.exists()


@descriptor
def test_directory_fsync_failure_never_reports_success(parent,monkeypatch):
    target=parent/"receipt.json"
    original=os.fsync
    calls=[]
    def fail(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            calls.append("directory")
            raise OSError("synthetic directory sync failure")
        calls.append("file")
        return original(fd)
    monkeypatch.setattr(private.os,"fsync",fail)
    with pytest.raises(OSError,match="directory sync failure"):
        private.write_private_file(target,{"value":1})
    assert calls==["file","directory"]
    assert not target.exists()


@descriptor
def test_success_syncs_file_before_directory(parent,monkeypatch):
    target=parent/"receipt.json"
    original=os.fsync
    calls=[]
    def record(fd):
        calls.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        return original(fd)
    monkeypatch.setattr(private.os,"fsync",record)
    private.write_private_file(target,{"value":1})
    assert calls==["file","directory"]


@descriptor
def test_replaced_parent_cannot_redirect_output_or_cleanup(parent,monkeypatch):
    target=parent/"receipt.json"
    replacement=parent.parent/"replacement"
    replacement.mkdir(mode=0o700)
    io.write(replacement/target.name,{"replacement":True})
    old=parent.parent/"old"
    original=private._write_at
    def move(fd,name,raw):
        info=original(fd,name,raw)
        parent.rename(old)
        replacement.rename(parent)
        return info
    monkeypatch.setattr(private,"_write_at",move)
    with pytest.raises(ValueError,match="parent changed"):
        private.write_private_file(target,{"value":1})
    assert io.read(target)=={"replacement":True}
    assert not (old/target.name).exists()


@descriptor
def test_replaced_output_name_never_unlinked_by_failure_cleanup(parent,monkeypatch):
    target=parent/"receipt.json"
    original=private._write_at
    displaced=parent/"displaced.json"
    def replace(fd,name,raw):
        info=original(fd,name,raw)
        target.rename(displaced)
        io.write(target,{"other":True})
        return info
    monkeypatch.setattr(private,"_write_at",replace)
    with pytest.raises(ValueError,match="file changed"):
        private.write_private_file(target,{"value":1})
    assert io.read(target)=={"other":True}
    assert io.read(displaced)=={"value":1}


@descriptor
def test_postwrite_permission_change_refuses_completion(parent,monkeypatch):
    target=parent/"receipt.json"
    original=private._write_at
    def change(fd,name,raw):
        info=original(fd,name,raw)
        target.chmod(0o644)
        return info
    monkeypatch.setattr(private,"_write_at",change)
    with pytest.raises(ValueError,match="file must be private"):
        private.write_private_file(target,{"value":1})
    assert not target.exists()


@descriptor
def test_postwrite_hardlink_refuses_completion(parent,monkeypatch):
    target=parent/"receipt.json"
    original=private._write_at
    extra=parent/"linked.json"
    def change(fd,name,raw):
        info=original(fd,name,raw)
        os.link(target,extra)
        return info
    monkeypatch.setattr(private,"_write_at",change)
    with pytest.raises(ValueError,match="multiply linked"):
        private.write_private_file(target,{"value":1})
    assert not target.exists()
    # Do not claim that cleanup can remove a second, unknown link.
    assert extra.exists()


@descriptor
def test_parent_permission_change_refuses_completion(parent,monkeypatch):
    target=parent/"receipt.json"
    original=private._write_at
    def change(fd,name,raw):
        info=original(fd,name,raw)
        parent.chmod(0o755)
        return info
    monkeypatch.setattr(private,"_write_at",change)
    with pytest.raises(ValueError,match="directory must be private"):
        private.write_private_file(target,{"value":1})
    assert not target.exists()


@descriptor
def test_file_replaced_after_directory_sync_detected(parent,monkeypatch):
    target=parent/"receipt.json"
    original=os.fsync
    displaced=parent/"displaced.json"
    def swap(fd):
        result=original(fd)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            target.rename(displaced)
            io.write(target,{"replacement":True})
        return result
    monkeypatch.setattr(private.os,"fsync",swap)
    with pytest.raises(ValueError,match="file changed"):
        private.write_private_file(target,{"value":1})
    assert io.read(target)=={"replacement":True}


@descriptor
def test_descriptors_closed_after_failure(parent,monkeypatch):
    target=parent/"receipt.json"
    fds=[]
    def fail(fd,raw):
        fds.append(fd)
        raise OSError("synthetic failure")
    monkeypatch.setattr(private.os,"write",fail)
    original=private._write_at
    def record(fd,name,raw):
        fds.append(fd)
        return original(fd,name,raw)
    monkeypatch.setattr(private,"_write_at",record)
    with pytest.raises(OSError):
        private.write_private_file(target,{"value":1})
    assert len(set(fds))==2
    for fd in set(fds):
        with pytest.raises(OSError):
            os.fstat(fd)


@pytest.mark.skipif(os.name!="posix",reason="rename of open parent requires POSIX behavior")
def test_portable_parent_replacement_refuses_without_deleting_other_file(parent,monkeypatch):
    monkeypatch.setattr(private,"publication_supported",lambda:False)
    target=parent/"receipt.json"
    alternative=parent.parent/"alternative"
    alternative.mkdir(mode=0o700)
    io.write(alternative/target.name,{"other":True})
    old=parent.parent/"old"
    original=os.write
    swapped=[]
    def move(fd,raw):
        n=original(fd,raw)
        if not swapped:
            swapped.append(1)
            parent.rename(old)
            alternative.rename(parent)
        return n
    monkeypatch.setattr(private.os,"write",move)
    with pytest.raises(ValueError,match="parent changed"):
        private.write_private_file(target,{"value":1})
    assert io.read(target)=={"other":True}
    # Path-only cleanup does not know how to safely reach the old parent.
    assert (old/target.name).exists()
