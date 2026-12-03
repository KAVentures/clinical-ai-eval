"""Adversarial fixed-role directory regression tests.

The descriptor tests exercise actual kernel file operations. They use
synthetic JSON, never patient data. Hooks deterministically introduce
mutations at defined boundaries rather than relying on thread timing.
"""
import os
from pathlib import Path

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_private_directory as private


@pytest.fixture
def root(tmp_path):
    tmp_path.chmod(0o700)
    path=tmp_path/"inputs"
    path.mkdir(mode=0o700)
    io.write(path/"first.json",{"value":1})
    io.write(path/"second.json",{"value":2})
    return path


ROLES=("first","second")
LIMIT=1024*1024
descriptor_only=pytest.mark.skipif(not private.supported(),reason="descriptor-relative IO unavailable")


@pytest.mark.parametrize("fallback",[False,True])
def test_exact_roles_and_byte_budget(root,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    n=sum(p.stat().st_size for p in root.iterdir())
    assert private.read_directory(root,ROLES,n)=={"first":{"value":1},"second":{"value":2}}
    with pytest.raises(ValueError,match="aggregate study input"):
        private.read_directory(root,ROLES,n-1)


@pytest.mark.parametrize("roles",[["first","first"],["../first"],["first/second"],["first\\second"],
                                  [""],[None],["."],[".."],"first"])
def test_invalid_role_roster_refused_before_read(root,roles,monkeypatch):
    monkeypatch.setattr(private,"_read_descriptor",lambda *a:pytest.fail("unexpected read"))
    monkeypatch.setattr(private,"_read_path",lambda *a:pytest.fail("unexpected read"))
    with pytest.raises(ValueError):
        private.read_directory(root,roles,LIMIT)


@pytest.mark.parametrize("limit",[-1,True,0.5,"100",None])
def test_invalid_aggregate_budget_refused(root,limit):
    with pytest.raises(ValueError):
        private.read_directory(root,ROLES,limit)


@pytest.mark.parametrize("fallback",[False,True])
def test_rejects_nonregular_or_linked_member(root,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    (root/"first.json").unlink()
    (root/"first.json").mkdir(mode=0o700)
    with pytest.raises(ValueError,match="nonregular"):
        private.read_directory(root,ROLES,LIMIT)
    (root/"first.json").rmdir()
    try:
        (root/"first.json").symlink_to(root/"second.json")
    except OSError:
        pytest.skip("symlink unavailable")
    with pytest.raises(ValueError,match="nonregular"):
        private.read_directory(root,ROLES,LIMIT)


@pytest.mark.skipif(os.name!="posix",reason="POSIX hard links")
@pytest.mark.parametrize("fallback",[False,True])
def test_hardlinked_file_refused(root,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    os.link(root/"first.json",root.parent/"other.json")
    with pytest.raises(ValueError,match="multiply linked"):
        private.read_directory(root,ROLES,LIMIT)


@pytest.mark.parametrize("fallback",[False,True])
@pytest.mark.parametrize("raw",[b'{"x":1,"x":2}',b'NaN',b'\xff',b'[] trailing',b'{"x":{"a":1,"a":2}}'])
def test_invalid_json_refused(root,monkeypatch,fallback,raw):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    (root/"first.json").write_bytes(raw)
    with pytest.raises(ValueError,match="invalid bounded JSON"):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_path_replaced_between_reads_never_redirects_descriptor(root,monkeypatch):
    alternate=root.parent/"replacement"
    alternate.mkdir(mode=0o700)
    io.write(alternate/"first.json",{"different":1})
    io.write(alternate/"second.json",{"different":2})
    original=private._read_at
    observed=[]
    def read(fd,name,expected):
        result=original(fd,name,expected)
        observed.append(result)
        if name=="first.json":
            root.rename(root.parent/"old")
            alternate.rename(root)
        return result
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="directory changed"):
        private.read_directory(root,ROLES,LIMIT)
    assert observed==[{"value":1},{"value":2}]


@descriptor_only
def test_earlier_member_replaced_during_later_read_refused(root,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        result=original(fd,name,expected)
        if name=="second.json":
            temp=root/"new.json"
            io.write(temp,{"value":1})
            temp.replace(root/"first.json")
        return result
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="file changed"):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_earlier_member_mode_change_refused(root,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        result=original(fd,name,expected)
        if name=="second.json":
            (root/"first.json").chmod(0o644)
        return result
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="file changed"):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_replacement_before_open_detects_identity_change(root,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        if name=="first.json":
            temp=root/"new.json"
            io.write(temp,{"value":1})
            temp.replace(root/name)
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="changed while opening"):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_late_symlink_never_followed(root,monkeypatch):
    external=root.parent/"private.json"
    io.write(external,{"value":"outside"})
    original=private._read_at
    def read(fd,name,expected):
        if name=="first.json":
            (root/name).unlink()
            (root/name).symlink_to(external)
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises((OSError,ValueError)):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_late_fifo_never_blocks(root,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        if name=="first.json":
            (root/name).unlink()
            os.mkfifo(root/name,0o600)
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="nonregular"):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_growth_during_read_detected_without_unbounded_read(root,monkeypatch):
    original=os.read
    target=(root/"first.json").stat().st_ino
    calls=[]
    def read(fd,count):
        value=original(fd,count)
        if os.fstat(fd).st_ino==target and not calls:
            calls.append(count)
            with (root/"first.json").open("ab") as stream:
                stream.write(b" "*100)
        return value
    monkeypatch.setattr(os,"read",read)
    with pytest.raises(ValueError,match="changed while loading"):
        private.read_directory(root,ROLES,LIMIT)
    assert calls==[len(qual.canonical({"value":1}))+1]


@descriptor_only
def test_short_reads_reassembled_exactly(root,monkeypatch):
    original=os.read
    monkeypatch.setattr(os,"read",lambda fd,n:original(fd,min(n,2)))
    assert private.read_directory(root,ROLES,LIMIT)=={"first":{"value":1},"second":{"value":2}}


@descriptor_only
def test_extra_file_appearing_during_read_refused(root,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        value=original(fd,name,expected)
        if name=="second.json":
            io.write(root/"extra.json",{})
        return value
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="unexpected study input file"):
        private.read_directory(root,ROLES,LIMIT)


@descriptor_only
def test_descriptor_closed_after_failure(root,monkeypatch):
    fds=[]
    def read(fd,name,expected):
        fds.append(fd)
        raise ValueError("synthetic read failure")
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="synthetic read failure"):
        private.read_directory(root,ROLES,LIMIT)
    assert len(fds)==1
    with pytest.raises(OSError):
        os.fstat(fds[0])


@descriptor_only
def test_member_fd_closed_after_parse_failure(root,monkeypatch):
    fds=[]
    original=os.read
    def read(fd,n):
        fds.append(fd)
        return original(fd,n)
    monkeypatch.setattr(os,"read",read)
    (root/"first.json").write_bytes(b"bad")
    with pytest.raises(ValueError):
        private.read_directory(root,ROLES,LIMIT)
    assert fds
    for fd in set(fds):
        with pytest.raises(OSError):
            os.fstat(fd)


@pytest.mark.parametrize("fallback",[False,True])
def test_budget_check_before_any_json_decode(root,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    monkeypatch.setattr(private,"_decode",lambda *a:pytest.fail("unexpected decode"))
    monkeypatch.setattr(private.io,"read",lambda *a:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="aggregate study input"):
        private.read_directory(root,ROLES,0)


@descriptor_only
def test_directory_permission_change_refused(root,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        value=original(fd,name,expected)
        if name=="second.json":
            root.chmod(0o755)
        return value
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="directory must be private"):
        private.read_directory(root,ROLES,LIMIT)
