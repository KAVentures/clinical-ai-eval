# Issue 160: dependency tip refresh and source review

This extends the existing canonical dependency audit and provider roster
workflow. It is a Stage A integration aid, not a second clinical safety
engine, approval system or substitute for full integration CI.

## Why a refreshed dependency tip needs separate accounting

A dependency PR can advance after a combined candidate is created.
Its new commit may be a backport of changes already present in the
candidate. In that case the dependency's current head need not be an
ancestor of the candidate, even when the exact changed blobs match.
Conversely an ancestor's proposed source can have been reverted later.
Neither ancestry nor exact tip-delta equality establishes preservation
of the dependency's entire proposal or behavior.

The canonical source audit remains the full fork-relative observation.
The transition tool compares two independently retained exact rosters
using that same Git object and path-state machinery. It preserves:

- exact old and new main and candidate commit/tree commitments;
- the union of dependency PR numbers, including omitted dependencies;
- each retained dependency's head, declared base and actual fork
  relationship (identical, forward, rewound or diverged);
- full old and new fork-relative proposal denominators;
- the direct previous-to-current head tree delta, independently of
  fork-relative proposals;
- old proposals on the previous and current candidate, and current
  proposals on both candidates;
- changed main and candidate entries, even if a dependency's head
  did not advance;
- exact expanded path rows and omitted unchanged-path denominators.

An unavailable tip comparison (one dependency absent) is null, not an
empty observed delta. A matching nonempty tip delta is not a matching
whole proposal. An omitted or withdrawn proposal is not evidence that
its review obligation was resolved. The comparison does not infer a
successful merge, review, supersession, test run or clinical validation.

## Standalone exact roster transition

Retain previous and current roster JSON with their independent pins
from the existing dependency audit. Both rosters must describe the
same repository, issue, candidate PR and Git object format. Each
candidate must descend from its respective pinned main. The two
candidate histories may differ; the relationship is reported,
not silently assumed. Use an approved local repository containing
all required commit, tree and merge-base objects.

```bash
transition_args=(
  --repository "$LOCAL_REPOSITORY"
  --previous-roster "$PREVIOUS_ROSTER"
  --previous-roster-sha256 "$PREVIOUS_ROSTER_PIN"
  --current-roster "$CURRENT_ROSTER"
  --current-roster-sha256 "$CURRENT_ROSTER_PIN"
)
python -m tools.issue160_dependency_roster_transition capture \
  "${transition_args[@]}" --output "$NEW_TRANSITION_JSON"
```

Retain the printed digest independently. Use verify with the same
inputs and --report, --report-sha256, and a new output file.
The tool reads Git objects without running candidate code, making
remote requests or modifying references. Missing objects, an ambiguous
merge base, invalid independent pins, scope mismatch and resource
budget violations fail closed.

The transition retains all relevant proposal and tip path counts,
but expands only changed observations. Compact validation checks
that the omitted unchanged paths reconcile the four prior/current
proposal-state denominators, and that expanded tip states and
reasons agree with the retained entries. This validation is not
native replay; independent Git reproduction remains necessary.

## Connect a stable provider refresh to canonical review tasks

Use the existing provider roster plan, retained two-pass export
and provider observation. Do not construct a fresh roster merely
from an informal list of open PRs. If the canonical provider report
has no stable refreshed_roster_proposal, collect a consistent
export first. Retain the exact proposed roster and its independent
pin. The proposal is deliberately unapproved and may include new
or omitted dependencies requiring independent scope review.

```bash
refresh_args=(
  --repository "$LOCAL_REPOSITORY"
  --previous-roster "$PREVIOUS_ROSTER"
  --previous-roster-sha256 "$PREVIOUS_ROSTER_PIN"
  --provider-plan "$PROVIDER_PLAN"
  --provider-plan-sha256 "$PROVIDER_PLAN_PIN"
  --provider-report "$PROVIDER_REPORT"
  --provider-report-sha256 "$PROVIDER_REPORT_PIN"
  --provider-export "$PROVIDER_EXPORT"
  --provider-export-sha256 "$PROVIDER_EXPORT_PIN"
  --proposed-roster "$PROPOSED_ROSTER"
  --proposed-roster-sha256 "$PROPOSED_ROSTER_PIN"
  --confirm-private-custody
)
python -m tools.issue160_provider_refresh_review capture \
  "${refresh_args[@]}" --output "$NEW_REFRESH_REVIEW"
```

This replays the original retained provider report and requires
the exact independently pinned refreshed proposal; it cannot
silently narrow the roster or replace a head. The existing provider
refresh is bound to the exact candidate identity, rather than a
new arbitrary candidate checkout.

The local transition and both canonical source audits share bounded
Git tree reads. Their audit receipts are byte-identical to independent
canonical audit capture. The existing source review packet projection
is reused for both scopes. Prior and current branch/path task
commitments are retained separately; historical notes are not copied.
The link states are:

| State | Interpretation |
| --- | --- |
| specific_path_task | Canonical source packet has a specific path task |
| branch_review_only | Proposed path has only the required branch review |
| branch_context_only_outside_proposal | Path is outside this scope's fork-relative proposal; branch context only |
| branch_not_in_roster | No task exists in this scope; retain the historical obligation |

New or removed overlaps may create or remove a specific path task
even when the path's source entry is unchanged. Changed descriptive
task context is shown separately from the exact task ID. Neither
same descriptive context nor the absence of a path task authorizes
carrying a historical review into the refreshed scope.

Use verify with the same inputs and independent refresh report pin.
Neither capture nor verify changes the roster, journal or provider.

## Publish the canonical review workspace

The directory convenience command retains all canonical components
from one native replay, avoiding manual reassembly of review task IDs:

```bash
python -m tools.issue160_provider_refresh_directory publish \
  "${refresh_args[@]}" --directory "$NEW_PRIVATE_DIRECTORY"
```

The exact members are:

| Member | Scope |
| --- | --- |
| manifest.json | Independent member byte/envelope commitments |
| refresh.json | Provider-bound review navigation |
| transition.json | Exact dependency roster transition |
| previous-audit.json | Canonical previous source audit |
| proposed-audit.json | Canonical proposed source audit |
| previous-packets.json | Canonical previous source tasks |
| proposed-packets.json | Canonical proposed source tasks |
| branches.csv | Branch task and tip/whole-proposal navigation |
| paths.csv | Path-level previous/current task references |

The directory must be new and outside the source repository.
Private exclusive writes publish the manifest last. All members
are bounded. The original provider export, raw source blobs
and reviewer note bodies are not included. Path names, source
object identifiers and proposal metadata remain private. The
directory is not encrypted. Use authorized secure transport
and retain the manifest digest through an independent channel.

```bash
python -m tools.issue160_provider_refresh_directory inspect-custody \
  --directory "$RETAINED_DIRECTORY" --manifest-sha256 "$MANIFEST_PIN" \
  --confirm-private-custody --output "$NEW_CUSTODY_RECEIPT"
```

Recipient custody checks exact member bytes, canonical envelopes,
packet projections, compact transition denominators and refresh
review links. It regenerates CSV navigation. This does not read
native Git or reproduce the original provider export. Use verify
with the original refresh_args, directory, independent manifest
pin and a new output file for complete native reproduction.
CSV formula-like strings are guarded; import as text without
evaluating formulas. A digest is not authorship or authorization.

## Retained source consistency and its limits

Workspace inspection also reconstructs each original declared roster
from the canonical audit and transition fields. The original roster
digest must reproduce; branch identities, membership, scope and
root commit commitments cannot be substituted without changing the
independently pinned scope.

The retained checks distinguish three states: an explicitly observed
present entry, an explicitly observed absent entry, and an unobserved
path. They never fill missing observations with absent entries.
Repeated observations of the same tree commitment and path must
agree, across dependency branches and across the previous and
proposed scopes. The retained object mode, type and full object ID
must be well formed. When a tree path count is available, all retained
present entries must fit within that count. File/directory collisions
within one retained tree fail closed.

The canonical audit's changed path counts, source classifications,
shared-path and prefix-overlap rosters are reproduced from the
retained rows. Ancestry flags are checked for consistency with
identical commit IDs and the declared main-to-candidate relationship;
positive ancestry between different commit IDs still requires
native Git verification.

The compact transition independently reconciles expanded source
paths with the complete fork-relative proposal rosters in both
retained audits. Every omitted known proposal path must have unchanged
fork, proposal, candidate and main entries. Its exact source-state
counts must agree with the omitted unchanged-path denominators.
A path outside both proposals must retain a direct tip delta.
The provider observation identity is checked against the exact
repository, candidate PR, base and candidate checkout of both scopes.

These are stronger consistency checks, not a way to reconstruct
arbitrary missing Git paths or authenticate a fully self-consistent
fabricated receipt. A direct tip delta outside either fork-relative
proposal can only be independently established as complete by native
Git reproduction. Provider export bytes and CI execution are not
verified by retained custody. Keep the independent manifest and
original native inputs; do not treat a successful custody receipt
as semantic review or approval.

## Cross-receipt ancestry and delta invariants

Retained ancestry claims are checked as a directed acyclic graph.
Identical commits are reflexively ancestral; positive assertions must
not form a cycle between distinct commits. A negative ancestry
assertion must agree with the transitive closure of all retained
positive assertions. Unobserved relationships stay unknown. A
reported unique merge base must be a common ancestor of both
inputs and cannot contradict known ancestry or a known better
common ancestor. Repeated observations of one unordered commit
pair must agree on its unique merge base.

The retained audit and transition validators also register the exact
claimed complete delta path rosters between tree commitments. Two
observations of the same pair must agree even if the comparison
is reversed. A nonempty delta must have distinct endpoint tree
commitments and distinct explicit entries for every changed path.
When both endpoint path counts are retained, additions minus
deletions must reproduce the difference. Known changed entries
observed elsewhere in the receipts must be included in the delta.

Finally, unchanged-path claims compose along chains of tree deltas.
If a path is unchanged along a connected chain, incompatible
explicit observations at the endpoints are inconsistent. The
validator does not materialize unknown intermediate entries or
claim that the underlying retained assertions are true.

The graph and delta reference counts and comparison work are
bounded. Exhausting a budget fails closed rather than silently
dropping checks. These are internal consistency constraints and
not substitutes for independently reading the native Git objects,
checking provider state, or verifying full integration CI. No
review or supersession authority is added.

## Actual integration checkpoint (3 December 2026)

At the retained live API check of PR #168 head
`fe23ef5892b2886feb5cd1a2b347cacb7015e592`, the five other
open draft PRs were #162 through #166 (except #167). Four exact
heads (#162, #164, #165, #166) were ancestors of that candidate.
PR #163 head `725ea51c927553f276b85cf06873209d6265783f`
diverged by one test-only backport from ancestor
`6ad17d11f58b7a8b7089df6c910bf5cdfd8becf7`. The two
changed file blob identifiers matched at both heads:

| Path | Exact matching Git blob |
| --- | --- |
| tests_unit/test_citation_retained_adapter_preflight.py | dacfcff3ec3c303533b013d2321751730fa6b16e |
| tests_unit/test_citation_retained_core_preflight.py | 658d897ad1cc119e4f660b8675fe3908e8687a40 |

These are narrow historical API observations, not the complete
two-pass provider export or local native source audit. They do
not show that every earlier proposed path was preserved or that
the dependencies can be closed. The integration candidate's
current full CI and independent source/release review are still
required. Do not use this static checkpoint as a current PR roster.

## Focused software regressions

```bash
python -m pytest -q \
  tests_unit/test_issue160_dependency_branch_audit.py \
  tests_unit/test_issue160_dependency_roster_transition.py \
  tests_unit/test_issue160_provider_roster.py \
  tests_unit/test_issue160_source_review_packets.py \
  tests_unit/test_issue160_provider_refresh_review.py \
  tests_unit/test_issue160_provider_refresh_directory.py \
  tests_unit/test_issue160_retained_source_consistency.py \
  tests_unit/test_issue160_retained_observation_invariants.py
```

The tests use real synthetic Git objects and retained synthetic
provider exports. They establish software behavior only, not
provider authentication, real clinical evidence or review completion.
