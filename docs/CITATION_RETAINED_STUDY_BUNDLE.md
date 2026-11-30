# Offline retained study bundle and detached receipts

The retained study bundle is an operator convenience layer over the
existing matched/protected citation evaluation engines. It is not a
second scoring engine or a safety-case decision service. It commits
the exact original inputs, runs the existing pre-reference lock and
subsequent report calculations, and retains original native receipts.
Clinical validation, actual provider execution, prospective registration
and deployment authorization remain unestablished.

## Private directory layout

Run the following module on approved offline infrastructure:

    python -m caeval.citation_retained_study_bundle_cli

Create a private pre-reference directory with exactly the following
fixed filenames for a matched study:

    cohort_design.json
    inventory.json
    evaluator_design.json
    design.json
    plans.json
    attempt_sets.json

For a protected study, design.json contains the protected retained
design. Include these additional exact files:

    split.json
    policy_design.json
    retained_design.json

The other files contain the native artifacts and roster arrays already
required by the existing retained study commands. Do not put physician
reference evidence, separation access logs, credentials, or unrelated
files in this directory.

On POSIX, the directory and its files must not have group or other
permission bits set. The reader rejects nonregular or linked files,
missing files, unexpected files and aggregate size violations. The
fixed role names, not artifact content, determine which files are read.
File metadata is checked before and after each read. These checks do
not replace filesystem authorization, approved storage, protection
against a malicious administrator, or a governed custody system.

## Freeze the input manifest and prepare

Maintain a separate pins.json file mapping each envelope role to its
independently retained native SHA-256 pin. Do not obtain an alleged
independent pin solely by reading an untrusted artifact. The arrays
plans and attempt_sets do not carry separate native envelope pins.

The spec file contains exactly:

- handoff_spec: the existing handoff design specification.
- selected_components: a distinct subset of group_routing,
  group_integrity, and source_lineage.
- research_only: true.

The selected component roster is frozen, not silently changed at
report time. It may intentionally omit a required component, in which
case the original handoff marks that requirement missing. Such a
partial handoff is not evidence that the missing diagnostics found no
defects.

Freeze the role-bound input manifest:

    freeze --scope matched --input-dir PRIVATE_PRE       --pins pins.json --spec spec.json --out manifest.json

For protected studies use --scope protected. All native envelopes
are checked against their independently supplied pins. The manifest
also records canonical input bytes and a role-bound digest for each
input. Array order is committed exactly; whitespace in input JSON
files is not part of the canonical commitment. The manifest is a
collection artifact, not proof of actual prospective registration.

Retain the manifest digest independently, then run:

    prepare --input-dir PRIVATE_PRE --manifest manifest.json       --manifest-pin PIN --out prepared.json

Prepare replays the original native inputs and creates the existing
reference-free artifact lock, frozen handoff design, and the original
source lineage report if selected. It never accepts a reference
evidence directory. The prepared receipt contains these exact original
artifacts and does not embed raw response plans or attempt sets.

Verify-prepared additionally requires --prepared and --prepared-pin,
and replays the same preparation from the original directory. Outputs
are exclusive files in an existing private parent directory.

## Attach physician reference evidence

Create a distinct private reference directory. Matched studies contain
only evidence.json, the original cohort reference evidence array.
An empty array is an explicit absent-reference snapshot, not a
negative clinical label.

Protected studies require the following exact files:

    evidence.json
    access.json
    attestations.json
    as_of.json
    separation_receipt.json

As_of.json is the original cutoff as a JSON string. Preserve the
independently retained separation report pin.

Run freeze-attachment with --prepared, --prepared-pin, --reference-dir,
and --out. Add --separation-pin for protected studies. This binds the
exact reference inputs to the independently pinned prepared stage. It
does not replace the original pre-reference manifest or lock.

Freeze-attachment validates the prepared envelope pin, not the
underlying original inputs; full preparation replay is mandatory in
the following report and verification commands.

Report requires --input-dir, --manifest, --manifest-pin, --prepared,
--prepared-pin, --reference-dir, --attachment, --attachment-pin and
--out. The report independently reconstructs preparation and reference
attachment, runs the existing retained report, runs the selected
supplemental diagnostics, and independently replays the consolidated
handoff. Every output is the original native artifact from that engine.
It does not synthesize reference labels, route metrics, or clinical
authority.

Verify additionally requires --receipt and --receipt-pin and recreates
the entire original result. All required components can replay even
when physician labels are missing, source defects exist, or declared
separation metadata is not clear. Component completeness is not a
favorable clinical result.

## Historical snapshots

Preserve the original pre-reference directory, manifest, and prepared
stage. For each new or withdrawn reference snapshot, create a distinct
reference directory, attachment and result, with independently retained
pins. Never edit a previously retained snapshot.

Compare-references requires the original input directory, manifest and
prepared stage arguments plus two complete sets of:

    --previous-reference-dir
    --previous-attachment
    --previous-attachment-pin
    --previous-result
    --previous-result-pin

Use the corresponding current-prefixed options for the second snapshot.
Verify-change additionally requires the change receipt and its pin.
Both complete bundle results independently replay on the same
pre-reference stage. The existing reference revision engine computes
all label and fixed-outcome transitions. For protected snapshots the
separation evidence must be identical; a changed audit must be
reviewed separately. No prior reference is automatically superseded.

## Detach original native receipts

Use export with the original report inputs, --result, --result-pin,
and --out-dir. The destination directory must not already exist, and
its parent must be private. The original bundle is independently
replayed before any export publication.

The fixed base receipt files are:

    input_manifest.json
    pre_reference_lock.json
    handoff_design.json
    reference_attachment.json
    original_report.json
    handoff.json

Selected supplemental components add their corresponding native
receipt files. The index is published last as index.json. It preserves
native schema, native pin, role-bound digest and canonical byte
count for every detached receipt. Raw input arrays, source text and
raw evaluator responses are not exported. The files remain sensitive:
small counts, opaque identifiers and digest commitments are not
anonymization.

A publication failure can leave a partial directory without an index.
Such a directory is not a complete export. Do not resume over it or
reuse its path; an approved operator may quarantine it. Exclusive
publication does not claim crash-atomic directory durability.

Inspect-export takes --export-dir, --index-pin and --out. It checks the
independently retained index and exact detached file inventory. Its
inspection receipt explicitly says the original bundle was not
independently replayed. A valid detached index is not proof of author
identity or scientific validity.

Verify-export also requires the original report inputs, result and
result-pin. It replays the original bundle, reconstructs the detached
index and every original receipt and compares them exactly. This is
the stronger verification path, which requires access to the
approved original evidence.

## Resource and operational limits

Individual JSON artifacts retain the existing canonical and raw size
limits. The operator layer additionally caps aggregate input
canonical bytes and raw directory bytes at 48 MiB, and each prepared,
attached, result or change bundle at 24 MiB. Detached receipt exports
are bounded at 48 MiB including the publication index. Excess inputs
fail closed instead of silently truncating study denominators. Large
studies may use the existing individual native receipt commands
rather than the convenience bundle.

The CLI prints only schema, pin and research-only status on successful
publication. Errors are sanitized and do not echo raw inputs or local
paths. Output artifacts still require approved private custody.
The convenience layer does not implement hospital authentication,
role authorization, signing, protected custody, or a browser service.

## Verification boundary

The synthetic regression modules check native receipt parity,
matched/protected scopes, incomplete reference and component
rosters, tampered independent pins, reference revisions, directory
limits, linked and nonregular inputs, exclusive publication,
detached export and independent replay.

The preceding branch's Python 3.11 run completed with 3,313 passed,
2 skipped and 148 passing subtests. Its Python 3.9 and 3.12 jobs were
cancelled after a concurrent nonoverlapping branch advance.
These results do not verify the new bundle or detached export tests.
New integration CI is necessary before considering release.


## Detached native association inspection

Transport inspection checks more than independent file hashes.
It reconciles the native links already present in the existing
receipts, without creating an alternate evidence graph:

| Association | Checked against |
| --- | --- |
| Frozen cohort and inventory pins | Input manifest, lock, original report and handoff |
| Evaluator and retained design pins | Input manifest, lock and original report |
| Handoff study and cohort design pins | Input manifest |
| Handoff specification | Frozen selected study specification |
| Reference attachment prepared pin | Independently retained detached index |
| Original report lock pin | Detached native lock |
| Handoff report and design pins | Detached native original report and handoff design |
| Selected component roster | Input manifest and handoff |
| Required component roster | Frozen handoff design |
| Supplemental component native pins | Handoff and original lock/report |
| Protected separation report pin | Reference attachment, original report and handoff |
| Excluded nonprotected roster | Protected lock, original report and handoff |

Each receipt must occupy the native schema appropriate to its role
and matched or protected scope. The manifest's exact role roster,
native envelope schema and native pin presence are also checked.
Array inputs cannot claim native envelope pins.

These checks detect inconsistencies even if an altered transport
package has been internally rehashed. They do not authenticate the
party who supplied the independently retained index. Nor do they
reconstruct underlying inputs from hashes. The prepared and result wrappers are deterministic projections of the
native receipts. Inspection now reconstructs these wrappers and checks
both commitments against the supplied index. This checks internal
consistency, not independent retention of an earlier original pin or
scientific replay of the underlying evidence. Full verify-export
remains necessary.

The detached receipt inspector is not a substitute for clinical
review, approved custody, genuine prospective registration or
authorized release. Its positive transport-integrity result means
only that the supplied native receipt files and their checked links
agree with the supplied independently retained index.


## Core metadata preflight

All offline bundle, investigation and lifecycle commands that consume
a pinned manifest now validate its exact declared native role roster,
schemas, native pins, canonical byte commitments, study selection and
research-only state before opening the original input directory.

A prepared stage must contain the correct native lock and handoff
design schemas. Their study and cohort commitments must agree with the
manifest. A selected reference-free lineage receipt must be present
and bind that same lock; an unselected lineage receipt is refused.
Preparing or freezing a reference attachment does not establish that
the lock was actually created before reference access.

The reference attachment header must contain the exact committed
reference input roster for its scope. The native separation report pin
in a protected attachment must agree with the corresponding entry.
Neither a matched nor a protected reference may claim to supersede
a previously retained reference.

When a pinned result is supplied for verification, export or a
downstream adapter, the original report must bind the prepared lock,
the native handoff must bind the report and prepared design, and the
selected supplements must bind the same original study. The component
roster and native supplement commitments must agree with the frozen
manifest and handoff. This is a header consistency check, not a
recalculation of scientific count fields.

For a protected historical comparison, the committed access inventory,
attestations, cutoff and separation report must be identical across
the two attachment headers before either raw reference directory is
opened. The physician evidence entry may differ. The native comparison
engine still verifies actual audit equality after loading the inputs.

A historical change receipt must bind the selected previous and
current results. Its original revision report must also bind both
native original report pins, the original lock, and the correct
matched or protected design and separation commitments. The wrapper
and original revision must not select one reference as truth or claim
clinical authority.

Verify-export derives the exact expected detached index from the
already pinned study result and prepared stage. The descriptor-bound
index callback refuses mismatched study associations or native role
commitments before opening the other export members. It then verifies
the supplied files and compares the complete projected native roster.
Standalone inspect-export still checks transport integrity only.

These checks reduce avoidable input access, especially for invalid
requests containing internally rehashed but inconsistent metadata.
Every scientific verification command still requires full original
replay, and metadata that is consistent but scientifically altered
must be refused during that replay. These checks do not prove
authorship, clinical safety, provider identity or authorization.


## Committed member validation and publication boundaries

The private directory reader accepts an application-defined read order
and an optional per-member validation callback. These are supplied by
the calling code, not derived as filenames from receipt contents.
The reader checks the complete fixed roster, regular-file properties
and aggregate raw-byte budget before decoding any member. A successful
callback never bypasses the final roster and file-identity checks.

When an original manifest is available, the offline CLI checks each
member against its exact role-bound canonical commitment immediately
after decoding. Native study designs and collection inventory are
checked before response plans and evaluator attempt sets. A changed
native artifact must not cause unrelated later input files to be
opened merely to discover an already-invalid study.

For a protected reference snapshot, the native separation receipt,
declared cutoff, access inventory and attestations are checked against
the frozen attachment commitments before physician reference evidence.
Matched snapshots contain only the evidence array. This ordering is
an input minimization measure, not a new scientific validation rule.
Full native study replay remains mandatory after successful loading.

The bundle, investigation and lifecycle CLIs check that their selected
output destination is absent and its existing parent is private before
performing the requested operation. This check is not a reservation.
Another process may create the destination afterward; final publication
therefore uses exclusive creation independently of the early check.

Single-file receipts now use the same private directory implementation
as the existing indexed export. On supported POSIX platforms, the
writer holds a descriptor for the original parent, creates the file
exclusively relative to that descriptor, checks the created descriptor
and final visible name, synchronizes the file and parent directory,
and checks the original directory identity again. Partial writes are
completed in a bounded loop. A write or synchronization failure does
not produce a successful CLI receipt pin.

Cleanup is best effort and targets only the file identity created by
the writer. The code must not delete an intervening replacement.
Another process with equivalent filesystem privileges may move a
file, add a link or change a directory; these checks do not imply
a secure vault, transaction, secure deletion, or complete protection
against a malicious local administrator. The portable fallback uses
exclusive creation and private path checks, without claiming
descriptor-relative race protection or directory synchronization.

When verifying a detached export against a selected pinned result,
the original native projection is compared one role at a time.
The total export budget can exceed the limit of one canonical JSON
artifact, so serialization of the entire roster as an artificial
single value would incorrectly refuse some bounded exports.
The exact role roster and every individual receipt still have to match.

The regression suite covers deterministic file substitution, parent
replacement, short and failed writes, synchronization failures,
occupied destinations, canonical size boundaries, ordered reads,
changed native pins and protected audit commitments. CLI boundary
tests use synthetic execution results to isolate publication behavior
from clinical evaluation. They do not establish clinical validity or
replace end-to-end integration testing.


## Detached evaluator, policy and supplement arithmetic

Inspection reconciles every disclosed native evaluator prediction and
policy route contingency table with the native metric functions.
Reference margins must agree across the evaluators and policies on
the same task roster. Per-arm tables, artifact inventory counts and
task denominators must add to the original overall report. Matched
locks also expose per-cell evaluator attempt metadata, permitting
the pooled artifact counts to be checked against the lock. Protected
locks omit that detail; no equivalent lock check is claimed for them.
Qualification and external partitions remain separate.

Where the group-integrity supplement was selected, its disclosed cell
counts must reconcile with the original lock, reference roster and
native binary reference count tables. The existing group-integrity
projection reconstructs event bounds, arm summaries and matched-group
comparisons from those metadata cells. This does not establish that
their original source classifications or reviewer labels are correct.

Where source lineage was selected, disclosed per-cell source and
citation counts must reconcile with catalog, version, currency and
missing-identity summaries. Distinct text counts are checked against
logical bounds from the disclosed version summaries, not reconstructed
from unavailable source text. When both lineage and integrity are
selected, each cell's source and citation currency counts must agree.
An omitted supplement does not generate an empty favorable result.

For group routing, declared group denominators are derived from the
original retained response roster. The disclosed route and event
counts must agree with the native task tables. Paired policy and
matched-arm contrast ranges are recomputed from their disclosed
attainable event state distributions. The within-response outer
distribution must be consistent with some allocation of the declared
missing groups under the native outer-closure operation. Cross-arm
comparisons retain separate reference labels and require Cartesian
state sets, rather than assuming shared unknown labels.

These checks do not reconstruct underlying task identities, actual
group state assignments, source text, evaluator outputs or scientific
truth. Consistent arithmetic is not proof of clinical safety or
provider execution. Full original study replay remains necessary.

## Comparing historical detached transports

Use the original bundle CLI with:

    inspect-export-pair --previous-export-dir PREVIOUS       --previous-index-pin PREVIOUS_PIN --current-export-dir CURRENT       --current-index-pin CURRENT_PIN --out comparison.json

The two indexes are independently pinned. Both transports undergo
original detached inspection. The second index must bind the same
frozen study before its remaining members are opened. Exact manifest,
pre-reference lock and handoff design receipts must match, and any
selected reference-free source lineage must remain identical.
Protected separation commitments must also match; only the physician
evidence commitment may change.

The historical inspection checks fixed evaluator-prediction margins,
policy-route margins, artifact inventory counts, response rosters and
known task denominators by arm and partition. Reference contingency
tables may change as physician evidence changes. Equality of margins
does not establish identical individual task predictions or routes.

Verify-export-pair takes the same arguments plus --receipt and
--receipt-pin and reconstructs the comparison. Neither command reads
the original raw study directories or reconstructs individual
reference transitions. The previous/current labels are a declared
comparison order, not verified chronology. Neither reference is
superseded or selected as truth.

The regression modules include native matched/protected fixtures,
malformed count tables, rehashed association conflicts, inconsistent
aggregate projections and native mask distributions. An isolated
exhaustive check of the outer-closure allocation rule against explicit
enumeration covered 1,893,251 cases with up to three groups; this is
not a completed integration test of the branch.


## Detached source-lineage and combined routing consistency

Detached inspection now dispatches every supplied group-routing supplement
to the existing arithmetic verifier. An omitted supplement remains omitted;
it is not treated as an empty favorable diagnostic.

Source-lineage diagnostics disclose version-level occurrence summaries,
conflict rows and overlap cardinalities, not the original occurrence
inventory. The verifier checks the exact declared issue taxonomy and
reconciles version text, provenance, validity and currency conflict counts
against the native version summaries. It checks declared identity-to-version
membership and the consistency of disclosed multi-identity and multi-version
text conflict groups. Distinct response or group counts are set-union
counts, not additive occurrence counts.

For each declared target-arm pair, the catalog and cited-catalog overlap
rows must conserve their cardinalities, respect scope capacities and agree
with the same scope's margins in other pair comparisons. The full catalog
union is checked against necessary set-cardinality bounds; for two arms
the union size is exact. A shared identity need not indicate a shared
version, and a shared text digest need not establish either.

Shared-version difference rows must bind a disclosed version, have the
correct value-set relation, and retain consistent per-scope occurrence
and citation counts across fields. Exact full conflict value sets, when
disclosed, constrain the comparison. Omitted occurrence membership cannot
be reconstructed from these checks.

Protected reports keep qualification and external views separate.
Their disclosed version and identity sets permit exact cross-partition
catalog and cited-catalog overlap counts for those two key types.
Disclosed per-version currency sets permit exact checking of the
cross-partition currency-difference roster. Equal distinct-value
cardinalities alone do not prove equal text, provenance or validity sets.

Combined-domain routing uses the original native OR operation. Group
route counts and event bounds must respect unions of coverage and source
group subsets. All groups with missing response task rosters are included
in both outer upper event sets. For paired-policy and matched-arm mask
distributions, combined counts must respect the necessary mask capacity
bounds and three compatible bipartite marginal allocations. Those
pairwise flow tests do not solve the hidden three-way coupling and
do not establish the actual group assignments.

This work is transport consistency checking only. It does not establish
retrieval provenance, contamination, causal attribution, physician
reference correctness, actual provider execution, clinical qualification
or deployment authorization. Full native replay from approved original
inputs remains necessary for scientific verification. Synthetic native
projections and isolated arithmetic oracles exercise the new checks;
completed repository integration CI is required before promotion.


## Canonical wrapper commitments and index preflight

The prepared and final result envelope assembly is shared with the
original bundle workflow. Detached inspection reconstructs the exact
prepared wrapper from the manifest, pre-reference lock, handoff design
and selected reference-free lineage. It reconstructs the final result
wrapper from the same prepared commitment, reference attachment,
original report, selected native supplements and handoff. Both pins
must agree with the supplied index. Missing lineage is represented as
the original explicit null, not an invented empty receipt.

This is possible without accessing raw inputs because these particular
wrappers contain the exported native envelopes and fixed research-only
fields. A completely fabricated but internally consistent package is
not thereby authenticated. External retention of trustworthy pins,
approved evidence custody and full original scientific replay remain
necessary.

The metadata-only index parser is shared by the standalone inspector
and descriptor-bound CLI reader. Before accessing other files it
checks the fixed role roster and canonical order, scope-appropriate
native schemas, digest syntax, native header links, per-artifact and
aggregate canonical byte commitments, research classification and
authority flags, and missing-component status. Declared sizes do not
substitute for actual file-size and canonical-content checks. An
export's claim of prior replay is not a new independent replay.

Historical comparison additionally checks that identical reference
attachment pins cannot correspond to different native receipts.
When a cell's retained reference status and report commitment do not
change, its comparison, paired and policy child report pins must
remain identical. Selected group-integrity receipts must retain the
same pre-reference plan pins and count metadata. Selected group-routing
receipts must retain their reference-free group denominators and route
count margins by arm, partition, domain and policy.

Adverse-reference event ranges and other reference-dependent
projections may legitimately change. Fixed group route counts do not
reconstruct individual group assignments or task decisions. No claim
of clinical qualification, prospective chronology or causal attribution
is added.

The new regressions exercise canonical wrapper equality for partial
component selections, mismatched wrapper commitments, malformed
index metadata before file access, and native matched and protected
historical comparisons. Existing full integration tests remain the
promotion gate.


## Ordered detached inspection and native lock roster checks

The indexed directory reader supports an application-defined exact member
order and a per-member validator. The independently pinned index is
decoded once, and the complete fixed file roster and aggregate raw-byte
budget are checked before opening any other member. The original index
and directory identities are checked throughout the read and again at
completion. The portable fallback retains path-based checks; it does not
claim descriptor-relative race protection.

The bundle CLI checks the manifest, pre-reference lock, handoff design
and selected source lineage before the reference attachment and
reference-dependent reports. Each member's exact canonical commitment,
native schema and already available dependencies are checked immediately.
If one member is invalid, later member contents are not read. Successful
early checks are not a trusted cache or a substitute for the complete
detached inspector, which still checks every native projection.

The native detached lock verifier checks the disclosed unit-by-arm
grid, unique plan commitments, group identity consistency in matched
locks, and protected partition identity consistency. An unavailable
response has no plan commitment; an available response with a missing
plan still retains its original inventory plan pin. An unknown task
roster cannot contain fabricated presentation or evaluator metadata.

For matched locks, the disclosed full/batched presentation modes,
packet and manifest commitments, batch counts and missing indexes must
agree with the original task denominator. Empty-task presentations
retain the native empty batch rather than inventing a missing task.
Evaluator inventory and parse counts remain subject to the existing
detached aggregate checks. Protected locks deliberately omit these
per-evaluator details; the verifier does not reconstruct them.

The report must retain the disclosed target-arm roster, including
empty protected views, and preserve a consistent group identity for
each unit across arms. Excluded protected-study cell counts must
represent complete arm rosters. These checks do not recover omitted
cohort-design, split or original inventory rows.

The indexed descriptor writer now rechecks the completed directory and
all member identities after synchronization. If an intervening change is
detected, it refuses completion and attempts to remove only its own
completion marker. It does not delete a substituted marker or claim
atomic multi-file transactions, secure deletion, or protection against
a privileged local process.

Native envelopes cannot assert unestablished provider execution,
chronology, reviewer blinding, source authenticity, independence,
population inference, clinical outcomes or authorization. Manifest and
attachment role order and canonical-byte commitments are checked as
part of metadata preflight. These are consistency and custody checks
only; approved original input access and full scientific replay are
required for independent study verification.

Regression coverage includes real filesystem mutations, bad member
commitments and rehashed associations, missing batch indexes, malformed
native lock rosters and post-sync file substitution. Full integration
CI remains necessary before release.


## Detached reference capacity and native structural profiles

The detached transport verifier now reconciles the known reference
margins with the native child roster. A known task in a cell with no
supplied physician reference must have an unknown reference label.
The total of known adverse and nonadverse labels cannot exceed the
number of tasks in cells with supplied reference reports. This rule
does not impose a minimum number of known labels on reviewed cells:
a complete review roster may still contain disagreement, insufficient
information, or indeterminate labels.

In matched studies the original lock also discloses each evaluator's
decoded attempt count per cell. For each of the coverage and source
domains, a cell with N tasks and D decoded attempts has an available
prediction count between max(0, D minus the number of tasks in the
other domain) and min(N, D). The two domain counts must sum to D.
These intervals add across cells. An absent-reference cell may place
decoded predictions only in the unknown-reference available margin;
its unavailable tasks must fit the unknown-reference unavailable
margin. The supplied-reference cells retain their own decoded-capacity
constraints. The resulting two-domain interval system checks whether
the disclosed count margins are jointly feasible.

This calculation treats decoded abstentions as available outputs, and
missing or malformed attempts as unavailable outputs. It does not
reconstruct which tasks received flag, clear or abstain predictions.
Protected locks omit the detailed per-cell evaluator attempt inventory.
The protected verifier therefore checks the reference-label capacity
only and never invents matched-study decoded-attempt metadata. Both
qualification and external partitions, and each target arm within them,
are checked separately.

The group-integrity supplement additionally checks the canonical
reviewer capacity. Two coverage-role reviewers are required for an
assessed coverage status, including contested or indeterminate
agreement; two source-role reviewers are required for a resolved
current-source status. When both domains show such statuses, all four
reviewers must be present. Deterministic citation defects remain
visible even with no supplied reference and are not converted into
semantic adverse-reference labels.

The group-routing verifier now uses the known task capacities of each
declared group. Sorted prefix sums give the minimum number of groups
needed to contain a given count of tasks. The number of occupied groups
cannot exceed either the task count or the number of nonempty groups.
Every nonempty known group must contain at least one route category,
and the sum of occupied route/group categories cannot exceed the
number of available task/category slots. Established reference events
must fit groups with supplied-reference tasks; possible events must
fit all known tasks. Event groups cannot exceed the corresponding route
group count, and route groups outside a possible-event set need enough
opposite-label tasks to account for them.

These are necessary occupancy checks on the disclosed margins. They
are not a complete reconstruction of group assignments or a clinical
outcome or population-risk estimator. The earlier logical range and
paired-mask checks remain mandatory.

The original native /1 receipt formats are unchanged. Detached
inspection checks the fixed top-level field rosters, native partition
views, child response fields and summary identities. Child report
commitments must be unique across cells and roles. Native routing
policy and event rows retain their fixed field rosters. Scope-specific
research authority flags and fixed limitation metadata must match
the original producer definitions. These structural checks do not
authenticate user-provided identifiers or guarantee anonymization.

The complete supplement design links are checked against the manifest
and pre-reference lock, including the protected split and excluded-cell
counts. Reference-dependent supplements must match the original
protected separation report and its declared diagnostic status.
Reference-free lineage does not require the later reference report.

After the native prepared and result wrappers have been reconstructed,
the inspector reconstructs the exact index using the already verified
role-bound entry commitments. This prevents a different rehashed
index limitation statement from being treated as an original native
projection. The original exporter and detached verifier share one
canonical index assembly function. This does not independently
authenticate the retained index pin or establish original replay.

The regression suite exercises small exhaustive allocation oracles,
multi-cell capacity, reviewer subsets, malformed native fields,
rehashed supplement links, and canonical index reconstruction.
Isolated arithmetic enumeration is not full integration testing.
Original approved data access, independent retained commitments,
governance and completed repository CI remain necessary before
promoting this work.


## Shared native metadata preflight for original-input workflows

The bundle, investigation and lifecycle commands now share the detached
native consistency verifier as an early refusal gate. Independently
pinned manifest, prepared, attachment and result wrappers are checked
against their actual native projections. No synthetic export index
claiming prior replay is created. Exact wrapper reconstruction checks
fixed associations and flags; the existing detached arithmetic checks
reconcile the original native counts and selected supplements.

A successful preflight is not a trusted replay cache. The existing
original-input replay follows, with the original approval, input
custody and reference requirements intact. The verifier does not
establish the authenticity of clinical labels, provider execution,
chronology or clinical qualification.

Reference-free source lineage may be inspected against the pre-reference
lock before reference files are opened. Exact cell identities, retained
plan pins, response status and current-source task counts must agree.
The matched lock discloses group identity; the protected lock does
not. For protected lineage, group IDs can be checked for internal
consistency but must still be replayed against the original cohort.
Disclosed occurrence, currency, version, conflict and overlap summaries
are reconciled using the same existing lineage checks.

Investigation preflight preserves the native finding identity and
fingerprint calculation, and restricts subjects and details to the
original metadata vocabulary. It rejects malformed response rosters,
contradictory findings for the same native task, impossible reviewer
counts and extra text-bearing detail fields. Matched evaluator findings
are reconstructed from the disclosed lock. Protected evaluator findings
are checked against the disclosed arm and overall inventory and parse
counts, without inventing per-cell artifact evidence.

When group integrity is selected, disclosed investigation counts are
reconciled with its coverage, semantic source, deterministic currency,
missing reviewer and uncited claim counts. When source lineage is
selected, missing and noncurrent source findings also reconcile with
its deterministic counts. An omitted supplement remains omitted;
it does not imply zero defects or establish favorable labels.

Worklists, pages, inspection designs, packets and records use the
original native selection and assignment calculations against the
already supplied inventory. Invalid selections, packet commitments
and rehashed wrapper counts can therefore be refused before raw
study input access. Full replay is required to establish that the
inventory itself correctly reflects the original study. A declared
inspection does not close a finding or establish remediation.

The lifecycle preflight derives a disclosed monitoring context from
the pinned handoff, report and monitor design. It checks the arm and
evaluator roster, disclosed identities, dependency membership and
baseline assembly. Omitted original design metadata and the original
study cutoff are not authenticated by this context. Native monitoring
and history calculations then validate the declared observations,
checkpoint receipts, append-only extension and independently retained
prior checkpoint anchor. Valid declared history is not proof of actual
provider behavior, observation completeness or chronological order.

Regression modules exercise native fixture parity, rehashed wrappers,
invalid subject and detail metadata, omitted diagnostic categories,
inspection packet mismatch, historical observation substitution and
retroactive insertion, incorrect history anchors and refusal before
original-input access. These tests are software checks, not clinical
validation, and the original full integration gate remains required.


## Historical reference revision preflight

The historical comparison CLI now checks the same immutable native
receipt and aggregate outcome invariants as the detached pair inspector,
without creating a detached transport or claiming a new export replay.
Both snapshots must retain the exact prepared study and source lineage;
selected integrity and routing supplements must preserve their
reference-independent count projections.

When verifying an existing revision receipt, the preflight checks
every disclosed response cell against the two pinned original reports.
It parses each exact nine-cell reference transition matrix, recomputes
the native transition summary, and checks reference-report presence,
retained child commitments and disclosed reviewer submission counts.
Missing response plans remain unknown task rosters. An absent reference
cannot contribute determinate labels, and an unchanged reference report
cannot contribute off-diagonal label transitions.

The revision's arm-level evaluator-prediction and policy-route
conditioned tables must each reproduce the disclosed cell transition
margins. Both ends are reconciled to the original native metric tables
using the existing revision implementation. Arm tables must add exactly
to the overall view; native group event counts and conservative outer
ranges are reconstructed from the disclosed cell tables. Protected
qualification and external partitions remain separate, including empty
views. Fixed policy and prediction margins do not identify individual
assignments or prove that the declared revision actually occurred.

Submission counts and whether an opaque submission roster changed can
be checked only to the extent disclosed. When exact reference report
commitments differ, equal submission counts do not prove equal
submissions. No reference is selected as truth, no chronology is
authenticated, and no deployment authority is established. Full
original-input replay follows all successful preflight checks.

Regression tests exercise every transition class, malformed count
tables, conditioned outcome conservation, absent and withdrawn
references, partial reviewer rosters, unchanged references, protected
partitions and refusal before original input access. These tests are
software verification, not physician validation.
