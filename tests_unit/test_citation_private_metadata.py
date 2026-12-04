"""Single-file metadata input protection, independent of fixed directory rosters."""
import os

import pytest

from caeval import citation_applicability_cli as io
from caeval import citation_private_directory as private


@pytest.fixture
def artifact(tmp_path):
    tmp_path.chmod(0o700)
    directory=tmp_path/"metadata"
    directory.mkdir(mode=0o700)
    path=directory/"manifest.json"
    io.write(path,{"manifest":1})
    return path


descriptor_only=pytest.mark.skipif(not private.supported(),reason="descriptor-relative IO unavailable")


@pytest.mark.parametrize("fallback",[True,False])
def test_read_only_explicitly_named_artifact(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    (artifact.parent/"unrelated.json").write_bytes(b"not valid JSON")
    assert private.read_private_file(artifact)=={"manifest":1}


@pytest.mark.parametrize("fallback",[True,False])
def test_linked_metadata_refused(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    linked=artifact.parent/"linked.json"
    try:
        linked.symlink_to(artifact)
    except OSError:
        pytest.skip("symlink unavailable")
    with pytest.raises(ValueError,match="nonregular"):
        private.read_private_file(linked)


@pytest.mark.skipif(os.name!="posix",reason="POSIX private file modes")
@pytest.mark.parametrize("fallback",[True,False])
def test_public_metadata_refused(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    artifact.chmod(0o644)
    with pytest.raises(ValueError,match="file must be private"):
        private.read_private_file(artifact)


@pytest.mark.skipif(os.name!="posix",reason="POSIX private directory modes")
@pytest.mark.parametrize("fallback",[True,False])
def test_metadata_in_public_parent_refused(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    artifact.parent.chmod(0o755)
    with pytest.raises(ValueError,match="directory must be private"):
        private.read_private_file(artifact)


@pytest.mark.skipif(os.name!="posix",reason="POSIX hard links")
def test_hardlinked_metadata_refused(artifact):
    os.link(artifact,artifact.parent/"alias.json")
    with pytest.raises(ValueError,match="multiply linked"):
        private.read_private_file(artifact)


@descriptor_only
def test_replaced_metadata_parent_cannot_redirect_read(artifact,monkeypatch):
    parent=artifact.parent
    alternative=parent.parent/"alternate"
    alternative.mkdir(mode=0o700)
    io.write(alternative/artifact.name,{"manifest":2})
    original=private._read_at
    observed=[]
    def read(fd,name,expected):
        parent.rename(parent.parent/"prior")
        alternative.rename(parent)
        value=original(fd,name,expected)
        observed.append(value)
        return value
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="parent changed"):
        private.read_private_file(artifact)
    assert observed==[{"manifest":1}]


@descriptor_only
def test_replaced_metadata_member_after_read_refused(artifact,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        value=original(fd,name,expected)
        temporary=artifact.parent/"replacement.json"
        io.write(temporary,{"manifest":1})
        temporary.replace(artifact)
        return value
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="file changed"):
        private.read_private_file(artifact)


@descriptor_only
def test_unrelated_file_change_does_not_invalidate_single_artifact(artifact,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        value=original(fd,name,expected)
        io.write(artifact.parent/"unrelated.json",{})
        return value
    monkeypatch.setattr(private,"_read_at",read)
    assert private.read_private_file(artifact)=={"manifest":1}


@pytest.mark.parametrize("raw",[b'{"x":1,"x":2}',b'NaN',b'\xff',b'{"x":'])
def test_private_metadata_strict_json(artifact,raw):
    artifact.write_bytes(raw)
    with pytest.raises(ValueError):
        private.read_private_file(artifact)


@pytest.mark.parametrize("fallback",[True,False])
def test_metadata_size_limit_before_decode(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    monkeypatch.setattr(private.qual,"MAX_JSON",1)
    monkeypatch.setattr(private,"_decode",lambda *a:pytest.fail("unexpected decode"))
    monkeypatch.setattr(private.io,"read",lambda *a:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="file exceeds limit"):
        private.read_private_file(artifact)


@descriptor_only
def test_metadata_permission_change_after_read_refused(artifact,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        value=original(fd,name,expected)
        artifact.chmod(0o644)
        return value
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="file changed"):
        private.read_private_file(artifact)


@pytest.mark.parametrize("fallback",[True,False])
def test_linked_metadata_parent_refused(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    linked=artifact.parent.parent/"linked"
    try:
        linked.symlink_to(artifact.parent,target_is_directory=True)
    except OSError:
        pytest.skip("symlink unavailable")
    with pytest.raises(ValueError,match="private input directory"):
        private.read_private_file(linked/artifact.name)


@descriptor_only
def test_metadata_descriptor_cleanup_on_open_failure(artifact,monkeypatch):
    captured=[]
    def fail(fd,name,expected):
        captured.append(fd)
        raise OSError("synthetic read failure")
    monkeypatch.setattr(private,"_read_at",fail)
    with pytest.raises(OSError,match="synthetic read failure"):
        private.read_private_file(artifact)
    assert len(captured)==1
    with pytest.raises(OSError):
        os.fstat(captured[0])


@pytest.mark.parametrize("fallback",[True,False])
def test_exact_metadata_size_boundary(artifact,monkeypatch,fallback):
    if fallback:
        monkeypatch.setattr(private,"supported",lambda:False)
    size=artifact.stat().st_size
    monkeypatch.setattr(private.qual,"MAX_JSON",size)
    assert private.read_private_file(artifact)=={"manifest":1}
    monkeypatch.setattr(private.qual,"MAX_JSON",size-1)
    with pytest.raises(ValueError,match="file exceeds limit"):
        private.read_private_file(artifact)


@descriptor_only
def test_metadata_symlink_replacement_before_open_refused(artifact,monkeypatch):
    outside=artifact.parent.parent/"other.json"
    io.write(outside,{"manifest":2})
    original=private._read_at
    def read(fd,name,expected):
        artifact.unlink()
        artifact.symlink_to(outside)
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises((OSError,ValueError)):
        private.read_private_file(artifact)


@descriptor_only
def test_metadata_fifo_replacement_before_open_refused(artifact,monkeypatch):
    original=private._read_at
    def read(fd,name,expected):
        artifact.unlink()
        os.mkfifo(artifact,0o600)
        return original(fd,name,expected)
    monkeypatch.setattr(private,"_read_at",read)
    with pytest.raises(ValueError,match="nonregular"):
        private.read_private_file(artifact)
