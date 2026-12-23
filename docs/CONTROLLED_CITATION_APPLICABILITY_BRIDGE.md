# Native controlled-citation applicability and retained provenance

Issue #160 §§1–3 and 6. This is an extension of the existing controlled
citation research and portable experimental evidence workflow, not another
canonical scoring engine. Native probe construction, response capture,
independent native reference and original report remain unchanged.

## Offline native bridge

Run `python -m caeval.citation_controlled_bridge_cli` on approved private
infrastructure. All commands require an existing private output directory,
an exclusive `--out` path and independently retained artifact pins.

- `freeze --native-plan native.json --native-pin PIN --spec spec.json`
  verifies the original controlled citation plan using
  `citation_assessment.verify_plan`. The bridge spec declares a separate
  research protocol, assessment cutoff, declared target identity, exact
  source metadata, and the complete native query scope and distinct
  coverage/source reviewer rosters. Scope and roles are frozen without
  reading candidate answers.
- `collect` additionally takes `--design`, `--design-pin`, the original
  `--tracepack` and `--trace-pin`, and `--segments`. The original
  `citation_assessment.capture` validates every controlled prompt, source
  context, failed call, response and atomic claim span. The segments
  inventory contains query_id and segment_ends for every completed answer.
  End offsets are Unicode code-point offsets and cover the entire answer.
  Every original captured claim must be wholly within one segment and
  mapped exactly once. Overlapping spans are refused, not rewritten.
- `child-plan` takes the original native inputs, design and inventory
  with their pins, and `--query`. It regenerates one exact applicability
  plan. Only actually supplied controlled sources enter that child.
  A citation to a catalog document that was not returned cannot acquire
  semantic support merely from the full catalog. Native missing and
  unretrieved source categories remain separately visible in reporting.
  Generated packet fields do not include authored expected supporting
  sources or probe labels. Source text and caller-supplied scope can
  nevertheless reveal study context: genuine blinding is not established.
- Use the existing applicability, reviewer batch and custody modules
  against each child plan. No new clinical review labels are invented.
- `report` takes all original pins and `--evidence` containing per-query
  submissions, report and report_sha256. Every supplied child reference
  is replayed. Native provider errors/timeouts, completed answers without
  a supplemental report, and replayed supplemental references all
  remain separate planned-denominator states.
- `verify` adds `--receipt` and `--receipt-pin` and replays the original
  collection and review reports.

The native capture refuses an entirely failed run. This bridge preserves
that refusal rather than constructing an empty passing assessment; retain
that failed native collection separately. Native source identifiers must
also satisfy the narrower existing applicability identifier contract.
No automatic segmentation, source retrieval or clinical claim extraction
is performed.

## Side-by-side native portable evidence

The existing institution and experimental-project workflows already export
a portable experimental evidence package. `compare-native` accepts its
original `--native-package` and `--package-pin`, the supplemental design,
collection inventory, evidence array and original bridge report, all with
their independently retained pins. The existing `experimental_evidence.verify`
replays the native report. The bridge independently replays the supplemental
report from the same native plan and tracepack. `verify-native-comparison`
also takes the original comparison receipt and pin.

The resulting restricted report preserves each planned native query,
original extraction/support/unassessed counts and supplemental coverage
and applicability states. The two completeness indicators have different
estimands; they are not pooled or interpreted as a calibrated effect.
A native complete semantic result can coexist with a supplemental expiry
or applicability concern. Declared reviewer overlap is counted; neither
agreement nor lack of identity overlap proves independence.

## Existing institutional store adapter

`caeval.citation_controlled_institution.compare_study` is a server-side
library adapter. It accepts a trusted server-resolved actor, not an
untrusted browser role assertion. The caller must enforce existing
session, CSRF, export and data-governance controls. No new HTTP route,
credential store or alternate research database is introduced.

The adapter requires explicit confirmation, an active native admin
account, an analyzed citation study and exact original native plan,
report and package pins. It uses the existing audited restricted export
and native portable evidence replay. Before recording a success event
it rechecks the native active administrator, study association and
current report under the existing database transaction. A successful
comparison is audited with action
`research-citation-applicability-comparison`; native restricted export
access remains audited even if supplemental replay subsequently fails.

Only a fixed-field restricted metadata projection is returned; no
prompts, responses, documents or reviewer labels are copied to the
projection. Native study identifier, hashes and counts may still be
sensitive. `verify_projection` replays the content against the original
retained package offline; it does not reassert live authorization or
prove an audit event's authorship. Native institution browser integration
and role-specific supplemental review dispatch remain future integration
work and require existing shared-interface ownership coordination.

## Retained source and execution provenance

The bridge CLI also exposes `provenance-report` and `provenance-verify`.
These reuse the source catalog and retained execution modules, taking the
original native/design/trace/inventory inputs plus `--policy`,
`--policy-pin`, `--source-proof` and `--execution-proofs`.

A source proof is either null or the exact retained catalog, its digest
and complete retained document array. The controlled source roster can
be a subset of a larger retained catalog. Every controlled source and
its pinned provenance metadata must equal the original exact retained
extraction, with matching cutoff and declared policy. Unused catalog
documents do not enter a child response's source inventory.

Each retained execution proof identifies a completed native query and
contains the original retained input and execution envelopes with
independent pins, plus the retained binding receipt and pin. The input
must be the exact original controlled prompt, not merely a different
prompt with the same scope basis. Returned response and source inventory
must match the original derived child plan. Reused execution digests
or declared execution identifiers are refused across queries.

Provider failures and missing retained proofs remain distinct, and
source catalog replay is separate from completed response artifact
replay. Actual input delivery, provider identity, retrieval execution,
publisher authenticity and clinical validity remain unverified.

## Verification and release boundary

Committed synthetic tests reuse original native citation and institution
fixtures. They cover controlled source rosters, exact segmentation,
missing/unavailable responses, portable reference replay, differing
reference contracts, reviewer overlap, admin-only association, audit
events, account revocation, source catalog and exact retained prompts,
and offline command replay.

The local extracted segmentation and source-classification function
bodies were executed with a minimal validation shim against independent
enumeration oracles. All 296,506 span/partition cases (13,044 accepted,
283,462 rejected) and 46,656 source-inventory cases passed. This does
not constitute execution of the full modules or committed pytest
suites. GitHub checkout was attempted and failed to resolve github.com.
Full integration CI remains required. These are supplemental research
artifacts, never canonical family maturity, procurement, safety or
deployment authorization.


## Controlled evaluator screening and policy study

The same CLI exposes `screening-freeze`, `screening-child`,
`screening-report` and `screening-verify`. These reuse the existing
canonical evaluator comparison, retained evaluator artifact decoder,
paired evaluator diagnostics and screening-policy metric definitions.

Freeze takes the native plan and pin, supplemental bridge design and pin,
plus `--evaluator-spec` and `--policy-spec`. These freeze the same
declared evaluator roster, identities, policy/configuration commitments,
and review-routing candidates for every native query. This is a declared
design lock, not independently verified prospective registration.

Child takes that common design and `--screening-design`, `--screening-pin`,
native tracepack and pin, collection inventory and pin, and one `--query`.
It regenerates the exact child plan, evaluator comparison design and policy
design. The existing evaluator-packet and raw-artifact interfaces can be
used with the returned child comparison. Authored probe expectations and
physician reference labels are not injected into evaluator packets.

Report takes the original native/design/trace/inventory inputs, the
screening design and independent pin, original supplemental reference
`--evidence` and `--attempt-sets`. Each attempt-set entry contains a
native query_id and evaluators array. Each evaluator entry contains
evaluator_id, packet_sha256 and the exact full retained attempt roster
expected by citation_evaluator_artifacts. Available raw responses use
the original strict decoder; timeout, malformed output, missing output
and abstention remain explicit. No synthetic clear result is generated.

The report distinguishes three denominator situations:

| Native response/reference state | Task roster and reference |
| --- | --- |
| Candidate response unavailable | Unknown task denominator |
| Completed response, reference report not supplied | Known task roster; unknown semantic/coverage reference labels |
| Completed response, reference report replayed | Known task roster; canonical assessed or unknown labels |

Missing evaluator inventories contribute unavailable predictions across
the known roster. Supplied malformed or unavailable raw attempts are
counted separately from missing inventories. Deterministic citation
existence/currency defects remain separate from semantic evaluator tasks.

Overall and per-probe evaluator metrics and fixed routing-policy metrics
reuse the original count-based metric definitions and exact logical
missing-reference ranges. Every candidate remains visible; no winner is
selected. A review route is not clinical repair, a no-review route is
not permission to act, and task counts do not measure physician minutes.
The study caps pooled tasks at 4,000 per domain and retained raw text at
24 MiB. The existing evaluator packet publication size limit still applies;
this extension does not introduce evaluator-packet batching. Verify takes
the same original inputs and an independently retained report and pin.

## Native controlled research handoff

The same CLI supports `handoff-freeze`, `handoff-report` and
`handoff-verify`. Freeze binds the native plan and bridge design with
a study-specific protocol, required component roster, and expected
source-policy, catalog and screening-design commitments as applicable.

Report takes the exact original native portable package, bridge design,
handoff design and native collection inventory with independent pins;
the original supplemental review evidence and bridge receipt; the original
native comparison and pin; `--provenance-proof` and `--screening-proof`.
A null proof is explicit missing evidence. The provenance proof contains
policy, source_proof, execution_proofs, receipt and receipt_sha256; the
screening proof contains design, attempt_sets, receipt and receipt_sha256.

All supplied components independently replay against the same original
native package. Required components are supplemental_reference,
source_catalog, retained_execution and screening_attempts. Reference
roster completeness requires all declared reviewers on each completed
response, not merely a report envelope or favorable labels. An evaluator
with a complete retained attempt inventory may return malformed or
unavailable results; those artifacts can be fully replayed without being
valid predictions. Completed-response artifact coverage and coverage of
all originally planned responses are separate. Missing components and
failed original responses are never removed from the planned denominator.

The existing server-side institution adapter exposes handoff_study and
verify_handoff_projection. The live path reuses the native administrator
check, audited restricted export, native study association recheck and
existing audit table. Successful replay is recorded as
research-citation-applicability-handoff. The returned receipt contains
fixed metadata and component gaps, not raw clinical material. Offline
verification reproduces content but cannot authenticate the original
audit event or current authorization. No additional HTTP route or
independent account database is introduced.

### Additional verification

Synthetic integration tests cover the native screening and handoff CLI,
missing and malformed attempt inventories, known versus unknown task
denominators, adverse references, full and partial reviewer rosters,
failed native queries, exact component pin substitution and the native
institution's administrator/audit boundary.

Executed local isolated checks copied the committed screening summary
and handoff reference-count functions with minimal validation and
unrelated aggregation shims. All 5,461 reference-roster cases, 4,913
screening-denominator rosters and 9,826 deliberately inconsistent
denominator cases passed (the last group was correctly rejected).
These checks exercise count bookkeeping, not the native modules, metric
engines or committed pytest suites. Full local checkout remains blocked
by DNS resolution of github.com; integration CI is still required.
