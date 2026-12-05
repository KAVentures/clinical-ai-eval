# Shared atomic publication of protected research evidence

The old standalone audit CLI created the final destination before writing
and flushing its contents. Its own docstring explicitly allowed a
partial final file after interruption. The restricted replay CLI already
used exclusive same-directory publication. This consolidation fix
extracts that byte-level operation and uses it from both existing paths.

The legacy writer keeps its original indented JSON plus newline and
32 MiB cap; the restricted writer retains canonical JSON plus newline,
its separate limit, and its existing owner-only directory validation.
There is no schema, digest, report, data-input, permission-scope or
clinical protocol change. Both writers now flush and fsync a private
temporary file, exclusively link it into the final path, remove the
temporary name, and fsync the parent on POSIX. No destructive fallback.

Fault injection exercises failure before final publication, after
publication during directory sync, six concurrent writers, existing and
dangling symlink destinations, byte-for-byte serialization, output limits
and distinct directory policies. A directory-sync failure after a
complete publication remains an uncertain receipt outcome: independently
verify the complete file against its expected digest rather than retry
overwriting. A hard process kill can leave an unpublished private
temporary file; this does not authenticate the filesystem or establish
clinical validity.

    python -m pytest -q tests_unit/test_issue160_atomic_evidence_publication.py

## Hard interruption and explicit custody recovery boundary

A real child process exits without executing cleanup just before the
exclusive link, just after the link, or after temporary-name cleanup
before directory fsync. Both writers are exercised. Before publication
only a private remnant exists; it is not an output receipt. After link
both names can refer to the same complete inode. The restricted reader
correctly rejects the multi-link state. After the writer is stopped,
an explicitly identified synthetic remnant can be removed in the test
and the exact independently pinned report reverified. Production does
not auto-adopt or delete such files. After cleanup but before directory
sync the final name contains complete bytes, not a partial report.
This models process interruption, not filesystem power-loss durability.
A short buffered write is also refused before publication.
