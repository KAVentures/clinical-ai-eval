"""Exclusive, complete publication of prepared local evidence bytes.

This is a low-level shared writer for trusted local directories, not a
transactional clinical evidence database or a hostile-filesystem sandbox.
Callers retain responsibility for encoding, byte limits, directory policy
and independent semantic verification.
"""
import os
from pathlib import Path
import tempfile


def publish_bytes(path, data, *, prefix):
    """Flush a private same-directory file before exclusive publication.

    The destination is absent or contains complete prepared bytes; it is
    never overwritten by this operation. If the filesystem lacks hardlink
    support, fail closed. A process kill can leave an unpublished private
    temporary file. After publication, a directory-sync failure may leave
    the complete destination present despite the reported failure; reconcile
    against the independently expected digest instead of overwriting it.
    """
    destination = Path(path)
    parent = destination.parent
    fd, name = tempfile.mkstemp(prefix=prefix, dir=parent)
    tmp = Path(name)
    try:
        try:
            stream = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise
        with stream:
            written = stream.write(data)
            if written != len(data):
                raise OSError("incomplete evidence write")
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic exclusive publication; do not fall back to rename,
        # replacement or a partially written destination.
        os.link(tmp, destination)
    finally:
        tmp.unlink(missing_ok=True)
    if os.name == "posix":
        dfd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
