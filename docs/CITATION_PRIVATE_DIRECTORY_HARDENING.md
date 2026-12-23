# Private retained evidence directory hardening

The offline citation study bundle operates on approved private
directories. These controls narrow accidental exposure and detectable
filesystem substitution. They do not authenticate an operator, provide
a secure vault, protect against a privileged administrator, or certify
the underlying clinical evidence.

## Fixed-role input reads

On platforms that expose directory-relative open and stat operations,
directory descriptors, and no-follow flags, the reader opens the
private directory once and retains that descriptor until every input
has been checked and decoded.

Before decoding, it validates the exact expected filename roster,
regular-file status, private POSIX permission bits, single-link status
and the per-file and aggregate raw byte budgets. Role names are
opaque canonical identifiers, never caller-selected paths. Extra or
missing files, duplicate roles, directory traversal, symbolic links,
hard links and nonregular members are refused.

Each file is opened relative to the retained directory descriptor,
without following symbolic links and with nonblocking open where
supported. The open descriptor must match its initial device, inode,
mode, size, modification and change time, and link count. Reads are
bounded to the initial size plus one byte, so a growing file cannot
cause an unbounded allocation. Strict UTF-8 and the existing duplicate
JSON key and nonfinite constant checks remain in effect.

After the final read, the reader checks the complete original roster
and metadata again, including earlier members. The visible directory
must still match the opened directory. A renamed or substituted root
therefore fails rather than being accepted as an unrelated detached
snapshot.

The portable path-based fallback preserves fixed-role, size and
permission checks and checks all members again after reading. It
does not claim the same descriptor-relative protection.

## Detached receipt inspection

The completion index is read first. Its independently supplied
digest must match before any other detached receipt is opened.
Only the application's fixed allowlisted roles may be selected by
the verified index. On descriptor-capable systems, the index and
all other members are read through the same retained directory
descriptor, with the index identity rechecked before other reads.

The aggregate raw file budget includes the index. Native receipt
schema, canonical digest, role-bound digest and cross-artifact
association checks remain unchanged. An integrity inspection still
does not establish independent replay of original clinical inputs.

## Detached evidence publication

The publication helper pre-encodes canonical JSON and checks the
aggregate output budget before creating a destination directory.
It never overwrites an existing destination.

Where descriptor-relative creation and deletion are supported, it
holds the private parent directory descriptor, creates an exclusive
private child directory, and creates every receipt using exclusive
no-follow file operations relative to that child descriptor. It
checks actual file metadata, handles short writes, and synchronizes
each completed member.

The completion index is written last, only after all other receipt
identities, the visible destination and the exact output roster
have been checked. The same associations are checked after the index
is written. On a detectable failure, the helper attempts to remove
only the completion marker that it actually created, never a
substituted directory entry. File and directory descriptors are closed
on all normal and exceptional paths.

If publication fails, a partial directory may remain. Do not retry
into it or accept it as a valid evidence export. Quarantine it under
the institution's approved process. Use a fresh private destination.
The full independently pinned inspection remains necessary before
using a published export.

The portable fallback retains exclusive path-based publication with
the completion index written last. It does not claim descriptor-bound
protection. Neither implementation guarantees crash-atomic directory
publication or storage durability across every filesystem.

## Early pinned metadata checks

Bundle CLI operations now validate independently supplied envelope
pins and study associations before opening raw study directories where
those metadata artifacts are available. The prepared stage must bind
the original manifest, a reference attachment must bind the prepared
stage, and a result must bind the exact manifest, prepared stage and
reference attachment.

Historical bundle comparison checks both snapshot headers before
opening either raw reference directory. Invalid result or attachment
pins fail before the corresponding sensitive reference files are read.
Investigation and lifecycle adapters reuse these metadata checks.

These checks are a preflight, not a substitute for the original
native replay. A correctly rehashed but semantically altered
research receipt still requires full independent verification.
No receipt acquires clinical authority through a metadata match.

## Regression coverage and limits

Synthetic tests cover fixed and malformed role rosters, aggregate
byte boundaries, malformed JSON, symbolic and hard links, FIFO
substitution, file growth and short reads, directory replacement,
earlier-member replacement, permission changes and descriptor cleanup.
Publication tests cover exact round trips, index-first pin rejection,
index replacement, parent and child substitution, short and failed
writes, partial marker cleanup, output roster mutation and exclusive
destination creation. Preflight tests assert that invalid pins and
cross-study associations are refused before raw input access.

The tests are committed for the existing integration CI. A passing
non-test workflow or an independently matching digest is not a
claim that the newly added tests have passed. Full integration
verification and institution-specific security review remain necessary.


## Individually supplied metadata

The three offline bundle command modules also check the explicitly
named metadata files: specifications, native pins, manifests, prepared
stages, reference attachments, results, investigation and inspection
receipts, observation records and checkpoint inventories. Place these
in existing private parent directories with private regular files.
A single-file metadata parent may contain unrelated files; those
are not read and do not become part of the study roster. Descriptor
relative reads validate the individual file's identity and reject
a substituted visible parent. The portable fallback retains the
same metadata permission, size and identity checks without claiming
descriptor-relative protection.

This intentionally tightens the offline bundle interface. Existing
native citation CLI operations are unchanged. Operators must move
publicly readable metadata into approved private storage before
using the hardened bundle commands.
