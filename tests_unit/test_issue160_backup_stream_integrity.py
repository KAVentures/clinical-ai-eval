"""Synthetic regression at the stopped-workspace backup stream boundary."""
import hashlib
import os
import stat

import pytest

from caeval import buyer_agent as buyer
from caeval import institution_backup as backup


@pytest.fixture
def source(tmp_path):
    p = tmp_path / "source.bin"
    p.write_bytes(bytes(range(256)) * 8193)
    return p


def expected(path):
    info = path.stat()
    return info.st_size, info.st_mtime_ns, info.st_ino


@pytest.mark.parametrize("data", [b"", b"fixture", bytes(range(256)) * 8193])
def test_hash_and_exclusive_copy_reproduce_exact_bytes(tmp_path, data):
    source = tmp_path / "source.bin"
    source.write_bytes(data)
    target = tmp_path / "target.bin"
    receipt = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    assert backup._read_file(source, expected(source)) == receipt
    assert backup._read_file(source, expected(source), target) == receipt
    assert target.read_bytes() == data
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0
    with pytest.raises(FileExistsError):
        backup._read_file(source, expected(source), target)
    assert target.read_bytes() == data


@pytest.mark.parametrize("mode", ["rb", "wb"])
def test_failed_stream_construction_closes_actual_descriptor(source, tmp_path, monkeypatch, mode):
    target = tmp_path / "target.bin"
    descriptors = []
    real = os.fdopen

    def fail(fd, requested):
        if requested == mode:
            os.fstat(fd)
            descriptors.append(fd)
            raise OSError("synthetic stream construction fault")
        return real(fd, requested)

    with monkeypatch.context() as patch:
        patch.setattr(backup.os, "fdopen", fail)
        with pytest.raises(OSError, match="synthetic stream construction fault"):
            backup._read_file(source, expected(source), target)
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
    # Low-level copy does not delete a caller-owned staging file.
    if mode == "rb":
        assert not target.exists()
    else:
        assert target.read_bytes() == b""


def test_short_write_is_not_reported_as_success(source, tmp_path, monkeypatch):
    target = tmp_path / "target.bin"
    real = os.fdopen

    class ShortWriter:
        def __init__(self, stream):
            self.stream = stream

        def write(self, data):
            return self.stream.write(data[:-1])

        def close(self):
            self.stream.close()

    def wrap(fd, mode):
        stream = real(fd, mode)
        return ShortWriter(stream) if mode == "wb" else stream

    monkeypatch.setattr(backup.os, "fdopen", wrap)
    with pytest.raises(buyer.BuyerError, match="incomplete backup file write"):
        backup._read_file(source, expected(source), target)
    assert target.stat().st_size < source.stat().st_size


def test_false_full_write_count_still_requires_exact_destination_size(source, tmp_path, monkeypatch):
    target = tmp_path / "target.bin"
    real = os.fdopen

    class MisreportingWriter:
        def __init__(self, stream):
            self.stream = stream

        def write(self, data):
            self.stream.write(data[:-1])
            return len(data)

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def wrap(fd, mode):
        stream = real(fd, mode)
        return MisreportingWriter(stream) if mode == "wb" else stream

    monkeypatch.setattr(backup.os, "fdopen", wrap)
    with pytest.raises(buyer.BuyerError, match="destination size differs"):
        backup._read_file(source, expected(source), target)


@pytest.mark.skipif(os.name != "posix", reason="POSIX link semantics")
def test_hardlinked_source_refused_before_copy(source, tmp_path):
    alias = tmp_path / "alias"
    os.link(source, alias)
    with pytest.raises(buyer.BuyerError, match="source changed"):
        backup._read_file(source, expected(source), tmp_path / "target")
    assert not (tmp_path / "target").exists()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFO")
def test_regular_file_replaced_by_fifo_does_not_block(source, tmp_path):
    pin = expected(source)
    source.unlink()
    os.mkfifo(source)
    # O_NONBLOCK prevents waiting indefinitely for a FIFO writer.
    with pytest.raises(buyer.BuyerError, match="source changed"):
        backup._read_file(source, pin, tmp_path / "target")
    assert not (tmp_path / "target").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX rename and open descriptor semantics")
def test_source_name_replaced_while_destination_syncs(source, tmp_path, monkeypatch):
    target = tmp_path / "target.bin"
    original = source.read_bytes()
    pin = expected(source)
    real_sync = os.fsync
    replaced = []

    def swap(fd):
        real_sync(fd)
        if not replaced:
            source.rename(tmp_path / "original.bin")
            source.write_bytes(original)
            os.utime(source, ns=(source.stat().st_atime_ns, pin[1]))
            replaced.append(True)

    monkeypatch.setattr(backup.os, "fsync", swap)
    with pytest.raises(buyer.BuyerError, match="source changed"):
        backup._read_file(source, pin, target)
    assert replaced
    assert target.read_bytes() == original
    assert source.read_bytes() == original


@pytest.mark.skipif(os.name != "posix", reason="POSIX metadata semantics")
def test_source_permissions_change_during_copy_is_detected(source, tmp_path, monkeypatch):
    target = tmp_path / "target.bin"
    pin = expected(source)
    original_mode = stat.S_IMODE(source.stat().st_mode)
    real_sync = os.fsync

    def change(fd):
        real_sync(fd)
        source.chmod(original_mode ^ stat.S_IXUSR)

    monkeypatch.setattr(backup.os, "fsync", change)
    with pytest.raises(buyer.BuyerError, match="source changed"):
        backup._read_file(source, pin, target)
    assert stat.S_IMODE(source.stat().st_mode) != original_mode


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlink semantics")
@pytest.mark.parametrize("existing", [True, False])
def test_destination_symlink_is_never_followed(source, tmp_path, existing):
    outside = tmp_path / "outside"
    if existing:
        outside.write_bytes(b"untouched")
    target = tmp_path / "target"
    target.symlink_to(outside)
    with pytest.raises(FileExistsError):
        backup._read_file(source, expected(source), target)
    assert target.is_symlink()
    assert outside.exists() is existing
    if existing:
        assert outside.read_bytes() == b"untouched"


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    buyer.init(root, "Synthetic institution", "Decision support", "ED", "SE")
    (root / "synthetic.bin").write_bytes(b"fixture bytes")
    return root


def corrupt_copy(monkeypatch, directory_name):
    original = backup._read_file
    changed = []

    def copy_then_corrupt(source, pin, target=None):
        receipt = original(source, pin, target)
        if target is not None and directory_name in target.parts and target.name == "synthetic.bin":
            target.write_bytes(b"X" * pin[0])
            changed.append(target)
        return receipt

    monkeypatch.setattr(backup, "_read_file", copy_then_corrupt)
    return changed


def test_create_does_not_publish_manifest_for_corrupted_destination(workspace, tmp_path, monkeypatch):
    destination = tmp_path / "checkpoint"
    changed = corrupt_copy(monkeypatch, "checkpoint")
    published = []
    original = buyer._write_json

    def observe(path, *args, **kwargs):
        if path.name == backup.MANIFEST:
            published.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(buyer, "_write_json", observe)
    with pytest.raises(buyer.BuyerError, match="backup file changed"):
        backup.create(workspace, destination, services_stopped=True)
    assert len(changed) == 1
    assert not published
    assert not destination.exists()
    assert (workspace / "synthetic.bin").read_bytes() == b"fixture bytes"


def test_restore_refuses_corrupted_stage_before_relocation(workspace, tmp_path, monkeypatch):
    checkpoint = tmp_path / "checkpoint"
    receipt = backup.create(workspace, checkpoint, services_stopped=True)
    destination = tmp_path / "restored"
    changed = corrupt_copy(monkeypatch, ".restore-staging")
    original = backup._procurement_paths

    def observe(root, source_root):
        if ".restore-staging" in root.parts:
            raise AssertionError("corrupted stage reached relocation")
        return original(root, source_root)

    monkeypatch.setattr(backup, "_procurement_paths", observe)
    with pytest.raises(buyer.BuyerError, match="backup file changed"):
        backup.restore(checkpoint, destination, services_stopped=True,
                       expected_backup_id=receipt["backup_id"])
    assert len(changed) == 1
    assert not destination.exists()
    assert backup.check(checkpoint, expected_backup_id=receipt["backup_id"]) == receipt


def test_create_refuses_changed_protected_checkpoint(workspace, tmp_path, monkeypatch):
    destination = tmp_path / "checkpoint"
    seen = []

    def different(root):
        seen.append(root)
        return {"synthetic": len(seen)}

    monkeypatch.setattr(backup, "_sqlite_check", different)
    with pytest.raises(buyer.BuyerError, match="protected metadata checkpoint changed during backup"):
        backup.create(workspace, destination, services_stopped=True)
    assert seen == [workspace, workspace]
    assert not destination.exists()


def test_create_refuses_mismatching_copied_protected_checkpoint(workspace, tmp_path, monkeypatch):
    destination = tmp_path / "checkpoint"

    def different(root):
        return {"synthetic": "copied" if root == destination / "workspace" else "original"}

    monkeypatch.setattr(backup, "_sqlite_check", different)
    with pytest.raises(buyer.BuyerError, match="copied protected metadata checkpoint differs"):
        backup.create(workspace, destination, services_stopped=True)
    assert not destination.exists()


def test_verify_refuses_new_file_during_semantic_inspection(workspace, tmp_path, monkeypatch):
    checkpoint = tmp_path / "checkpoint"
    receipt = backup.create(workspace, checkpoint, services_stopped=True)
    original = backup._sqlite_check

    def mutate(root):
        result = original(root)
        (root / "late-file").write_bytes(b"unexpected")
        return result

    monkeypatch.setattr(backup, "_sqlite_check", mutate)
    with pytest.raises(buyer.BuyerError, match="backup changed during verification"):
        backup.check(checkpoint, expected_backup_id=receipt["backup_id"])


def test_verify_refuses_manifest_replacement_during_semantic_inspection(workspace, tmp_path, monkeypatch):
    checkpoint = tmp_path / "checkpoint"
    receipt = backup.create(workspace, checkpoint, services_stopped=True)
    original = backup._sqlite_check

    def mutate(root):
        result = original(root)
        (checkpoint / backup.MANIFEST).write_text("{}")
        return result

    monkeypatch.setattr(backup, "_sqlite_check", mutate)
    with pytest.raises(buyer.BuyerError, match="unsupported backup manifest"):
        backup.check(checkpoint, expected_backup_id=receipt["backup_id"])


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_manifest_rejects_nonfinite_numbers(tmp_path, literal):
    path = tmp_path / backup.MANIFEST
    path.write_text('{"value":' + literal + '}')
    with pytest.raises(buyer.BuyerError, match="nonfinite|invalid backup manifest encoding"):
        backup._manifest(tmp_path)


@pytest.mark.parametrize("limit,allowed", [(2, True), (1, False), (3, True)])
def test_manifest_byte_limit(tmp_path, monkeypatch, limit, allowed):
    path = tmp_path / backup.MANIFEST
    path.write_bytes(b"{}")
    monkeypatch.setattr(backup, "MAX_MANIFEST", limit)
    if allowed:
        assert backup._manifest_bytes(path) == b"{}"
    else:
        with pytest.raises(buyer.BuyerError, match="oversized"):
            backup._manifest_bytes(path)


@pytest.mark.skipif(os.name != "posix", reason="POSIX hardlink and symlink semantics")
@pytest.mark.parametrize("kind", ["hardlink", "symlink"])
def test_manifest_link_refused(tmp_path, kind):
    outside = tmp_path / "outside"
    outside.write_bytes(b"{}")
    path = tmp_path / backup.MANIFEST
    if kind == "hardlink":
        os.link(outside, path)
    else:
        path.symlink_to(outside)
    with pytest.raises(buyer.BuyerError, match="missing or oversized"):
        backup._manifest_bytes(path)
    assert outside.read_bytes() == b"{}"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFO")
def test_manifest_fifo_swap_after_initial_stat_is_not_blocking(tmp_path, monkeypatch):
    path = tmp_path / backup.MANIFEST
    path.write_bytes(b"{}")
    real = backup._open_stream

    def swap(target, flags, mode, permissions=0o600):
        path.unlink()
        os.mkfifo(path)
        return real(target, flags, mode, permissions)

    monkeypatch.setattr(backup, "_open_stream", swap)
    with pytest.raises(buyer.BuyerError, match="manifest changed during read"):
        backup._manifest_bytes(path)


@pytest.mark.skipif(os.name != "posix", reason="POSIX rename and open descriptor semantics")
def test_manifest_name_replaced_after_read_refused(tmp_path, monkeypatch):
    path = tmp_path / backup.MANIFEST
    path.write_bytes(b"{}")
    real = backup._open_stream

    class SwapAfterRead:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            path.rename(tmp_path / "old")
            path.write_bytes(data)
            return data

    monkeypatch.setattr(backup, "_open_stream",
                        lambda *args, **kwargs: SwapAfterRead(real(*args, **kwargs)))
    with pytest.raises(buyer.BuyerError, match="manifest changed during read"):
        backup._manifest_bytes(path)


def test_restore_publication_detects_corruption_after_move(workspace,tmp_path,monkeypatch):
    from pathlib import Path
    checkpoint=tmp_path/"checkpoint"
    receipt=backup.create(workspace,checkpoint,services_stopped=True)
    dest=tmp_path/"restored"
    original=Path.rename
    seen=[]
    def corrupt(path,target):
        result=original(path,target)
        if path.parent.name==".restore-staging" and path.name!=buyer.STATE_FILE and not seen:
            seen.append(path.name)
            target=Path(target)
            victim=target if target.is_file() else next((p for p in target.rglob("*") if p.is_file()),None)
            if victim is not None:
                victim.write_bytes(b"changed")
            else:
                (target/"unexpected").write_bytes(b"changed")
        return result
    monkeypatch.setattr(Path,"rename",corrupt)
    with pytest.raises(buyer.BuyerError,match="restore publication|backup inventory|backup file changed"):
        backup.restore(checkpoint,dest,services_stopped=True,expected_backup_id=receipt["backup_id"])
    assert seen
    assert not dest.exists()


def test_restore_does_not_remove_substituted_destination(workspace,tmp_path,monkeypatch):
    checkpoint=tmp_path/"checkpoint"
    receipt=backup.create(workspace,checkpoint,services_stopped=True)
    dest=tmp_path/"restored"
    original=backup._publish_restore
    moved=tmp_path/"original-reserved"
    def replace(stage,target,identity):
        target.rename(moved)
        target.mkdir()
        (target/"unrelated").write_bytes(b"preserve")
        return original(moved/stage.name,target,identity)
    monkeypatch.setattr(backup,"_publish_restore",replace)
    with pytest.raises(buyer.BuyerError,match="destination directory changed"):
        backup.restore(checkpoint,dest,services_stopped=True,expected_backup_id=receipt["backup_id"])
    assert (dest/"unrelated").read_bytes()==b"preserve"
    assert not (dest/buyer.STATE_FILE).exists()
    assert moved.is_dir()


def test_restore_marker_is_last_and_final_inventory_is_verified(workspace,tmp_path,monkeypatch):
    from pathlib import Path
    checkpoint=tmp_path/"checkpoint"
    receipt=backup.create(workspace,checkpoint,services_stopped=True)
    dest=tmp_path/"restored"
    original=Path.rename
    names=[]
    def observe(path,target):
        if path.parent.name==".restore-staging":
            assert not (dest/buyer.STATE_FILE).exists()
            names.append(path.name)
        return original(path,target)
    monkeypatch.setattr(Path,"rename",observe)
    backup.restore(checkpoint,dest,services_stopped=True,expected_backup_id=receipt["backup_id"])
    assert names[-1]==buyer.STATE_FILE
    assert buyer.load(dest)==buyer.load(workspace)


def test_restore_never_exposes_marker_when_extra_nested_file_appears(workspace,tmp_path,monkeypatch):
    from pathlib import Path
    nested=workspace/"extra-fixture"
    nested.mkdir()
    (nested/"original").write_bytes(b"fixture")
    checkpoint=tmp_path/"checkpoint"
    receipt=backup.create(workspace,checkpoint,services_stopped=True)
    dest=tmp_path/"restored"
    original=Path.rename
    seen=[]
    def inject(path,target):
        if path.parent.name==".restore-staging" and path.name==buyer.STATE_FILE:
            raise AssertionError("invalid nested inventory reached state publication")
        result=original(path,target)
        if path.parent.name==".restore-staging" and path.name=="extra-fixture":
            (Path(target)/"unexpected").write_bytes(b"unexpected")
            seen.append(True)
        return result
    monkeypatch.setattr(Path,"rename",inject)
    with pytest.raises(buyer.BuyerError,match="backup inventory changed"):
        backup.restore(checkpoint,dest,services_stopped=True,expected_backup_id=receipt["backup_id"])
    assert seen
    assert not dest.exists()
