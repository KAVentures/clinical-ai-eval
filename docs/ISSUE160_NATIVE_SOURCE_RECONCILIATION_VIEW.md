# Native dependency reconciliation review

The issue #160 integration stage requires evidence that every relevant
dependency proposal is preserved or explicitly resolved before it is
superseded. Matching Git objects alone do not establish that a feature
works or that a branch can be closed.

The reconciliation view joins four existing canonical evidence sources:

1. Native combined and retained provider observations.
2. Exact dependency proposal audit, derived from immutable Git objects.
3. The extended master capability matrix and selected source artifacts.
4. The exact append-only manual review journal and its frozen plan.

It does not add a competing evaluator, claim engine, risk score, or
clinical decision workflow. It does not merge or close pull requests,
alter candidate source, assign reviewers, or establish semantic
equivalence.

## Prepare the existing evidence

Follow [ISSUE160_PRIVATE_NATIVE_REPLAY.md](ISSUE160_PRIVATE_NATIVE_REPLAY.md)
and [ISSUE160_PROVIDER_ROSTER_AND_SOURCE_REVIEW.md](ISSUE160_PROVIDER_ROSTER_AND_SOURCE_REVIEW.md).
The original combined replay package, retained provider plan,
observation and export must have independently retained digests.

Use [ISSUE160_PRIVATE_REVIEW_NOTES.md](ISSUE160_PRIVATE_REVIEW_NOTES.md)
to create a frozen review plan and retain an exact ordered note chain.
The journal may be empty: use an empty private event directory and
a JSON array containing no pins. An empty journal does not imply
a completed review. The view replays the native provider review and
journal, reproduces the capability matrix, and derives the dependency
audit from the original frozen roster. Cross-report identities and
denominators must agree.

Use the same trusted local Git repository and approved private
input paths throughout. The following shell array is an example of
the common argument set (Bash syntax). Replace the environment
variables with your actual independently retained paths and pins.

```bash
args=(
  --repository "$TRUSTED_REPO"
  --package "$PRIVATE_PACKAGE"
  --manifest-sha256 "$MANIFEST_PIN"
  --package-sha256 "$PACKAGE_PIN"
  --provider-plan "$PROVIDER_PLAN"
  --provider-plan-sha256 "$PROVIDER_PLAN_PIN"
  --provider-observation "$PROVIDER_OBSERVATION"
  --provider-observation-sha256 "$PROVIDER_OBSERVATION_PIN"
  --provider-export "$PROVIDER_EXPORT"
  --provider-export-sha256 "$PROVIDER_EXPORT_PIN"
  --review "$NATIVE_PROVIDER_REVIEW"
  --review-sha256 "$NATIVE_PROVIDER_REVIEW_PIN"
  --plan "$MANUAL_REVIEW_PLAN"
  --plan-sha256 "$MANUAL_REVIEW_PLAN_PIN"
  --events "$PRIVATE_EVENT_DIRECTORY"
  --event-pins "$INDEPENDENT_EVENT_PINS"
  --confirm-private-custody
)
```

Generate canonical JSON:

```bash
python -m tools.issue160_native_source_reconciliation_view capture \
  "${args[@]}" --output "$NEW_PRIVATE_JSON"
```

Generate a local browser view:

```bash
python -m tools.issue160_private_source_reconciliation_html capture \
  "${args[@]}" --output "$NEW_PRIVATE_HTML"
```

The HTML is self-contained, has no external assets, scripts or form
submissions, and uses escaped dynamic text. It can be opened locally
without running a server. It displays the complete changed-path
roster, including branch-only matching paths. Expand each proposal
and path to inspect the exact fork, proposed, reviewed-main and
candidate Git entries, selected capability links and review tasks.

All outputs contain internal project metadata. Use approved private
custody, not a public workspace or shared patient-data directory.
The tools do not encrypt the exports. The private journal events
are required to reproduce the view; their note text and self-declared
reviewer labels are deliberately excluded from the generated reports.

## Filter and inspect without losing the denominator

Use the following six CSV views to navigate the same native evidence:

| Table | Row unit |
| --- | --- |
| branches | One frozen dependency proposal |
| paths | One changed path reference per dependency proposal |
| tasks | One distinct frozen manual review task |
| components | One specific path task within its navigation component |
| requirement-links | One explicit dependency/path/master requirement link |
| unique-paths | One unique changed path across all proposals |

For example:

```bash
python -m tools.issue160_private_source_reconciliation_csv capture \
  "${args[@]}" --table paths --output "$NEW_PRIVATE_PATHS_CSV"
```

The tables are derived views, not inputs to a reviewer decision.
Import as UTF-8 text with automatic formula evaluation and type
conversion disabled. The existing CSV export guard quotes each cell
and prefixes potentially active text. This reduces accidental formula
evaluation but cannot guarantee every spreadsheet application's behavior.
Retain exact Git object IDs and digests as text. Use normalized table
keys or canonical JSON for joins rather than parsing semicolon-separated
navigation cells.

The path table includes both the branch journal task ID and the
specific path journal task ID, if present. A branch-only path has no
specific task; its specific task fields are Not observed. Do not copy
branch note counts onto every branch path or sum such repeated
references as independent reviews.

### Interpreting exact source observations

- **Matches proposal:** exact candidate Git entry matches the proposed
  entry, including an observed deletion if the proposal deletes a path.
  It does not prove functionality, test coverage or clinical adequacy.
- **Matches fork:** candidate entry matches the common ancestor rather
  than the proposed entry. The original proposal still needs review.
- **Different from both:** candidate entry differs from both exact
  entries. A manual review is required; the difference may be an
  adaptation, conflict resolution or omission.
- **Branch-only review:** no special path task was generated because
  the exact entry matches and no special overlap was observed.
  The branch review remains open.
- **Empty proposal:** a frozen branch has no changed paths relative
  to its fork. This still has a branch-level review task.

Multiple proposals can change the same file. The path table preserves
all such references separately, while the unique-path table groups
them for navigation. Prefix overlap (a proposed file and another
proposal's descendant path) is a source review observation, not an
established Git merge conflict. The HTML overlap view links to the
specific path review tasks.

A selected source artifact can be associated with multiple frozen
requirements. The exact links are preserved; a path absent from the
selected inventory is not necessarily irrelevant. All requirements
and qualification decisions remain open.

### Review notes and retained metadata

Active disagreement, follow-up, observation and withdrawn-note
commitments are represented separately. A withdrawal removes the
earlier note from the active set but preserves history. The view
does not authenticate reviewer labels, confirm independent review
completion or make a clinical qualification claim.

The observed provider head/state/merged fields describe only the
retained provider export. A frozen head may still be exactly
represented in the candidate even when its provider head has moved.
Both observations remain visible, including unclassified open PRs.
Recollect provider metadata if the current roster matters. Do not
supersede an active contributor's branch on the basis of an old
retained observation.

## Reproduce an export

Retain the digest printed by each capture command independently.
For the JSON view, this is its canonical envelope digest. For HTML
or CSV, it is the exact byte digest. Verification replays the original
native inputs and regenerates the entire view. For example:

```bash
python -m tools.issue160_private_source_reconciliation_csv verify \
  "${args[@]}" --table paths \
  --report "$RETAINED_PATHS_CSV" --report-sha256 "$INDEPENDENT_CSV_PIN" \
  --output "$NEW_VERIFIED_PATHS_CSV"
```

Use the equivalent JSON or HTML module with its original report and
digest, without the CSV-only table argument. Every output must be a
new private path outside the reviewed repository and note directory.
The command never overwrites source, journal, or earlier reports.

Exit 0 means the view was generated or reproduced. Exit 2 means
invalid or unavailable inputs. Neither exit status authorizes
supersession, merge, requirement closure or clinical deployment.

## Tests

```bash
python -m pytest -q \
  tests_unit/test_issue160_native_source_reconciliation_view.py \
  tests_unit/test_issue160_private_source_reconciliation_html.py \
  tests_unit/test_issue160_private_source_reconciliation_csv.py
```

These synthetic Git and provider fixtures test exact source
preservation, shared and prefix-overlapping paths, empty proposals,
review-note privacy and withdrawal, deterministic output,
formula guarding, cross-report commitments, and invalid input
refusal. They do not establish real-world clinical results.
