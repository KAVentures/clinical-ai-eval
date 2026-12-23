"""Descriptor-bound publication and index-first input boundary tests."""
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_private_directory as private


LIMIT=1024*1024
descriptor_only=pytest.mark.skipif(not private.supported(),reason="descriptor-relative IO unavailable")
publication_only=pytest.mark.skipif(not private.publication_supported(),reason="descriptor publication unavailable")


@pytest.fixture
def package(tmp_path):
    tmp_path.chmod(0o700)
    files={"first":{"value":1},"second":{"value":2}}
    index=qual.seal("synthetic-index/1",{"roles":sorted(files)})
    return tmp_path/"export",files,index


def roles(index, pin):
    return qual.open_envelope(index,"synthetic-index/1",pin)["roles"]


def publish(package):
    root,files,index=package
    assert private.publish_indexed_directory(root,files,index,LIMIT)==index
    return root,files,index


@pytest.mark.parametrize("fallback",[False,True])
def test_exact_publication_and_readback(package,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"publication_supported",lambda:False)
        monkeypatch.setattr(private,"supported",lambda:False)
    root,files,index=publish(package)
    assert private.read_indexed_directory(root,lambda x:roles(x,index["sha256"]),LIMIT)=={
        **files,"index":index}
    if os.name=="posix":
        assert root.stat().st_mode & 0o077==0
        assert all(p.stat().st_mode & 0o077==0 for p in root.iterdir())
    with pytest.raises(FileExistsError):
        private.publish_indexed_directory(root,files,index,LIMIT)


def test_publication_budget_checked_before_directory_creation(package):
    root,files,index=package
    n=sum(len(qual.canonical(v)) for v in (*files.values(),index))
    with pytest.raises(ValueError,match="publication budget"):
        private.publish_indexed_directory(root,files,index,n-1)
    assert not root.exists()
    private.publish_indexed_directory(root,files,index,n)
    assert root.is_dir()


@pytest.mark.parametrize("bad",["../other","a/b","a\\b","index","",None])
def test_untrusted_output_role_refused(package,bad):
    root,files,index=package
    files[bad]={}
    with pytest.raises(ValueError):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert not root.exists()


@pytest.mark.parametrize("fallback",[False,True])
def test_wrong_index_pin_never_opens_other_receipts(package,monkeypatch,fallback):
    root,files,index=publish(package)
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    original=private._read_at
    def read_at(fd,name,expected):
        assert name=="index.json"
        return original(fd,name,expected)
    original_path=io.read
    def read_path(path):
        assert path.name=="index.json"
        return original_path(path)
    monkeypatch.setattr(private,"_read_at",read_at)
    monkeypatch.setattr(io,"read",read_path)
    with pytest.raises(ValueError):
        private.read_indexed_directory(root,lambda x:roles(x,"0"*64),LIMIT)


@pytest.mark.parametrize("fallback",[False,True])
def test_index_size_budget_before_parse(package,monkeypatch,fallback):
    root,files,index=publish(package)
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    monkeypatch.setattr(private,"_read_at",lambda *a:pytest.fail("unexpected read"))
    monkeypatch.setattr(io,"read",lambda *a:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="aggregate study input"):
        private.read_indexed_directory(root,lambda x:roles(x,index["sha256"]),0)


@descriptor_only
def test_index_and_receipts_use_same_directory_descriptor(package,monkeypatch):
    root,files,index=publish(package)
    calls=[]
    original=private._read_at
    def read(fd,name,expected):
        calls.append((fd,name))
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    values=private.read_indexed_directory(root,lambda x:roles(x,index["sha256"]),LIMIT)
    assert values=={**files,"index":index}
    assert [name for _,name in calls]==["index.json","first.json","second.json"]
    assert len({fd for fd,_ in calls})==1


@descriptor_only
def test_index_replacement_after_pin_check_refused_before_other_reads(package,monkeypatch):
    root,files,index=publish(package)
    original=private._read_at
    seen=[]
    def read(fd,name,expected):
        seen.append(name)
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    def replace(value):
        selected=roles(value,index["sha256"])
        path=root/"replacement.json"
        io.write(path,index)
        path.replace(root/"index.json")
        return selected
    with pytest.raises(ValueError,match="index changed"):
        private.read_indexed_directory(root,replace,LIMIT)
    assert seen==["index.json"]


@descriptor_only
def test_root_replacement_after_index_check_cannot_read_other_directory(package,monkeypatch):
    root,files,index=publish(package)
    alternate=root.parent/"replacement"
    private.publish_indexed_directory(alternate,{"first":{"other":1},"second":{"other":2}},index,LIMIT)
    original=private._read_at
    reads=[]
    def read(fd,name,expected):
        value=original(fd,name,expected)
        reads.append((name,value))
        return value
    monkeypatch.setattr(private,"_read_at",read)
    def replace(value):
        selected=roles(value,index["sha256"])
        root.rename(root.parent/"old")
        alternate.rename(root)
        return selected
    with pytest.raises(ValueError,match="directory changed"):
        private.read_indexed_directory(root,replace,LIMIT)
    assert reads==[("index.json",index),("first.json",files["first"]),("second.json",files["second"])]


@publication_only
def test_index_written_last_and_file_descriptors_closed(package,monkeypatch):
    original=private._write_at
    calls=[]
    def write(fd,name,raw):
        calls.append((fd,name))
        return original(fd,name,raw)
    monkeypatch.setattr(private,"_write_at",write)
    root,files,index=publish(package)
    assert [name for _,name in calls]==["first.json","second.json","index.json"]
    assert len({fd for fd,_ in calls})==1
    with pytest.raises(OSError):
        os.fstat(calls[0][0])


@publication_only
def test_partial_member_failure_leaves_no_completion_marker(package,monkeypatch):
    root,files,index=package
    original=private._write_at
    def write(fd,name,raw):
        if name=="second.json":
            raise OSError("synthetic member failure")
        return original(fd,name,raw)
    monkeypatch.setattr(private,"_write_at",write)
    with pytest.raises(OSError,match="synthetic member"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert root.is_dir()
    assert not (root/"index.json").exists()
    assert (root/"first.json").exists()
    with pytest.raises(FileExistsError):
        private.publish_indexed_directory(root,files,index,LIMIT)


@publication_only
def test_marker_write_failure_removes_partial_marker(package,monkeypatch):
    root,files,index=package
    original=os.write
    prefix=qual.canonical(index)[:3]
    failed=False
    def write(fd,data):
        nonlocal failed
        if bytes(data).startswith(prefix) and not failed:
            failed=True
            original(fd,data[:1])
            raise OSError("synthetic marker failure")
        return original(fd,data)
    monkeypatch.setattr(os,"write",write)
    with pytest.raises(OSError,match="synthetic marker"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert failed
    assert not (root/"index.json").exists()


@publication_only
def test_short_writes_are_completed(package,monkeypatch):
    original=os.write
    monkeypatch.setattr(os,"write",lambda fd,data:original(fd,data[:min(len(data),2)]))
    root,files,index=publish(package)
    assert private.read_indexed_directory(root,lambda x:roles(x,index["sha256"]),LIMIT)=={
        **files,"index":index}


@publication_only
def test_zero_write_refuses_and_removes_partial_member(package,monkeypatch):
    root,files,index=package
    monkeypatch.setattr(os,"write",lambda fd,data:0)
    with pytest.raises(ValueError,match="short study output"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert root.is_dir()
    assert not list(root.iterdir())


@publication_only
def test_destination_replaced_during_publication_never_receives_marker(package,monkeypatch):
    root,files,index=package
    original=private._write_at
    def write(fd,name,raw):
        info=original(fd,name,raw)
        if name=="first.json":
            root.rename(root.parent/"old")
            root.mkdir(mode=0o700)
        return info
    monkeypatch.setattr(private,"_write_at",write)
    with pytest.raises(ValueError,match="directory changed"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert not list(root.iterdir())
    assert not (root.parent/"old"/"index.json").exists()
    assert (root.parent/"old"/"second.json").exists()


@publication_only
def test_member_replacement_before_marker_refused(package,monkeypatch):
    root,files,index=package
    original=private._write_at
    def write(fd,name,raw):
        info=original(fd,name,raw)
        if name=="second.json":
            replacement=root/"other.json"
            io.write(replacement,files["first"])
            replacement.replace(root/"first.json")
        return info
    monkeypatch.setattr(private,"_write_at",write)
    with pytest.raises(ValueError,match="file changed"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert not (root/"index.json").exists()


@publication_only
def test_member_replacement_after_marker_removes_our_marker(package,monkeypatch):
    root,files,index=package
    original=private._write_at
    def write(fd,name,raw):
        info=original(fd,name,raw)
        if name=="index.json":
            replacement=root/"other.json"
            io.write(replacement,files["first"])
            replacement.replace(root/"first.json")
        return info
    monkeypatch.setattr(private,"_write_at",write)
    with pytest.raises(ValueError,match="file changed"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert not (root/"index.json").exists()


@publication_only
def test_unexpected_member_prevents_completion(package,monkeypatch):
    root,files,index=package
    original=private._write_at
    def write(fd,name,raw):
        info=original(fd,name,raw)
        if name=="second.json":
            io.write(root/"unexpected.json",{})
        return info
    monkeypatch.setattr(private,"_write_at",write)
    with pytest.raises(ValueError,match="roster changed"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert not (root/"index.json").exists()


@publication_only
def test_output_parent_replacement_refused(package,monkeypatch):
    oldroot,files,index=package
    parent=oldroot.parent/"parent"
    parent.mkdir(mode=0o700)
    root=parent/"export"
    original=private._write_at
    def write(fd,name,raw):
        info=original(fd,name,raw)
        if name=="first.json":
            parent.rename(parent.parent/"prior-parent")
            parent.mkdir(mode=0o700)
        return info
    monkeypatch.setattr(private,"_write_at",write)
    with pytest.raises(ValueError,match="parent changed"):
        private.publish_indexed_directory(root,files,index,LIMIT)
    assert not root.exists()
    assert not (parent.parent/"prior-parent"/"export"/"index.json").exists()
