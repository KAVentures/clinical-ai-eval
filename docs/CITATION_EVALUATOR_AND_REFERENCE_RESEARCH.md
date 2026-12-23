# Citation evaluator and independent reference research

Issue #160 §§2–6 and R2–R3. This extension is research-only. It reuses the
canonical citation applicability plan, clinical review report, source
catalog, custody dossier and matched response cohort. It does not claim
clinical validity, replace the protected probability audit, authenticate
clinicians or establish that a declared evaluator was actually executed.

## Frozen evaluator comparison

Use `python -m caeval.citation_reference_research_cli`. All commands require
`--out` into an existing private directory. Keep source material, raw model
responses and independent review submissions in approved offline custody.

1. `evaluator-design --plan plan.json --plan-pin PIN --spec spec.json`
   freezes one to eight distinct declared evaluator identities, provider
   families, policies, configuration commitments and exact original task
   roster. The roster includes all response coverage segments and all
   current declared cited source/claim pairs.
2. `evaluator-packet --plan plan.json --plan-pin PIN --design design.json
   --design-pin DESIGN_PIN --evaluator E` emits restricted original task
   material without clinician reference labels.
3. `evaluator-output` takes those same arguments plus `--packet-pin` and
   `--rows`: the exact full output roster, each row containing a task,
   flag/clear/abstain/unavailable disposition, output digest for available
   output or an explicit unavailable reason. This path validates declared
   output metadata, not raw execution.
4. Prefer `artifact-replay`, taking the packet arguments plus
   `--packet-pin` and `--attempts`. The latter is a complete task roster
   with attempt status, raw returned UTF-8 response (or null),
   unavailable reason and declared execution-basis digest. A returned
   response must be strict JSON containing exactly schema
   `citation-evaluator-response/1`, packet_sha256, task and prediction.
   Duplicate keys, nonfinite constants, wrong task, wrong packet, invalid
   schema and invalid dispositions do not yield successful predictions.
   The returned artifact digest and failure state remain in the replay
   receipt. An invalid transport encoding or oversized response must be
   recorded as a transport failure in the outer inventory.
5. `verify-artifacts` takes the same inputs plus `--output`,
   `--output-pin`, `--receipt` and `--receipt-pin`, and recomputes both
   original outputs from the retained artifacts.
6. `compare` takes plan/design paths and pins, `--outputs` (array of
   output and output_sha256 objects), `--submissions` (original primary
   reviewer submission array), `--reference` and `--reference-pin`.
   Every supplied output and the original clinical reference are replayed.
   Missing evaluators contribute unavailable predictions across their
   complete frozen task roster.
7. `paired` uses identical arguments and reports all pairwise matched
   differences and descriptive common-mode dispositions across declared
   provider families and the entire evaluator roster. Use
   `verify-comparison` or `verify-paired` with the original arguments plus
   `--receipt` and `--receipt-pin`.

### Estimands and missing labels

Coverage-task adverse reference means two primary reviewers agreed on
an omitted claim. Source-task adverse reference means the canonical
current-source review reported contradicted, inapplicable or unsupported.
Only canonical complete reviewed support is nonadverse for source tasks;
uncertainty or unresolved disagreement remains unknown. Deterministic
missing/expired/superseded source defects are separate counts, not
automated semantic-reference tasks.

Flag sensitivity divides flagged adverse tasks by all adverse tasks,
including abstained or unavailable predictions. Clear rate among all
nonadverse tasks is not binary specificity after dropping abstentions.
Flag precision and adverse fraction among clear predictions have fixed
disposition denominators. Reports show known-reference-only values and
exact rational logical bounds across every binary completion of unknown
reference labels. Undefined-denominator completions are explicit.

For a conditional ratio with known numerator n and denominator d, and
optional numerator/denominator members g plus optional denominator-only
members b, the nonempty-completion extrema are n/(d+b) and (n+g)/(d+g),
with explicit handling of empty-denominator boundaries. These are sharp
logical bounds under unconstrained binary completion, not confidence
intervals or prevalence estimates.

Matched second-minus-first event-count bounds retain exact cancellation
on tasks where both evaluators give the same disposition. Unknown labels
on differing dispositions may contribute either zero or the signed
difference. All-clear common-mode counts do not establish independent
errors, and flags are not assumed to be repaired by clinicians.

## Independent third-reader replication

The same CLI exposes `third-design`, `third-packet`, `third-submit`,
`third-report`, and `verify-third`.

The design freezes one additional coverage reader and one additional
source reader, distinct from all original declared roles. Third readers
receive the entire original eligible task roster; a selective disputed-only
queue would reveal the fact of prior disagreement. The issued packet has
no primary labels. Submit the full validated role-specific task roster
using the role, reviewer and packet pin. Report and verify use the original
primary reference and submissions, plus `--third-submissions` containing
submission and submission_sha256 objects.

Each dimension records the three original labels, missing primary or
third-reader labels, unanimity, primary agreement challenged by a third
reader, primary disagreement with third reader matching one, or three
distinct labels. No majority vote replaces the primary reference. The
existing two-reader agreement report is also accessible using
`agreement` and `verify-agreement`.

## Matched cohort evaluator comparison

Use `python -m caeval.citation_evaluator_cohort_cli`. The freeze command
takes the original cohort design and pin plus a common evaluator-spec
file. The child-design command takes that evaluator design and pin, the
original collection inventory and pin, a unit, arm and exact child plan.
It derives a deterministic per-response comparison design with the same
evaluator roster.

The report command takes both designs, inventory, their independent pins,
the original cohort evidence array and an outputs-by-cell array. Each
output entry has unit_id, arm_id, and outputs in the original comparison
format. A response with no replayable child plan has an unknown task
denominator; it is not assigned zero tasks. A replayable response with
no supplied output has a known task roster and unavailable predictions.

Counts aggregate descriptively per target arm and over replayable
responses only. Maximum pooled tasks are 4,000 per domain. Larger
research should use prospectively separated cohorts and an independently
specified analysis; these logical task-level intervals do not account
for unknown response rosters, independence, patient clustering or
population sampling. Verify replays the original cohort and all child
comparisons.

## Supplemental research handoff

Use `python -m caeval.citation_research_handoff_cli`.

- Freeze a handoff design with the exact original plan and pin and a spec
  containing required source-catalog, third-reader and evaluator-artifact
  components plus their prespecified source policy or design pins.
- Report takes the original custody-backed dossier, dossier pin, plan pin,
  historical reference pin, exact current custody head, handoff design and
  design pin, and a supplements file. Its fixed component inventory holds
  each replayable proof or null.
- Verify uses the same arguments and the independent report receipt pin.

The handoff replays the original reference, source catalog and retained
documents, third-reader receipts, all retained model outputs and their
comparison/pairwise reports, and the original two-reader agreement. A
missing required component or incomplete evaluator/third-reader roster
remains visible. Artifact replay completion is independent of adverse
findings: a malformed output may be completely replayed as unavailable.
Historical report integrity remains inspectable after invalidation;
the current reference pointer stays null. No clinical decision authority
is conferred. The handoff report itself is restricted aggregate metadata;
the source dossier and supplemental proof artifacts contain private text.

## Verification and limits

New synthetic tests cover frozen identity, missing-reference completions,
all third-reader presence patterns, exact output bytes and malformed
output rejection, matched cohort denominator gaps and CLI/dossier replay.

A local extracted-kernel check copied the rational bound and matched
difference function bodies into an independent Python script using a
minimal validation shim. It checked 5,824 conditional-range cases,
1,771 fixed-denominator cases, and 442,368 paired-difference cases
against explicit completions; all passed. This is not execution of the
full modules or their committed pytest tests. Full checkout was attempted
but failed to resolve github.com. Full CI, native institutional integration,
authenticated independent reviewers, real source/provider verification,
and independent clinical studies remain required.
