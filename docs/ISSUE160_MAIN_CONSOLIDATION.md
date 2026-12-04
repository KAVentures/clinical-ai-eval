# Issue 160: main-target consolidation of the frozen #181–187 stack

## Why consolidate now

The original main-target candidate #181 has completed all seven
required CI jobs. Later supplements have been kept separate to
preserve original CI evidence. The latest #186 and #187 focused
and native runs passed all three jobs each; their full matrices
were six of seven successful with Python 3.9 still running at
the time of this preparation. This is not a transfer of those
results to the new candidate.

The successful #187 native inventory job
[145175687002](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47370062292/job/145175687002)
reported 75 distinct historical source contexts, 60 final and
15 nonfinal, all 75 text previews available. It read 753,426
unique blob bytes. Static observations covered 30 Python sources,
14 workflows, 22 JSON objects and nine documentation contexts.
The Python 3.12 focused job reported 103 passed tests. A minimized
[retained inventory observation](issue160/retained-supplement-inventory-47370062292.json)
records the report and context-roster commitments. It is not
durable custody of the private inventory or independent human review.

The main branch was observed at
`ddeef492d45fbdde9c625ad803105db2854bedf5`.
The GitHub open PR listing returned 24 PRs, all draft. Seventeen
matched the original #181 dependency declarations exactly.
Seven additional main-target/stack PRs #181–187 were observed
with continuous exact base/head boundaries. The selected candidate
is a fresh main-target successor of frozen #187 head
`f028a2fc59bbd8b4e082bb975f409147548b4fab`, not another parallel
product feature lane. The original PRs are not modified or closed.

## Exact scope and source reconciliation

The [frozen scope](issue160/frozen-main-consolidation-181-187.json)
contains the original #181 target, original roster and original
native audit pin; the observed 24 PR identities; the seven ordered
stack boundaries; and the intended main-target branch label.
The scope is a developer declaration, not independent provider
approval. A new exact PR merge checkout must be bound to the
declared main and head through native Git objects. If main moves,
do not silently change the original scope.

The operator tool reuses the canonical source campaign and stack
consolidation verifier. The original #181 native audit must
reproduce the already independently retained commitment
`354ca4e316173c1834644560c4d8b7e8c5c3e16f04620e078c4fe8786f0d2f53`.
The current native audit includes all 24 frozen proposal subjects.
The source campaign verifies every shared original immutable
proposal, reports exact-entry and state transitions, and accounts
for the full ordered stack, extra candidate changes, and checkout.

A separate complete-tree comparison identifies any original
#181 checkout entry modified or removed in the proposed merge.
This deliberately does not infer that additive tooling is safe.
The original review obligations remain open, including the
13 unique paths with 17 nonmatching references at #181.
Later supplemental revisions may add new differing references.
All current nonmatching references are grouped by path while
retaining each proposal's fork, head and entry identity, with
separate historical and later counts. A grouped path is not a
claim that one review decision covers every source proposal.

## Provider observations

The dedicated workflow collects two bounded read-only open PR
listings and main-ref observations using the canonical provider
page parser. The first page must be terminal: a full page is
refused instead of inferring completeness. The observed candidate
must have the exact expected repository, branch, head and main.
Unclassified, missing or metadata-changed PRs and observed main
drift are explicit provider blockers. Even two matching listings
cannot prove atomicity, completeness, provider authenticity or
approval. These findings are kept separate from native source
preservation. Full original-attempt provider and CI custody
remains a separate acceptance requirement.

## Operation

The freeze action accepts a normalized scope, independently
retained SHA-256 pin, and target JSON with exact PR number,
base/head branch labels, base/head commits, merge checkout commit
and checkout tree. The native capture action requires two trusted
complete repositories containing the frozen historical and new
checkout objects, the frozen plan and pin, and both retained
provider listing snapshots. Verify repeats the native capture
against a separately retained original report and pin. The CLI
does not fetch or execute candidate code. The Actions workflow
provides the exact objects and the bounded listings; it executes
the review tooling only and emits a minimized aggregate summary.

```sh
python -m tools.issue160_main_consolidation freeze \
  --scope /private/scope.json --scope-sha256 "$SCOPE_PIN" \
  --target /private/target.json --confirm-private-custody \
  --output /private/plan.json

python -m tools.issue160_main_consolidation capture \
  --plan /private/plan.json --plan-sha256 "$PLAN_PIN" \
  --previous-repository /private/pr181 --current-repository /private/candidate \
  --before /private/before.json --after /private/after.json \
  --confirm-private-custody --output /private/report.json
```

All reports contain no raw source text but can still contain
private paths, object IDs and provider metadata. Retain them
privately; a public summary is not a replacement for the complete
native review. The workflow currently retains temporary reports
only; it does not claim independent durable raw custody.

## Remaining acceptance

Fresh main-target full CI, provider/receipt review of that exact
attempt, semantic review of differing original proposals and
supplemental source, release identity approval, security and
clinical review remain separate. The proposed candidate must not
be merged or used to close previous PRs solely because this
source campaign succeeds. No clinical evaluation endpoint,
physician validation protocol, scoring policy or patient data is
changed by this preparation. Issue 160 remains open.
