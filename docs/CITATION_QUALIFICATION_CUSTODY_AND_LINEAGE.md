# Citation qualification custody, source lineage and reviewer diagnostics

This increment extends the standalone citation applicability research lane in
issue #160 §§2, 3, 6 and 8. It does not replace the canonical atomic citation
scorer, existing institutional access controls, protected probability audit or
physician validation programme. All workflows require independent scientific
and institutional governance before actual clinical use.

## Source lineage

Use the Python API in `caeval.citation_source_catalog` to prepare document
metadata and source-span entries. The document preparation helper hashes exact
UTF-8 text without normalization; spans use Unicode code-point offsets.
Extraction hashes bind the exact substring to the source version, declared
origin/acquisition basis and frozen catalog. Retain the original acquisition
record and raw source text separately under approved custody.

Use `python -m caeval.citation_source_catalog_cli` for the offline file interface:

- `freeze --spec catalog-spec.json --out catalog.json` freezes declared
  documents and source inventory with protocol/source-policy commitments.
- `extract --catalog catalog.json --catalog-pin PIN --documents retained.json
  --source-id ref-a --source-id ref-b --out extraction.json` verifies every
  retained document and emits exact canonical atomic source and metadata rows.
  The output contains source text and is restricted.
- `match --plan plan.json --plan-pin PLAN_PIN --catalog catalog.json
  --catalog-pin PIN --documents retained.json --source-policy-pin POLICY_PIN
  --out source-match.json` replays every embedded source and its provenance
  against the exact catalog and assessment cutoff.
- `verify` accepts the same inputs as match plus
  `--receipt source-match.json --receipt-pin MATCH_PIN`.

A cited source missing from a catalog is distinct from a source present in the
catalog but absent from the evaluated response's source inventory. Neither is
silently repaired. Catalog completeness, publisher authenticity and actual
execution of the source policy are explicitly unverified.

## Transactional review custody

Use `python -m caeval.citation_applicability_custody_cli`. All commands require
`--out`; mutations require `--confirm`. The output directory must already
exist and be private. Keep independently retained pins outside the database.

1. `create --plan plan.json --plan-pin PIN --db custody.sqlite3 --confirm
   --out created.json` initializes a new metadata-only database. Initial
   event head is 64 zero characters.
2. All subsequent database operations take `--plan`, `--plan-pin`,
   `--db`, and `--head`. Mutations also take `--actor`, `--at` in
   canonical UTC second precision (YYYY-MM-DDTHH:MM:SSZ), and `--confirm`.
3. `issue` with `--reviewer` commits a packet digest; the restricted
   output includes the deterministically reconstructed reviewer packet.
4. `register --submission review.json` verifies an exact review and
   records its digest under the same reviewer who was issued the packet.
5. `withdraw --reviewer REVIEWER --reason reviewer_withdrawal
   --basis-pin BASIS` retains withdrawn history but excludes that review
   from the active final roster. A withdrawn or previously registered
   review cannot be silently replaced in that plan.
6. `finalize --submission review1.json --submission review2.json`
   requires the exact active registered roster, replays the original
   evidence and commits a final report digest. Missing reviews remain
   missing. Finalization means the research artifact is frozen, not
   that any clinical conclusion has passed.
7. `invalidate --reason source_changed --basis-pin BASIS` invalidates
   the plan or finalized report without erasing history.
8. `export` with the exact current head returns the append-only event
   history and current checkpoint. `restore --events export.json`
   creates a new exclusive database from the externally retained head.

Each mutating operation uses a SQLite immediate transaction, replays the
existing chain, checks the expected head and validates the transition before
committing. Concurrent writers holding the same old head cannot both succeed.
If file publication fails after a committed transaction, exit status 3
and stdout provide the committed event head and checkpoint pins. Retain them
and export the committed ledger before another mutation. The reviewer packet
can be deterministically regenerated from the original plan; final reports
can be regenerated from the exact externally retained active submissions.

The database holds opaque identifiers and digests, not original clinical
source, response or review contents. Caller-supplied actor/time metadata
are not authentication or proof of historical chronology. Keep the
database and associated external vault protected. The SQLite database is
not a signed append-only log against a malicious administrator.

## Version-change assessment

The custody CLI also provides `compare --previous old.json
--previous-pin OLD --candidate new.json --candidate-pin NEW
--out impact.json` and `verify-change` with the same arguments plus
`--receipt impact.json --receipt-pin IMPACT`.

The impact receipt records added/removed/changed/unchanged sources,
segments, claims and citation pairs. Expiry at a new cutoff is a change
even when all source bytes remain identical. Every scope axis, declared
reviewer roster, source provenance and target identity can contribute
explicit re-review reasons. A change in surrounding response context
also affects otherwise unchanged claims. The receipt gives exact new
coverage and current-source task counts; it does not carry forward any
old reviewer conclusions or infer equivalence.

## Restricted dossier and aggregate

After finalization, export the event history and retain the independent
plan, report and event-head pins. The custody CLI `dossier` command
takes `--plan`, `--plan-pin`, `--report`, `--report-pin`,
`--events`, `--head`, repeated `--submission` arguments and `--out`.
The original report can be independently replayed even after invalidation;
the current report pointer is then null.

`verify-dossier` and `project` take `--dossier`, `--dossier-pin`,
`--plan-pin`, `--report-pin`, `--head`, and `--out`. The first
verifies the entire restricted artifact package; the second produces a
fixed-field aggregate projection only after replay. `inspect-projection`
takes `--projection` and `--projection-pin` and verifies structural
invariants, explicitly not underlying truth. `verify-projection` takes
both sets of pins and replays the original dossier to verify the projection.

The aggregate omits response/source text, source IDs, claim IDs, segment
IDs and reviewer IDs; counts and digests can still be sensitive. This is
a restricted metadata handoff, not an anonymization certificate. No
automatic transfer or institutional decision authority is implemented.

## Reviewer agreement research

The `caeval.citation_reviewer_agreement.report` API consumes the frozen plan
and exact independently submitted reviewer artifacts. It computes full
confusion matrices, paired-task coverage, observed agreement, chance
agreement, exact rational Cohen kappa where defined, and sharp logical
agreement bounds across the planned roster with absent labels. It reports
each applicability axis separately; agreement on indeterminate labels is
visible, and noncurrent/unavailable sources are outside the semantic review
task roster with their count retained. The module does not treat either
reviewer as truth, report confidence intervals assuming independent tasks,
infer measured physician time from task counts, or establish qualification.

## Testing and maturity

All fixtures committed with this increment are synthetic. New tests include
transactional SQLite roundtrip, concurrent stale-head rejection, invalidation,
private file publication failure recovery, exact source spans, modified source
bytes, independently pinned replay, complete denominator checks and exhaustive
small missing-label agreement cases.

A local extracted mathematical-kernel check used the committed agreement
function bodies and a minimal validation shim. It compared the logical
agreement bounds with every completion for 6,561 two-label/four-task and
4,096 three-label/three-task input rosters (10,657 cases); all passed.
This did not execute the full modules or committed pytest suites. Full local
Git checkout was attempted and failed because github.com could not be resolved.
The unchanged full CI matrix remains required before integration.

Actual source acquisition verification, authenticated independent reviewers,
institutional RBAC integration, clinical validation, real workflow studies,
approved deployment, and a complete release acceptance remain separate gates.
