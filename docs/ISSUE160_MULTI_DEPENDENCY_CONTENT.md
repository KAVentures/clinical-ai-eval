# Multi-dependency exact content accounting

The existing dependency audit compares every changed path in each frozen
PR against its own fork, reviewed main and candidate. This is necessary,
but not sufficient to account for the complete integrated Git tree.
The candidate may additionally modify or omit unrelated main paths,
or introduce integration-only changes. Divergent proposals may both
appear in the branch history while only one exact entry remains.

The multi-dependency content gate extends the existing source audit and
two-branch integration gate. It is a read-only release-engineering
workflow. No candidate code executes, no working-tree file contents are
used, no Git refs change, and no pull request is merged or closed.

## Freeze the exact scope

Use the trusted local repository and exact independently pinned frozen
dependency roster and dependency audit described by the existing
issue-160 provider/source review guide. The repository must contain
all required pinned Git commits and tree objects.

```bash
native=(
  --repository "$TRUSTED_REPO"
  --roster "$FROZEN_ROSTER" --roster-sha256 "$ROSTER_PIN"
  --audit "$RETAINED_AUDIT" --audit-sha256 "$AUDIT_PIN"
)
python -m tools.issue160_multi_dependency_content freeze \
  "${native[@]}" --output "$NEW_CONTENT_PLAN"
```

Record the printed plan digest independently. The plan independently
replays the audit and reproduces the exact reviewed-main and candidate
tree digests. It binds the declared candidate commit rather than a
moving Git ref or current working-tree state.

For each changed path, retain every dependency reference and its own
fork and proposed Git entry. Exact Git entries include mode, object
type and full object ID. A missing entry is represented by null.

## Conservative proposed tree

Start from the reviewed-main tree. Classify each distinct changed path:

| State | Meaning |
| --- | --- |
| main_already_matches_proposal | Every proposing branch has the same proposed entry and main already contains that entry (or deletion) |
| automatic_exact_proposal | Every proposed entry agrees and every relevant fork entry matches reviewed main |
| divergent_proposed_entries | At least two proposals select different exact entries |
| reviewed_main_differs_from_fork | The proposed entries agree but reviewed main differs from at least one relevant fork and from the proposal |

The first two states have a deterministic exact proposed entry. The
other two retain main provisionally and require an explicit resolution.
A stacked dependency's own fork is preserved. No precedence is inferred
from PR number, branch name or ancestry, even if a later commit is an
ancestor of the candidate. A matching entry does not prove that the
feature works.

Check the provisional flat tree for file/directory conflicts, including
conflicts with unchanged reviewed-main entries. Both endpoints require
explicit specifications. The provisional tree digest is a commitment
to the provisional flat entries, not a valid Git tree if conflicts
remain. Only a conflict-free automatically proposed tree receives an
automatic exact tree digest.

The plan also reports all actual candidate deltas outside the exact
proposal path roster. An extra file, modified main path or removed main
path is not silently treated as a justified integration change.

## Compare the candidate without a resolution

```bash
plan_args=(
  "${native[@]}"
  --plan "$CONTENT_PLAN" --plan-sha256 "$CONTENT_PLAN_PIN"
)
python -m tools.issue160_multi_dependency_content check \
  "${plan_args[@]}" --output "$NEW_CONTENT_CHECK"
```

The check reports each unresolved path and each differing expected or
actual candidate entry. Remaining conflicts are explicit; expected
tree completeness is unavailable when required specifications remain.
Exit 0 means the check was generated, not that the source gate passed.
Invalid input produces exit 2.

Review candidate differences as actual Git observations, not a
functional-equivalence verdict. Do not copy all candidate entries into
a resolution automatically. A resolution specification describes an
explicitly reviewed intended exact entry; it must not be used merely
to silence differences.

## Explicitly specify intended resolutions

After independent review, prepare a JSON document with one rows array.
Each row has exactly path, expected, and basis_sha256. Expected is a
valid Git entry object (mode, type, oid) or null to specify deletion.
The evidence-basis digest is an independently retained SHA-256 reference;
the tool does not verify its content, author or review adequacy.

All required resolution paths must appear exactly once. Additional
rows are allowed only for nonredundant explicit integration edits.
The resulting complete flat tree must be valid; conflicting file and
descendant entries are refused.

```bash
python -m tools.issue160_multi_dependency_content freeze-resolutions \
  "${plan_args[@]}" --spec "$EXPLICIT_RESOLUTION_SPEC" \
  --output "$NEW_RESOLUTION_DOCUMENT"
```

An operator may instead use named source sides to avoid copying Git
object IDs manually. Prepare a choices array containing one explicit
object per selected path:

| Field | Meaning |
| --- | --- |
| path | Exact path in the frozen accounting scope |
| side | reviewed_main, candidate, proposed, fork, absent, or explicit_entry |
| dependency_pr | Exact PR number for proposed/fork; otherwise null |
| explicit_entry | Exact Git entry for explicit_entry; otherwise null |
| basis_sha256 | Independent review-basis digest |

Choose each side explicitly. There is no default or automatic selection.
Proposed and fork require an exact dependency/path reference. The
candidate side is not an approval. Absent is an explicit deletion.
A future unrelated integration edit outside this frozen accounting scope
requires the lower-level native specification workflow.

```bash
python -m tools.issue160_explicit_content_selection capture \
  "${plan_args[@]}" --choices "$OPERATOR_CHOICES" \
  --confirm-private-custody --output "$NEW_SELECTION_REPORT"
```

Independently retain its digest, then export its native resolution
document only after exact replay:

```bash
python -m tools.issue160_explicit_content_selection export-resolution \
  "${plan_args[@]}" --choices "$OPERATOR_CHOICES" \
  --report "$SELECTION_REPORT" --report-sha256 "$SELECTION_REPORT_PIN" \
  --confirm-private-custody --output "$NEW_RESOLUTION_DOCUMENT"
```

The selected entries may individually match the candidate while other
candidate differences remain. Inspect both selected-entry observations
and the entire expected-tree comparison.

## Recheck the whole candidate with explicit specifications

```bash
python -m tools.issue160_multi_dependency_content check \
  "${plan_args[@]}" \
  --resolutions "$RESOLUTION_DOCUMENT" --resolutions-sha256 "$RESOLUTION_PIN" \
  --output "$NEW_CONTENT_CHECK"
```

The check replays the plan and resolutions before comparing every tree
entry. It separately reports exact accounted content and whether all
declared dependency heads are ancestors of the candidate. Content
matches without ancestry remain visible. Neither finding establishes
semantic equivalence, passing integration tests, independent review,
permission to supersede a dependency or clinical qualification.

Use verify-plan for the plan, and verify with the retained report and
its independently retained digest for the check. Always write to a new
private output file outside the repository.

## Connect the accounting to native review tasks

Use the common native replay and journal argument array from
[ISSUE160_NATIVE_SOURCE_RECONCILIATION_VIEW.md](ISSUE160_NATIVE_SOURCE_RECONCILIATION_VIEW.md).
The native accounting view reconstructs the exact source audit and
content plan from the original combined replay package, joins all
changed paths to their existing branch/path journal tasks, and retains
the independent native replay review obligation. No new tasks are
invented for candidate-only changes.

```bash
python -m tools.issue160_native_content_accounting_view capture \
  "${args[@]}" --output "$NEW_ACCOUNTING_VIEW"
```

Optionally include the exact resolution document and independent pin.
If an explicit basis digest matches an active note on a linked task,
an active note on another task, a withdrawn note, or no retained note,
the view distinguishes those observations. No digest match authenticates
reviewer identity or proves the note supports the specific resolution.

Generate an offline browser view from the same native inputs:

```bash
python -m tools.issue160_private_content_accounting_export capture \
  "${args[@]}" --format html --output "$NEW_ACCOUNTING_HTML"
```

The HTML has no scripts or external resources. Exact metadata and task
links are escaped; source blob text, reviewer note bodies and reviewer
labels are excluded. The export still contains internal project
metadata and is not encrypted.

Other format choices produce normalized CSV tables:

| Format | Row unit |
| --- | --- |
| paths | One accounting navigation path |
| proposal-references | One exact proposal/path reference |
| task-links | One distinct path/journal task association |
| tasks | One distinct linked journal task |
| resolution-bases | One explicit resolution specification |

Import CSV as UTF-8 text with automatic formula evaluation and type
conversion disabled. The existing CSV guard reduces accidental
formula evaluation but is not a universal spreadsheet security
guarantee. Use canonical JSON or normalized keys for joins.
Do not sum repeated path-to-task links as independent reviews.

Verify the native JSON view and each export using the same original
inputs and optional resolution document. For the JSON view use its
envelope digest; for HTML or CSV use the exact byte digest. All
requirements and review tasks remain open.

## Prepare all accounting outputs together

When several review roles need the same complete evidence, the private
accounting directory command avoids independently regenerating each
navigation export. Use the same native replay/journal arguments and
optional exact resolution document:

```bash
python -m tools.issue160_private_content_accounting_directory prepare \
  "${args[@]}" --directory "$NEW_PRIVATE_ACCOUNTING_DIR"
```

The directory contains the following members:

| File | Content |
| --- | --- |
| accounting-manifest.json | Exact complete directory roster and byte commitments |
| source-reconciliation.json | Canonical native reconciliation and journal commitments |
| content-plan.json | Exact multi-dependency tree plan |
| content-check.json | Exact candidate-tree comparison |
| accounting-view.json | Native review task and whole-tree accounting navigation |
| content-resolutions.json | Optional explicitly supplied resolution document |
| accounting.html | Offline local browser review |
| paths.csv | Complete changed-path navigation |
| proposal-references.csv | Every exact dependency/path reference |
| task-links.csv | Normalized path/journal task associations |
| tasks.csv | Distinct linked journal tasks |
| resolution-bases.csv | Explicit resolution and retained basis observations |

The manifest records every member's size and exact SHA-256 digest.
The manifest is written last, after all other files are read back.
The output directory must be new, outside the trusted repository and
all protected input locations, with an approved existing private parent.
An interrupted directory without a complete verified manifest is not a
successful review export. Do not repair it in place; preserve it for
investigation and generate a new directory.

Record the manifest digest through an independent approved channel.
To regenerate and compare every member against the original native
inputs, run:

```bash
python -m tools.issue160_private_content_accounting_directory verify \
  "${args[@]}" --directory "$ACCOUNTING_DIR" \
  --accounting-manifest-sha256 "$ACCOUNTING_MANIFEST_PIN"
```

Use the same resolution document and independent digest if one was
included in preparation. Verification never overwrites the directory.
The canonical native reports and navigation exports must all reproduce
byte for byte. A complete directory does not mean the underlying
source observations are complete or all differences are accounted for.

### Recipient transport integrity

An authorized recipient without the original trusted repository and
private replay package may inspect the retained directory's bytes and
cross-report commitments. This is a transport integrity operation, not
native replay. Obtain the expected manifest digest independently from
the authorized sender before trusting the delivered bytes.

```bash
python -m tools.issue160_private_content_accounting_directory inspect-custody \
  --directory "$RECEIVED_ACCOUNTING_DIR" \
  --accounting-manifest-sha256 "$INDEPENDENT_MANIFEST_PIN" \
  --confirm-private-custody --output "$NEW_PRIVATE_CUSTODY_RECEIPT"
```

The receipt explicitly records that the original Git tree, provider
review and journal were not replayed, and the HTML/CSV were not
regenerated. It does not authenticate the manifest author, the reviewer,
or the underlying evidence. A sender can reseal altered output; a
digest received with the same untrusted directory cannot establish
independent custody. Treat transported reports as untrusted until
authorized inspection and the appropriate security checks complete.
All directory members require private custody, including the HTML,
CSV and exact Git entry identifiers. No encryption is performed.

## Regression coverage

```bash
python -m pytest -q \
  tests_unit/test_issue160_multi_dependency_content.py \
  tests_unit/test_issue160_explicit_content_selection.py \
  tests_unit/test_issue160_native_content_accounting_view.py \
  tests_unit/test_issue160_private_content_accounting_export.py \
  tests_unit/test_issue160_private_content_accounting_directory.py
```

Tests use synthetic Git repositories and original native replay
fixtures. They exercise overlapping and stacked proposals, exact
object preservation, candidate-only changes, explicit resolutions,
prefix conflicts, task associations, basis-state observations,
privacy and deterministic replay. These are software checks,
not clinical outcomes or independent qualification findings.
