# Issue 160: supplemental exact-source review inventory

## Actual first native observation and test correction

The first dedicated commit-scope workflow
[47367974550](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47367974550)
reported a successful native replay in job 145162866539, with exact
report pin
`bddcfc15a7ad40d6d15007e184491fd5975c2fdd62f871b0c3922a0e1221728b`.
The historical scope remained #181 through #185, not the new tool head.

Its observed summary records 75 selected commits, 75 change events,
60 changed paths, 60 additions and 15 revisions. No original-entry
change, out-of-scope change, nonordinary entry, deletion,
reintroduction or boundary-hidden path was observed. This is native
tree preservation, not semantic or clinical approval.

The overall workflow failed: both focused Python jobs rejected a
nested merge as required, but the expected diagnostic string did not
allow the earlier noncontiguous-history diagnostic. The correction
in #186 allows either diagnostic without weakening rejection.
The replacement focused and full CI attempts must be assessed separately.
The original native summary is retained in
[issue160/retained-commit-scope-181-185-47367974550.json](issue160/retained-commit-scope-181-185-47367974550.json).
It is a minimized provider-log observation, not raw private report
custody, signed attestation or transfer of CI.

## Why this inventory

The source review requires actual independent decisions, not simply
path preservation. This module replays the original native history
and binds each distinct path plus exact Git entry to its historical
event references. Every observed entry context remains in scope,
including nonfinal and original entries, regardless of final tree
equality. Equal blob objects at two paths retain distinct review
contexts. The canonical private preview reader checks exact object
bytes and limits unique aggregate bytes; oversize, nonordinary or
unsupported text stays explicit rather than disappearing.

The inventory routes a human reviewer to the relevant category:
- Python tooling: imports, definitions, syntactic calls, unresolved
  call expressions, selected call-family markers and assertion count.
- Test files: assertions and helper behavior require actual review,
  not a conclusion based on the number of asserts.
- Workflows: declared triggers, permissions, jobs, action reference
  types, run-step counts and presence of secret references.
- JSON receipts and specs: bounded root structure and duplicate-key
  rejection, without treating structure as evidence validity.
- Documentation: heading and fence counts only; clinical and release
  claims require human review.

No candidate Python is imported or executed by the static reader.
YAML is inspected through a bounded BaseLoader with duplicate-key,
alias, anchor and explicit-tag rejection. GitHub expressions and
shell are not evaluated. Python alias features are syntactic and
may over- or under-report actual calls; dependency code, dynamic
resolution and runtime behavior are not inferred. A full-SHA action
reference is not an authenticity or safety conclusion. An absent
workflow permission declaration is not a read-only guarantee.

## Operator workflow

Use the canonical historical plan and report; retain their exact
pins separately. Run the new inventory capture command with the
same baseline and supplement repositories, plan and plan pin,
plus the historical report and its independently retained pin.

```sh
python -m tools.issue160_supplement_review_inventory capture \
  --baseline-repository /private/baseline \
  --supplement-repository /private/supplements \
  --plan /private/plan.json --plan-sha256 "$PLAN_PIN" \
  --history /private/history.json --history-sha256 "$HISTORY_PIN" \
  --confirm-private-custody --output /private/inventory.json
```

Record the inventory pin independently. Use the verify action with
the same arguments, a fresh output and the original report and pin.
The result must reproduce exactly. Keep the full inventory private:
although raw source and shell command text are omitted, names,
paths, object references and structural metadata can be sensitive.

The dedicated native workflow replays the previously observed
historical report hash, creates the inventory and independently
replays it. It emits only aggregate counts and commitments, not
the private contexts. The actual workflow status and results must
be observed; this document does not claim that it passed.

## Acceptance and unresolved blockers

The next independent reviewer must assess each relevant exact
context, including nonfinal content where appropriate. The source
preservation results do not resolve provider roster scope, release
identity approval, independent security review, clinical validity,
original runner authenticity or merge authorization. The current
main-target integration candidate remains subject to its own
review and CI requirements. No task is closed by this inventory.
