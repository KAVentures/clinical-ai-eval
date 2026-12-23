# Issue 160: independent allocation handoff and bounded ledger custody

Stage A integration work, on the draft successor #190. These changes do not
alter the frozen physician-validation protocol or qualify any evaluator,
population, endpoint, institution, clinical claim or deployment decision.

## Allocation and power acceptance

`tests_unit/test_issue160_allocation_power_handoff_oracle.py` independently
enumerates integer allocations, finite-population sampling outcomes and
adverse missing-label subsets. It checks objective ordering and deterministic
ties, constrained feasibility, exact rational design power and the canonical
allocation-to-protected-draw handoff. The planned campaign includes 90 seeded
small allocation grids, five ceiling-boundary cases and exhaustive small-frame
power comparisons. Synthetic frames and labels are not clinical evidence.

## Physical ledger and bounded native custody

- Version-1 standalone databases must have the original event-table DDL,
  column definitions and unique index. The reserved SQLite prefix is compared
  literally; the former LIKE underscore wildcard could hide foreign objects.
  Schema inspection now returns only two comparison booleans for at most two
  application objects. Validation occurs in the same transaction as replay
  and mutation. SQLite-owned statistics are not application tables.
- A shared bounded reader in `caeval/oversight_event_storage.py` checks
  cardinality, sequence, physical storage class, digest byte length,
  individual and cumulative sizes before fetching private event bytes.
  SQL caps the returned payload; replay checks the independent head pin
  and canonical event chain. The native caller retains its tighter limits,
  expected event count and expected byte count.
- Native study navigation enumerates bounded identifiers before loading a
  single binding. Binding, roster, event and access-log projections reject
  malformed or oversized fields. Native and offline inventory paths share
  the same checks. SQL projections reject malformed text alphabets and NULs
  before driver decoding. A failed check is not an empty or successful study.
- No migration, deletion, automatic repair, new schema version, change to
  the canonical event/dossier bytes, or change in clinical decision authority
  is intended. This is not a sandbox against hostile filesystem writers,
  a cryptographic actor signature, or a substitute for independent review.

## Reproduction

Run the focused Python 3.9/3.12 workflow or, from a complete checkout:

```sh
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests_unit/test_issue160_allocation_power_handoff_oracle.py \
  tests_unit/test_issue160_ledger_schema_recovery.py \
  tests_unit/test_issue160_native_event_storage_bounds.py \
  tests_unit/test_issue160_native_study_projection_bounds.py \
  tests_unit/test_issue160_shared_event_storage.py \
  tests_unit/test_oversight_study_ledger.py \
  tests_unit/test_oversight_native_audit.py
```

The adversarial regressions exercise lookalike databases containing authentic
copied event bytes, foreign objects, backup/restore, transaction rollback,
concurrent DDL attempts, oversized blobs, malformed identifiers and stored
roles, changing history between preflight and decoding, and recovery of
legitimate pinned histories.

## Verification performed in the development session

The full repository could not be cloned in the local execution environment
because GitHub DNS resolution failed. The exact shared reader was retrieved
through the repository connector and checked with `git hash-object`:
`905fa594ac41c8df89ecb196a31c3bff07218922`. An isolated local harness with
minimal audit-validator stand-ins and a synthetic JSON decoder passed 46
tests on both physical table layouts, including valid rows, sqlite3.Row,
metadata rejection before decoding, configured limits, second-pass changes
and invalid selectors. A concurrent follow-up strengthened digest decoding;
its exact blob `65d6005aac5207c73dbd002459c834fcda600bdb` passed all 48
isolated tests (including two malformed-UTF-8 cases). This was not a full
repository test run.

Separate local SQLite 3.46.1 probes reproduced the wildcard bug, checked
the original DDL and index metadata after ANALYZE, VACUUM and backup,
and checked the new bounded comparison against a foreign view with a
one-megabyte SQL definition. The native SQL identifier alphabet checks also
matched strict ASCII validation for 65,792 synthetic one- and two-byte suffix
cases, including malformed UTF-8 and embedded NULs. These are engineering
checks, not clinical
validation. Full repository and integration CI results must still be
obtained for the final head and merge checkout. Do not mark Stage A
complete or remove independent review requirements on this basis.
