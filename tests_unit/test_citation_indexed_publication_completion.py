"""The indexed writer must not report success after a late substitution."""
import os
import stat

import pytest

from caeval import citation_applicability_cli as io
from caeval import citation_private_directory as private


pytestmark = pytest.mark.skipif(not private.publication_supported(), reason="descriptor publication unavailable")


@pytest.fixture
def root(tmp_path):
    tmp_path.chmod(0o700)
    return tmp_path/"output"


def publish(root):
    return private.publish_indexed_directory(root, {"receipt":{"value":1}}, {"complete":True}, 4096)


def on_directory_sync(monkeypatch, fn, *, parent=False):
    original = os.fsync
    calls = []

    def sync(fd):
        result = original(fd)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            calls.append(fd)
            if len(calls) == (2 if parent else 1):
                fn()
        return result

    monkeypatch.setattr(private.os, "fsync", sync)
    return calls


@pytest.mark.parametrize("parent",[False,True])
def test_member_replacement_during_sync_refuses_completion(root,monkeypatch,parent):
    def replace():
        replacement=root/"other.json"
        io.write(replacement,{"value":2})
        replacement.replace(root/"receipt.json")
    on_directory_sync(monkeypatch,replace,parent=parent)
    with pytest.raises(ValueError,match="output file changed"):
        publish(root)
    assert not (root/"index.json").exists()
    assert io.read(root/"receipt.json")=={"value":2}


def test_extra_file_during_sync_refuses_completion(root,monkeypatch):
    on_directory_sync(monkeypatch,lambda:io.write(root/"extra.json",{}))
    with pytest.raises(ValueError,match="file roster changed"):
        publish(root)
    assert not (root/"index.json").exists()
    assert (root/"extra.json").exists()


def test_index_replacement_during_sync_preserves_intervening_entry(root,monkeypatch):
    def replace():
        replacement=root/"other.json"
        io.write(replacement,{"other":True})
        replacement.replace(root/"index.json")
    on_directory_sync(monkeypatch,replace)
    with pytest.raises(ValueError,match="output file changed"):
        publish(root)
    assert io.read(root/"index.json")=={"other":True}


def test_moved_child_directory_never_reports_success(root,monkeypatch):
    old=root.parent/"moved"
    def replace():
        root.rename(old)
        root.mkdir(mode=0o700)
        io.write(root/"index.json",{"other":True})
    on_directory_sync(monkeypatch,replace,parent=True)
    with pytest.raises(ValueError,match="output directory changed"):
        publish(root)
    assert io.read(root/"index.json")=={"other":True}
    assert not (old/"index.json").exists()


def test_directory_permission_change_during_sync_refuses_completion(root,monkeypatch):
    on_directory_sync(monkeypatch,lambda:root.chmod(0o755))
    with pytest.raises(ValueError,match="directory must be private"):
        publish(root)
    assert not (root/"index.json").exists()


def test_directory_sync_failure_removes_own_marker(root,monkeypatch):
    original=os.fsync
    def sync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError("synthetic sync failure")
        return original(fd)
    monkeypatch.setattr(private.os,"fsync",sync)
    with pytest.raises(OSError,match="sync failure"):
        publish(root)
    assert not (root/"index.json").exists()
    assert (root/"receipt.json").exists()


def test_successful_publication_preserves_both_files(root):
    assert publish(root)=={"complete":True}
    assert io.read(root/"receipt.json")=={"value":1}
    assert io.read(root/"index.json")=={"complete":True}
