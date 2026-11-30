# Offline bundle investigation and lifecycle adapters

These commands connect the existing two-stage retained study bundle to
the existing investigation, inspection, version monitoring, observation
history and handoff-dependency engines. They do not define additional
finding categories, clinical scores, patient priorities or decision
authority.

Each operation independently replays the original bundle result on its
pinned input manifest, prepared stage and reference attachment. Native
engine receipts are preserved unchanged. Wrapper receipts bind the
native outputs to the original bundle context.

## Common input arguments

Both command modules use the original private directory interface:

    --input-dir PRIVATE_PRE
    --manifest manifest.json
    --manifest-pin PIN
    --prepared prepared.json
    --prepared-pin PIN

An operation consuming a reference snapshot also requires:

    --reference-dir PRIVATE_REFERENCE
    --attachment attachment.json
    --attachment-pin PIN
    --result result.json
    --result-pin PIN

All output files require --out in an existing private parent directory.
Outputs are exclusive and never replace earlier receipts. Inputs use
the exact same fixed filename rosters as the retained study bundle.
Errors are sanitized; success prints only schema, pin and research-only
status. Raw plans, reference evidence and all receipts remain subject
to approved storage and access restrictions.

The protected scope is derived from the independently pinned manifest,
not supplied as an interchangeable caller flag. Its original separation
audit and partition restrictions remain in force.

## Investigation and selected worklists

Use:

    python -m caeval.citation_retained_bundle_investigation_cli

The inventory command takes the common inputs and one snapshot. It
runs the existing canonical investigation inventory against the
original retained report. It retains the native inventory and records
the finding-count denominator for each partition. Finding categories
may overlap; they do not count independent clinical events.

Verify-inventory additionally takes --receipt and --receipt-pin and
reconstructs the exact wrapper and native inventory.

Worklist takes the common inputs, snapshot, --inventory,
--inventory-pin and --spec. The spec is the existing investigation
worklist selection contract:

    worklist_id
    selection_basis_sha256
    partition
    finding_ids
    page_size
    research_only

Select explicit finding identifiers from the pinned inventory. Use
null partition for matched studies, or a single protected partition
for protected studies. Empty selections remain empty. Finding order
and pagination are handled by the original worklist engine; neither
the selection nor page order constitutes clinical priority.

Verify-worklist takes the same inputs except --spec, which is taken
from the pinned receipt. It additionally requires the receipt and pin.
Page and verify-page require --worklist, --worklist-pin and the
zero-based --page-index. They produce or verify the exact original
native page receipt.

## Declared inspections

Freeze-inspection takes the worklist context and --spec. Its spec is
the existing inspection design contract, containing a protocol pin,
declared actor identities and the exact assignment roster. The
original engine refuses missing or duplicate assignments and unknown
actors.

Packet takes the worklist context, --design, --design-pin, --actor-id
and --page-index. It returns the existing native packet for that
declared actor and selected page. The actor ID is an operator
declaration, not authentication.

Report-inspection takes the worklist context, design and design pin,
plus --records. The original inspection record contract applies:
finding ID, fingerprint pin, assigned actor, packet pin, declared
status and basis pin. A missing record remains missing. Record statuses
do not modify physician evidence or close findings.

Verify-inspection reconstructs the original report and wrapper from
the same context and supplied records, comparing the independently
retained receipt and pin.

## Historical investigation comparison

Compare takes the common pre-reference context and two complete
reference snapshots. Prefix each snapshot argument with previous-
or current-. Each also requires the corresponding inventory and
inventory-pin arguments.

Both original bundle results and inventories independently replay on
the same immutable input and prepared stage. For protected snapshots
the original separation evidence must also match. The existing
investigation worklist comparison produces the native change report.

Verify-change adds receipt and receipt-pin. A finding that is no
longer observed is not proven remediated, and a changed finding is
not proof that either clinical reference is correct. Neither historical
inventory is superseded by this report.

## Lifecycle and dependency diagnostics

Use:

    python -m caeval.citation_retained_bundle_lifecycle_cli

Roster needs only the common pre-reference input arguments. It
independently replays preparation and derives the native monitor
entry roster before consuming references. Protected studies must
explicitly choose --partition qualification or external. Matched
studies must omit the partition. No external observation is collected.

Freeze takes a complete bundle snapshot and --spec, plus the same
partition selection rule. It delegates to the existing native cohort
monitor baseline. An empty protected partition cannot establish a
monitoring baseline.

Report takes the snapshot, --design, --design-pin, --observations
and --as-of. Observations must use the existing native observation
receipt contract. The original monitor produces the declared change
and missing-observation diagnostics. The wrapper preserves the native
receipt and count of entries requiring dependency review.

Verify adds --receipt and --receipt-pin. A missing observation is
not interpreted as unchanged. A clear declared observation is not
evidence of clinical safety or actual provider identity.

History requires the same original snapshot and monitoring design,
plus --checkpoints. Each checkpoint contains:

    observations
    as_of
    receipt
    receipt_sha256

The receipt here is the bundle-bound monitoring report. Each wrapper
is independently replayed and converted to the corresponding existing
native checkpoint. The original native history engine enforces its
cutoff and append-only observation requirements.

For a cumulative history with at least two checkpoints, supply
--expected-prior to bind the checkpoint immediately before the final
checkpoint to an independently retained native checkpoint digest.
Verify-history adds receipt and receipt-pin and replays the same
history. No hash chain alone proves actual chronology or observation
inventory completeness.

Dependencies takes two complete reference snapshots (previous- and
current- argument prefixes) on the same prepared study. It calls
the existing handoff dependency comparison. Reference-dependent
components and reference-free source lineage remain distinct.
Verify-dependencies reconstructs both native and wrapper receipts.

An original monitor baseline cannot be used with a different
reference-dependent handoff merely because the frozen collection and
evaluator artifacts have not changed. The comparison never
automatically rebinds the monitoring baseline, selects a physician
reference as truth, or invalidates institutional claims.

## Verification and release

The acceptance modules compare exact native inventories, worklists,
pages, inspector packets, inspection reports, monitoring baselines,
impact reports, historical checkpoints and dependency reports. They
cover matched and protected studies, missing observations, empty
selections, changed references, substituted pins and exclusive
publication.

The preceding Python jobs were cancelled following a concurrent
branch update; wheel, fixture, smoke and capability checks passed.
The latest concurrent monitoring commit has its own integration run.
The new adapter tests require a completed integration run and should
not be represented as already passing.

No adapter authenticates an inspector or provider, observes real
clinical behavior, validates an intended clinical use, performs
remediation, or authorizes deployment. These remain research-only
tools for approved evidence workflows.


## Within-operation replay reuse

Investigation worklist, page and inspection operations first independently
replay the bundle and the original native inventory. After that successful
verification, they pass the verified inventory to the original native
projection helpers rather than invoking a second full inventory replay
for each nested operation. Every subsequent invocation still replays the
original bundle and inventory; there is no cross-call verification cache,
persistent trust marker, or bypass for an unverified caller-provided
receipt.

Monitoring history likewise verifies its bundle context once per history
invocation, then reconstructs each supplied checkpoint against the same
verified native monitor context. The native history engine still checks
the entire original checkpoint roster, cumulative observations and
independently retained prior anchor. A changed checkpoint pin, observation
set, reference snapshot or monitor baseline remains a replay failure.

The regression tests instrument invocation counts and compare native
receipt parity, in addition to exercising stale pins, unknown actors,
wrong finding fingerprints and historical observation omission. This
removes redundant work without changing the existing receipt schemas
or their scientific interpretation. No wall-clock speedup is claimed
without completed benchmark measurements.

## Detached metadata denominator reconciliation

Detached export inspection also validates the existing attachment's
exact declared reference input roles, native schema and pin presence,
individual byte counts, aggregate canonical bytes and research-only
scope. Protected separation pins must agree with the corresponding
attachment entry; matched attachments cannot declare separation pins.

The existing detached lock and report cell rosters must match exactly.
Each report cell retains the locked task counts and response status.
Known task rosters must have the original comparison, paired and
policy report pins; absent reference evidence does not invent a
reference report pin. Unknown task rosters cannot claim report pins.
Reference-status, response and task counts are reconciled for each
partition and target arm.

The existing native handoff assembly helper reconstructs its
metadata projection from the detached original report and selected
supplements, checking exact equality with the detached handoff.
These checks do not replace the original full bundle replay, and
cannot prove the truth of rehashed but mutually consistent inputs.
The transport inspection receipt continues to state explicitly that
the original bundle has not independently replayed.


## Metadata preflight before raw study access

The investigation and lifecycle CLIs validate the independently supplied
manifest and prepared pins, then validate the supplied reference attachment
and result headers before opening the raw study directories. Investigation
commands additionally check the selected inventory's outer association
and its native original-report commitment. The worklist must bind that
inventory, the inspection design must bind the native worklist and
inventory, and a requested page must exist in the declared page roster.

Verification commands also check the supplied result receipt's schema,
independent pin and relevant study, snapshot, worklist, inspection or
monitor commitments before raw evidence access. Both headers and both
inventory receipts for historical investigation comparisons are checked
before either snapshot's raw reference directory is opened.

Lifecycle commands check the monitor design against the pinned handoff
and scope. For cumulative monitoring history, every supplied checkpoint
is checked for the exact expected wrapper/native schema, pinned wrapper,
study, attachment, monitor design, partition and declared cutoff. Both
reference snapshot headers are checked for dependency comparisons.
An invalid supplied prior anchor format is refused before raw reads;
whether a well-formed anchor matches the reconstructed history is still
decided by the native history engine.

These checks reduce unnecessary sensitive input access and wasted replay
work on already inconsistent requests. They do not authenticate authors,
make the data anonymous, or permit processing without approved access.
They deliberately do not validate scientific count fields or substitute
metadata integrity for the original full replay. A mutually consistent
but altered envelope may pass this preliminary check; it must still
replay exactly from the original locked evidence before publication.

Regression tests exercise wrong independent pins, rehashed association
conflicts, wrong native receipt links, impossible page indexes, monitor
partition conflicts, malformed historical checkpoints and forbidden
clinical-authority claims in matched and protected studies. Tests also
verify that semantically changed but correctly associated metadata
reaches the original replay and is refused there.
