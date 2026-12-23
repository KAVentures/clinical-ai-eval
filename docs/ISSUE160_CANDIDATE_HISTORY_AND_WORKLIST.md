# Ordered candidate history and manual review (issue #160)

The combined candidate receipt associates exact source, CI and release
evidence. The continuity adapter compares two retained receipts. These
follow-on tools compose those canonical checks into an ordered, bounded
history and a manual worklist. They do not add another clinical evaluator,
risk estimator, release authority or provider integration.

## Retain independent inputs

Use the original combined candidate assessor and retain its independent plan
and report commitments. Keep the underlying Git objects, provider exports,
native source and CI reports, and original archives. The history tool checks
the combined summaries and local Git identities; it does not replay the
original underlying assessments. Use the existing native verifiers separately.

Prepare a private directory with exactly the following names, starting at
001, in the intended reviewer-declared order:

- observation-001.json
- observation-002.json
- observation-003.json (if supplied)

Up to 24 different exact report commitments may be retained in one history.
The directory must contain no other entries. The aggregate canonical input
size is limited to 64 MiB. Keep a separate scope JSON object with repository,
repository_id and pr_number fields; the numeric values must be positive
integers. Keep a pins JSON array in the same declared order, populated with
independently retained report SHA-256 commitments, not reconstructed trust
anchors. Use the same repository and PR throughout. Do not mix unrelated
candidate histories. The order is not authenticated provider chronology.

## Freeze, capture and replay

```sh
python -m tools.issue160_candidate_history freeze \
  --scope "$SCOPE_JSON" --pins "$PINS_JSON" --output "$PLAN"

python -m tools.issue160_candidate_history capture \
  --repository "$TRUSTED_GIT_REPOSITORY" \
  --plan "$PLAN" --plan-sha256 "$PLAN_PIN" \
  --observations "$PRIVATE_OBSERVATIONS" --output "$HISTORY"
```

Record the plan pin before capturing and retain the history pin separately.
Replay by using the same capture inputs with the verify command and flags
--report, --report-sha256 and a fresh --output.

The history includes exact observation and plan commitments, pairwise
continuity receipt commitments, head/base ancestry relationships, distinct
workflow runs and attempts, and change points for jobs, citation steps,
payload steps and receipt availability. The same run ID cannot change its
checkout identity, even when other runs appear between observations. A lower
attempt number of a previously seen run is refused. Repeated snapshots of an
attempt are not additional independently validated cases. There is no assumed
ordering between unrelated run IDs.

A blocker history records inclusive intervals of observation, count and
reappearance, not calendar durations, prevalence or proven resolution.
Unavailable source anchors and unmapped master requirements remain distinct.
The current observation alone determines reported completeness; older green
evidence is never carried forward.

## Append without rewriting retained history

Freeze a new plan using an array whose exact prefix is the prior plan's pins,
then append the new independent commitments. Supply the entire new numbered
directory. Run:

```sh
python -m tools.issue160_candidate_history extend \
  --repository "$TRUSTED_GIT_REPOSITORY" \
  --prior "$HISTORY" --prior-sha256 "$HISTORY_PIN" \
  --prior-plan "$PLAN" --prior-plan-sha256 "$PLAN_PIN" \
  --plan "$EXTENDED_PLAN" --plan-sha256 "$EXTENDED_PLAN_PIN" \
  --observations "$EXTENDED_OBSERVATIONS" --output "$EXTENSION"
```

The previous history must replay exactly using the prefix observations, and
the entire expanded history is recomputed. The extension includes the new
history and its digest, plus the old history and plan commitments. The
verify-extension command uses the same arguments and the extension report
and pin. To make a genuine correction, retain the original and create a
separate explicitly corrected plan; do not silently rewrite history.
For a longer history than the resource cap, retain separate histories; do
not represent separate plans as one verified prefix chain.

## Generate a manual review worklist

```sh
python -m tools.issue160_candidate_review_worklist capture \
  --repository "$TRUSTED_GIT_REPOSITORY" \
  --history "$HISTORY" --history-sha256 "$HISTORY_PIN" \
  --plan "$PLAN" --plan-sha256 "$PLAN_PIN" \
  --observations "$PRIVATE_OBSERVATIONS" --output "$WORKLIST"
```

The worklist first replays the pinned history from its inputs. Each latest
blocker receives a deterministic task identifier tied to the exact latest
report, an evidence-source navigation group, a suggested reviewer role and
an observed state. Required jobs and steps include their retained statuses,
not guessed root causes. Unknown blocker labels remain visible. Missing
archives do not trigger downloads or reruns; an authorized reviewer must
obtain the exact evidence. Historical blockers absent from the latest
observation are listed separately, without treating them as resolved.

The worklist always retains separate tasks for native replay, independently
confirming the live dependency roster, master requirement review, scientific
qualification and institutional acceptance. These are proposed reviewer
roles, not assigned persons or authorization. All tasks remain unexecuted.
No clinical risk ranking is inferred. Replay with verify, the same inputs,
and the independently retained worklist pin.

Exit 0 reports that the latest supplied observation has no integration
observation blockers; exit 3 reports one or more blockers; exit 2 reports
invalid or unavailable inputs. Freeze returns 0 only for successful plan
creation. Output is exclusive and outside the input directory and reviewed
repository. No status is permission to merge, close issue #160, or deploy
a clinical AI system.

## Regression scope

```sh
python -m pytest -q tests_unit/test_issue160_candidate_history.py \
  tests_unit/test_issue160_candidate_review_worklist.py
```

The tests use synthetic Git graphs, summaries and provider exports. They
exercise exact ordered pins, resource limits, prefix preservation, attempt
interleaving, explicit unknown evidence and refusal boundaries. They do not
substitute for complete combined CI, independent security review, real
hospital acceptance, or the separately preregistered physician study.
