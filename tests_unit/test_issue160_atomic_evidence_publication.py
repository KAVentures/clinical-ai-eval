"""Fault injection at the shared evidence publication boundary.

Uses actual private local files and real concurrent exclusive links. No
clinical data. The tests distinguish pre-publication failure from an
uncertain directory-sync outcome after a complete file was published.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import stat
import subprocess
import sys
import threading

import pytest

from caeval import oversight_atomic_publish as publication
from caeval import oversight_audit as audit
from caeval import oversight_audit_cli as legacy
from caeval import oversight_replay_io as restricted


VALUE = {"schema": "synthetic/1", "payload": {"fictional": ["\u03b1", 1, None, False]}}


@pytest.fixture
def private(tmp_path):
    path = tmp_path / "private"
    path.mkdir(mode=0o700)
    return path


def expected_bytes(writer, value):
    if writer is legacy._write:
        return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True,
                           allow_nan=False) + "\n").encode("ascii")
    return audit._canonical(value) + b"\n"


WRITERS = (legacy._write, restricted.write)


def assert_private_complete(path, expected):
    assert path.is_file() and not path.is_symlink()
    assert path.read_bytes() == expected
    assert path.stat().st_nlink == 1
    if os.name == "posix":
        assert not path.stat().st_mode & 0o077


@pytest.mark.parametrize("writer", WRITERS)
def test_preserves_exact_legacy_and_restricted_serialization(private, writer):
    out = private / "result.json"
    writer(out, VALUE)
    assert_private_complete(out, expected_bytes(writer, VALUE))
    assert json.loads(out.read_bytes()) == VALUE
    assert set(private.iterdir()) == {out}
    with pytest.raises(FileExistsError):
        writer(out, {"changed": True})
    assert_private_complete(out, expected_bytes(writer, VALUE))
    assert set(private.iterdir()) == {out}


@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("stage", ["open", "file-sync", "link"])
def test_failure_before_publication_leaves_no_final_or_temporary_file(private, writer, stage, monkeypatch):
    out = private / "result.json"
    called = []

    def fail(*args, **kwargs):
        called.append(stage)
        raise OSError("synthetic private fault")

    if stage == "open":
        monkeypatch.setattr(publication.os, "fdopen", fail)
    elif stage == "file-sync":
        monkeypatch.setattr(publication.os, "fsync", fail)
    else:
        monkeypatch.setattr(publication.os, "link", fail)
    with pytest.raises(OSError, match="synthetic private fault"):
        writer(out, VALUE)
    assert called == [stage]
    assert not out.exists()
    assert not list(private.iterdir())


@pytest.mark.parametrize("writer", WRITERS)
def test_link_observes_only_fully_flushed_private_bytes(private, writer, monkeypatch):
    out = private / "result.json"
    real_link = os.link
    real_sync = os.fsync
    synced = []
    observed = []

    def fsync(fd):
        synced.append(stat.S_ISREG(os.fstat(fd).st_mode))
        return real_sync(fd)

    def link(source, destination):
        assert not out.exists()
        assert source.parent == destination.parent == private
        assert synced == [True]
        assert source.read_bytes() == expected_bytes(writer, VALUE)
        if os.name == "posix":
            assert not source.stat().st_mode & 0o077
        observed.append(source.name)
        return real_link(source, destination)

    monkeypatch.setattr(publication.os, "fsync", fsync)
    monkeypatch.setattr(publication.os, "link", link)
    writer(out, VALUE)
    assert len(observed) == 1
    assert synced == ([True, False] if os.name == "posix" else [True])
    assert_private_complete(out, expected_bytes(writer, VALUE))
    assert set(private.iterdir()) == {out}


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory fsync")
@pytest.mark.parametrize("writer", WRITERS)
def test_failure_after_exclusive_publication_preserves_complete_evidence(private, writer, monkeypatch):
    out = private / "result.json"
    real_sync = os.fsync

    def fsync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            assert out.exists()
            assert out.read_bytes() == expected_bytes(writer, VALUE)
            raise OSError("synthetic directory sync failure")
        return real_sync(fd)

    with monkeypatch.context() as m:
        m.setattr(publication.os, "fsync", fsync)
        with pytest.raises(OSError, match="directory sync failure"):
            writer(out, VALUE)
    assert_private_complete(out, expected_bytes(writer, VALUE))
    assert set(private.iterdir()) == {out}
    # A caller cannot overwrite a complete but unacknowledged result.
    with pytest.raises(FileExistsError):
        writer(out, {"another": "report"})
    assert_private_complete(out, expected_bytes(writer, VALUE))


@pytest.mark.parametrize("writer", WRITERS)
def test_six_simultaneous_writers_publish_exactly_one_complete_value(private, writer):
    out = private / "contested.json"
    barrier = threading.Barrier(6, timeout=10)
    values = [{"writer": i, "data": str(i) * 65536} for i in range(6)]

    def compete(value):
        barrier.wait()
        try:
            writer(out, value)
            return True, value
        except FileExistsError:
            return False, value

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(compete, values))
    winners = [value for accepted, value in results if accepted]
    assert len(winners) == 1
    assert_private_complete(out, expected_bytes(writer, winners[0]))
    assert set(private.iterdir()) == {out}


@pytest.mark.skipif(os.name != "posix", reason="POSIX linked destination tests")
@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("existing", [True, False])
def test_existing_or_dangling_symlink_destination_not_replaced(private, writer, existing):
    target = private / "target.json"
    if existing:
        target.write_bytes(b"untouched")
    out = private / "linked.json"
    out.symlink_to(target)
    with pytest.raises(FileExistsError):
        writer(out, VALUE)
    assert out.is_symlink()
    if existing:
        assert target.read_bytes() == b"untouched"
        assert set(private.iterdir()) == {target, out}
    else:
        assert not target.exists()
        assert set(private.iterdir()) == {out}


def test_legacy_size_cap_checked_before_temporary_file(private, monkeypatch):
    out = private / "large.json"
    monkeypatch.setattr(legacy, "MAX_BYTES", 10)
    with pytest.raises(audit.AuditError, match="output exceeds limit"):
        legacy._write(out, VALUE)
    assert not list(private.iterdir())


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory policy")
def test_preserves_distinct_legacy_and_restricted_directory_policy(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o755)
    legacy._write(shared / "legacy.json", VALUE)
    assert_private_complete(shared / "legacy.json", expected_bytes(legacy._write, VALUE))
    with pytest.raises(audit.AuditError, match="owner-only"):
        restricted.write(shared / "restricted.json", VALUE)
    assert set(shared.iterdir()) == {shared / "legacy.json"}


def test_cli_refusal_after_prepublication_failure_does_not_leak_path(private, capsys, monkeypatch):
    seed = private / "synthetic-private-seed.json"
    seed.write_text(json.dumps({"seed_hex": "12" * 32}), encoding="ascii")
    output = private / "private-output.json"
    def fail(*args, **kwargs):
        raise OSError(str(output))
    monkeypatch.setattr(publication.os, "link", fail)
    assert legacy.main(["commit-seed", "--seed", str(seed), "--output", str(output)]) == 2
    captured = capsys.readouterr()
    assert not captured.out and "private-output" not in captured.err
    assert not output.exists()
    assert set(private.iterdir()) == {seed}


# The child deliberately exits without running Python finally blocks.
# This exercises actual process interruption, not just a caught error.
# Input is fictional JSON on stdin, not a credential or real clinical case.
INTERRUPT_CHILD = r"""
import json
import os
from pathlib import Path
import stat
import sys
from caeval import oversight_atomic_publish as publication
from caeval import oversight_audit_cli as legacy
from caeval import oversight_replay_io as restricted

writer = legacy._write if sys.argv[1] == "legacy" else restricted.write
stage = sys.argv[2]
target = Path(sys.argv[3])
value = json.load(sys.stdin)
real_link = os.link
real_sync = os.fsync

def link(source, destination):
    if stage == "before-link":
        os._exit(91)
    real_link(source, destination)
    if stage == "after-link":
        os._exit(91)

def sync(fd):
    if stage == "before-directory-sync" and stat.S_ISDIR(os.fstat(fd).st_mode):
        os._exit(91)
    return real_sync(fd)

publication.os.link = link
publication.os.fsync = sync
writer(target, value)
raise AssertionError("interruption hook did not execute")
"""


@pytest.mark.skipif(os.name != "posix", reason="POSIX link and directory-sync process recovery")
@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("stage", ["before-link", "after-link", "before-directory-sync"])
def test_hard_process_interruption_does_not_expose_partial_final_bytes(private, writer, stage):
    out = private / "interrupted.json"
    report = audit._seal("synthetic-publication-receipt/1", VALUE)
    expected = expected_bytes(writer, report)
    name = "legacy" if writer is legacy._write else "restricted"
    result = subprocess.run(
        [sys.executable, "-c", INTERRUPT_CHILD, name, stage, str(out)],
        input=json.dumps(report).encode("ascii"), capture_output=True,
        timeout=20, check=False,
    )
    assert result.returncode == 91, result.stderr.decode("utf-8", errors="replace")
    assert result.stdout == b"" and result.stderr == b""
    prefix = ".audit-unpublished-" if name == "legacy" else ".replay-unpublished-"
    remnants = list(private.glob(prefix + "*"))
    if stage == "before-link":
        assert not out.exists()
        assert len(remnants) == 1
        remnant = remnants[0]
        assert_private_complete(remnant, expected)
        # A stopped writer's remnant is not a published receipt. An
        # explicit fresh operation may publish the intended destination;
        # it cannot silently adopt or delete the independent remnant.
        writer(out, report)
        assert_private_complete(out, expected)
        assert remnant.exists()
        assert remnant.stat().st_ino != out.stat().st_ino
        assert audit._open(restricted.read(out), report["schema"], report["sha256"]) == VALUE
        remnant.unlink()
    elif stage == "after-link":
        assert out.exists() and out.read_bytes() == expected
        assert len(remnants) == 1
        remnant = remnants[0]
        assert remnant.read_bytes() == expected
        assert os.path.samefile(remnant, out)
        assert out.stat().st_nlink == 2
        # Restricted custody intentionally rejects multiple hardlinks.
        # Neither an apparently complete file nor its name substitutes
        # for independent exact-byte/report verification.
        with pytest.raises(audit.AuditError, match="restricted replay file"):
            restricted.read(out)
        with pytest.raises(FileExistsError):
            writer(out, {"other": "report"})
        assert out.read_bytes() == expected
        # This is explicit *test-only* cleanup of the known synthetic
        # remnant after the child has exited; no automatic recovery
        # procedure is introduced into production. Verify both names.
        assert os.path.samefile(remnant, out)
        assert json.loads(out.read_bytes()) == report
        audit._open(report, report["schema"], report["sha256"])
        remnant.unlink()
        assert_private_complete(out, expected)
    else:
        assert remnants == []
        assert_private_complete(out, expected)
    assert set(private.iterdir()) == {out}
    assert restricted.read(out) == report
    assert audit._open(restricted.read(out), report["schema"], report["sha256"]) == VALUE
    with pytest.raises(FileExistsError):
        writer(out, {"wrong": True})
    assert_private_complete(out, expected)


def test_atomic_writer_rejects_short_write_without_final_publication(private, monkeypatch):
    out = private / "short-write.json"
    real_open = publication.os.fdopen

    class ShortWriter:
        def __init__(self, fd, mode):
            self.stream = real_open(fd, mode)

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def write(self, data):
            return self.stream.write(data[:-1])

    monkeypatch.setattr(publication.os, "fdopen", ShortWriter)
    with pytest.raises(OSError, match="incomplete evidence write"):
        publication.publish_bytes(out, b"complete evidence", prefix=".audit-unpublished-")
    assert not list(private.iterdir())
