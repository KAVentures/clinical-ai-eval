# Stage A: provider roster reconciliation and local source review

These offline operator tools extend the existing issue-160 source audit and
combined candidate assessment. They do not execute clinical models or authorize
a merge, supersession, clinical claim or deployment. Use an independently
retained source roster and exact CI identity throughout.

## Collect and retain the provider metadata

An authorized operator obtains the following REST responses in a trusted,
private environment. Store each as a JSON file in a new private directory.
Never include credentials, cookies, authorization headers or other secrets.

- repository.json: GET /repos/KAVentures/clinical-ai-eval
- before-main.json: GET /repos/KAVentures/clinical-ai-eval/git/ref/heads/main
- before-001.json onward: GET /repos/KAVentures/clinical-ai-eval/pulls
  with state=open, sort=created, direction=asc, per_page=100 and sequential page.
- detail-N.json: GET /repos/KAVentures/clinical-ai-eval/pulls/N
  for each listed PR, the integration candidate and every frozen dependency
  (including a dependency that is no longer listed).
- after-001.json onward: repeat the open-PR listing.
- after-main.json: repeat the main ref request.

Include the short terminal page; if the listing is an exact multiple of 100,
include the final empty page. If the second listing contains a previously unseen
PR, retain its detail if available; the changed listing still blocks exact
reconciliation. Do not retry until you obtain a desirable historical result.
Retain failed collection observations separately. A short or missing nonterminal
page, duplicate ID or noncanonical filename is refused.

The assembler drops unrelated PR body and user fields; titles and repository
metadata still require appropriate private custody. The operator must independently
retain the original query and response records. The assembler cannot prove that
the queries were actually issued or that the provider returned a complete listing.

```sh
python -m tools.issue160_provider_roster assemble-export \
  --directory "$PRIVATE_RAW_REST" --output "$EXPORT"
python -m tools.issue160_provider_roster pin-export --export "$EXPORT"
python -m tools.issue160_provider_roster freeze \
  --roster "$ROSTER" --roster-sha256 "$ROSTER_PIN" \
  --identity "$CI_IDENTITY" --output "$PROVIDER_PLAN"
python -m tools.issue160_provider_roster assess \
  --roster "$ROSTER" --roster-sha256 "$ROSTER_PIN" \
  --plan "$PROVIDER_PLAN" --plan-sha256 "$PROVIDER_PLAN_PIN" \
  --export "$EXPORT" --export-sha256 "$EXPORT_PIN" --output "$PROVIDER_REPORT"
```

The identity is the exact canonical CI identity object (repository and numeric
ID, PR number, base/head/checkout/tree IDs, run ID and attempt). Preserve the
independently retained pins, not a new pin reconstructed from an altered file.
Replay with verify and the same inputs plus --report and --report-sha256.

Two matching listings and details reduce observed inconsistency but do not
establish an atomic live provider view. A current preview commit can differ
from a historical tested merge commit even with identical head and base.
The tool reports that distinction instead of silently identifying them.
A missing detail, moved head, changed base, external fork, new unclassified PR
or closed dependency stays visible. A closed or merged dependency does not
establish preservation of its work. A refreshed roster proposal is not an
approved scope or proof that all open PRs are relevant.

## Generate source-review packets

First capture the canonical dependency audit from a trusted complete local
Git repository using the frozen roster. Then generate a path-level navigation
index by replaying the exact audit.

```sh
python -m tools.issue160_source_review_packets capture \
  --repository "$REPO" --audit "$AUDIT" --audit-sha256 "$AUDIT_PIN" \
  --roster "$ROSTER" --roster-sha256 "$ROSTER_PIN" --output "$PACKET"
```

Every dependency receives a branch-level review task, including empty proposals
and exact matches. Path tasks are retained for observed source differences or
overlaps. Each task carries the dependency-specific fork, head and candidate
entries, not a merged or averaged version of those entries. Navigation
components join exact-path and file/directory proposal overlaps, without
claiming the proposals cause an actual Git merge conflict. The tool does not
edit the Git worktree. Replay with verify and the independently retained
packet commitment.

## Optional private text preview

Do not publish preview output in PRs, public artifacts or shared logs.
The preview can contain private code or sensitive fixture text. Independently
authorize the exact task IDs before extracting any text.

Create a private JSON array of task ID strings from the packet. Then use:

```sh
python -m tools.issue160_private_source_preview freeze \
  --packet "$PACKET" --packet-sha256 "$PACKET_PIN" \
  --selected-task-ids "$TASK_IDS" --confirm-private-source-preview \
  --output "$PREVIEW_PLAN"

python -m tools.issue160_private_source_preview capture \
  --repository "$REPO" --packet "$PACKET" --packet-sha256 "$PACKET_PIN" \
  --plan "$PREVIEW_PLAN" --plan-sha256 "$PREVIEW_PLAN_PIN" \
  --audit "$AUDIT" --audit-sha256 "$AUDIT_PIN" \
  --roster "$ROSTER" --roster-sha256 "$ROSTER_PIN" \
  --confirm-private-source-preview --output "$PRIVATE_PREVIEW"
```

This replays the audit and source packet before reading ordinary Git blob
objects. It checks Git object IDs and reports exact SHA-256 commitments.
It never uses source-controlled diff drivers, worktree files, symlinks,
gitlink contents or candidate execution. Binary, unsupported text controls,
overlong text and exceeded byte or line limits are explicit unavailable
states; a truncated diff is never presented as complete. Mode-only changes
and absent versus empty paths are distinct even when text is equal.
Use a trusted private repository and private output directory; an output
receipt is not permission to disclose its text. Review separately any
unavailable previews and all unselected paths.

## Bind the operator review to the exact candidate

Use the original combined candidate plan and report, the canonical source
roster and audit, and the newly replayable metadata and packet receipts.

```sh
python -m tools.issue160_integration_review_brief capture \
  --repository "$REPO" \
  --combined-plan "$COMBINED_PLAN" --combined-plan-sha256 "$COMBINED_PLAN_PIN" \
  --combined-observation "$COMBINED" --combined-observation-sha256 "$COMBINED_PIN" \
  --roster "$ROSTER" --roster-sha256 "$ROSTER_PIN" \
  --provider-plan "$PROVIDER_PLAN" --provider-plan-sha256 "$PROVIDER_PLAN_PIN" \
  --provider-observation "$PROVIDER_REPORT" --provider-observation-sha256 "$PROVIDER_REPORT_PIN" \
  --provider-export "$EXPORT" --provider-export-sha256 "$EXPORT_PIN" \
  --dependency-audit "$AUDIT" --dependency-audit-sha256 "$AUDIT_PIN" \
  --source-packet "$PACKET" --source-packet-sha256 "$PACKET_PIN" \
  --output "$BRIEF"
```

The brief does not export private preview text. It replays the provider
assessment and canonical dependency audit-backed packet and checks their
association with the original combined candidate, source roster and tested
checkout. It separates source, metadata and CI observations and retains
all blockers. A complete historical CI observation cannot cancel an
unclassified current PR or a changed dependency head. The native combined
assessment (including exact CI exports, native archives and master
traceability) must be independently replayed using its existing verifier.
The brief's verification command uses the same inputs and the retained
report and digest.

Exit status 0 from provider assess or brief capture indicates absence of
reported blockers in the corresponding supplied observations; 3 indicates
reported blockers; 2 indicates unavailable or inconsistent inputs. Packet
and preview capture use 0 for successful receipt production only. No
status authorizes PR closure, merge or clinical use.

## Regression scope

```sh
python -m pytest -q \
  tests_unit/test_issue160_provider_roster.py \
  tests_unit/test_issue160_source_review_packets.py \
  tests_unit/test_issue160_private_source_preview.py \
  tests_unit/test_issue160_integration_review_brief.py
```

All test fixtures are synthetic. They exercise retained metadata identity,
pagination, stale heads, source graph replay, explicit path selection, Git
blob identity, resource bounds, and cross-receipt association. They do not
establish actual provider authenticity, hospital acceptance, scientific
qualification or safe clinical deployment.
