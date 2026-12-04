# Private question-level review of the exact #188 candidate

The native worklist contains 14 source paths and 18 distinct proposal
references. The three declared questions per path are expanded into
54 individually addressable question contexts. No question is answered
or resolved by this expansion. Identical proposed blobs from different
PRs remain separately bound to their proposal context.

## Operator handoff

The question plan is frozen only after the canonical source worklist
replays. Each question identity includes the worklist digest, exact
proposal task identity, question ordinal and exact question text.
Changing the candidate, proposal, routing or text invalidates the plan.
The planned roles are suggestions for qualified independent reviewers;
no reviewer assignment or identity is authenticated.

An authorized operator can generate a blank response form for selected
proposal references. A form is not an event and cannot count toward
review progress. Fill a response using a pseudonymous reviewer label,
one of the established manual-note actions, a concise private observation
or follow-up, and optional evidence references. Do not copy raw patient
data, private source text or credentials into the note. For disagreements
or withdrawals supply the exact prior event digest. A withdrawal can
only be recorded under the same self-declared reviewer label and
cannot attach replacement evidence.

The new adapter reuses the canonical manual-note event validator,
including sequence, previous-event commitment, independently retained
event digests, exact task identity, same-task response and withdrawal
rules, resource limits and evidence roster checks. There is no second
event schema. Prepared events are proposals for private retention;
the operator must independently retain their exact digest and bytes.

A minimized report reproduces the worklist, question plan and complete
event history and exposes question-level and proposal-level counts.
It contains event digests but not private note text, reviewer labels or
external evidence references. A later extension must preserve the exact
prior event prefix and reproduce the prior observation before accepting
new events. A withdrawn note stays in history. Active observations,
follow-ups and disagreements do not mark a question resolved or a
reference reviewed. Independent expert review and institutional
authorization remain separate.

## CLI actions

Run `python -m tools.issue160_exact_question_review --help` for the
complete argument list. All actions require explicit private custody,
the exact native dossier and historical log inputs, the routing input
and its pin, and the retained worklist and its independent pin.

- `freeze`: generate the canonical question plan and retain its digest.
- `form`: select exact proposal task IDs in a JSON array to generate a
  blank private question form.
- `prepare-event`: validate existing private event history and prepare
  one response event; retain it and its digest separately.
- `capture`: reproduce the complete note chain and minimized report.
- `verify`: recompute the report against its independently retained pin.
- `extend`: validate the prior report and exact event prefix, then
  project an append-only extension.

No action changes a PR, publishes a reviewer response or authorizes a
merge. The native workflow exercises the empty plan and all six
role-specific forms without generating fictional reviewer responses.

## CI resource usage

The frozen #188 historical comparison in run 47425347451 reported
735/735 matching selected item contexts across five original dependency
groups. The overall run failed due to separate focused fixture tests;
the historical job conclusions remain explicit. A normal push of
review tooling continues to run the focused and native dossier jobs,
but does not launch another five historical rehearsals. Operators can
explicitly dispatch the historical campaign when changes to the
rehearsal mechanism or independent review warrant it. This does not
alter the full #188 integration CI or transfer its evidence to a new
candidate. Existing pending jobs are not represented as cancelled
or completed by this change.
