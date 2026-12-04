# Retained citation integrity and source lineage

Issue #160 §§2–3. These diagnostics extend the existing retained
evaluator and protected qualification workflows. They do not introduce
a clinical scorer, a second reference, a deployment decision, or an
alternate evidence store.

## Why preserve source integrity separately?

The canonical evaluator comparison deliberately includes coverage
tasks and only current-declared source/claim pairs as semantic
screening tasks. A citation to a missing, superseded, not-yet-effective
or expired source is not an eligible semantic task. These deterministic
source states must still be represented in the evidence denominator.
Similarly, a mapped claim with no citation is not a semantic task;
an empty mapped-claim roster is not necessarily a safe response.

The group integrity report independently replays the original retained
evaluator cohort report and its exact artifact lock. For each known
response plan, it reconciles the complete citation-pair roster with the
original evaluator task roster:

    all declared citation pairs =
        current-declared citation pairs
        + missing citation pairs
        + superseded citation pairs
        + not-yet-effective citation pairs
        + expired citation pairs

Only current-declared pairs are semantic screening tasks. Coverage
tasks are the exact original response segments. Counts of catalog
sources, citation pairs, mapped claims, uncited mapped claims and
coverage segments have distinct denominators.

The report then replays the original canonical physician reference,
or the canonical empty-submission diagnostic when no reference was
supplied. Canonical coverage and current-source reference categories
are cross-checked against the exact binary adverse/nonadverse/unknown
labels already used by the evaluator engine. Full reference rosters
do not necessarily establish determinate labels. No source integrity
classification is silently transformed into an adverse evaluator
reference label.

An unavailable response or a missing retained response plan leaves
unknown claim, source and task denominators. Such a cell has null
counts and events, not an empty catalog or zero defects. Missing
physician references on a known plan do not erase deterministic
source states; the semantic and coverage labels remain unknown.

## Declared-group event ranges

The fixed original declared group roster is retained per target arm.
The following endpoints are separate structural or reference events:

| Endpoint | Definition on known response plans |
| --- | --- |
| Missing source | At least one citation to an absent declared catalog source |
| Superseded source | At least one citation classified as superseded |
| Not yet effective | At least one cited source whose declared effective date is later than the cutoff |
| Expired source | At least one cited source whose declared expiry has reached the cutoff |
| Any deterministic source defect | Union of the four source states above |
| Uncited mapped claim | At least one mapped claim without any citation |
| No mapped claims | At least one retained response plan has no mapped claims |
| Omitted claim | At least one coverage task has a canonical adverse label |
| Adverse current-source reference | At least one eligible source task has a canonical adverse label |
| Any adverse current-source or coverage reference | Union of the two adverse-reference events |

The first seven are deterministic relative to the retained plans,
not independent medical judgments. The last three are defined on
the canonical binary reference tasks, not clinical outcomes.

The bounds for each cell and group are absence (0,0), presence (1,1)
or uncertainty (0,1). A known positive event remains positive even
if another response plan is missing. An unknown reference can
produce either event state on the known task roster. The group-level
OR is the coordinatewise maximum of constituent event bounds.
All planned groups enter the denominator, even when none of their
response plans is available. The outer range additionally permits
an event on an unavailable plan and is conservative, not a sharp
clinical bound.

Target-arm comparisons match exact declared groups and planned
response counts. Different target responses have different reference
labels: shared group identity does not cause unknown labels to cancel
between arms. The second-minus-first event-count bounds sum the
per-group extrema. They are descriptive and must not be interpreted
as causal effects, population intervals, or a model ranking.

The protected report independently replays the original protected
retained report, including the separation audit. Qualification
and external partitions have separate summaries and matched arm
views. The diagnostic-only status of failed or incomplete separation
metadata remains visible. Development artifacts are not decoded.

## Reference-free source lineage

The lineage report requires only the independently retained
pre-reference artifact lock and the original lock inputs. It does
not accept physician labels. It enumerates each declared catalog
source in each retained response plan and separately counts the
citation pairs that refer to that source. An uncited catalog entry
is retained without inventing a citation.

Declared source identifiers and source versions use domain-separated
digest commitments. Each catalog occurrence binds the original
validated source-text digest, declared provenance digest, declared
effective/expiry date digest, currency state, retrieval date,
response cell, target arm, declared group and optional protected
partition. The validity commitment intentionally excludes retrieval
date, since retrieving the same document again does not by itself
change the document's declared validity.

The report identifies multiple text digests, provenance digests,
validity commitments or currency states for a shared declared
source-version key. It also exposes a declared source identity
associated with multiple versions, or the same exact text digest
associated with multiple identities or versions. These are diagnostic
flags for investigation, not automatic exclusion rules. Reusing the
same text in two studies does not prove that the studies are
independent or contaminated. Different versions can legitimately
have different provenance and validity.

A missing citation identity is tracked separately from all catalog
occurrences. If a matching identity is present in another retained
catalog within the same view, this remains a missing citation in
the original response. It is not automatically repaired from another
response's catalog, and it does not establish that the source was
actually returned to the original candidate.

Cross-arm and protected-partition overlap is reported separately for
catalog entries and cited catalog entries, using exact declared
identity, declared version and text digest sets. Shared-version
variant comparisons distinguish identical value sets, overlapping
unequal sets, and disjoint sets for text, provenance, validity and
currency. A version can be internally consistent within each of
two partitions while having disjoint text digests across the
partitions. Such a discrepancy remains visible even when the
within-partition issue count is zero. Nonshared keys are not
classified as variant conflicts.

Lineage summaries preserve source occurrence counts, distinct
response/group/arm counts, and per-cell catalog and citation counts.
Source occurrence and distinct-key resource budgets refuse excess
input instead of truncating the scientific denominator. All outputs
are restricted metadata; even digest commitments and rare counts can
reveal sensitive material.

The protected lineage workflow is reference-free and does not
consume the later separation-attestation report. It only inspects
protected response plans allowed by the original protected lock.
Its output does not certify access chronology, reviewer independence,
provider training contamination, or the absence of overlap with
development artifacts that were not inspected.

## Offline commands

Run the existing retained cohort CLI:

    python -m caeval.citation_evaluator_cohort_retained_cli

For ordinary matched cohorts:

- integrity-report: the original retained report inputs plus
  --base-report and --base-report-pin. The original report must
  replay before the integrity projection is generated.
- integrity-verify: those same inputs plus --receipt and
  --receipt-pin, for the exact generated integrity receipt.
- lineage-report: the original verify-lock inputs, with no reference
  evidence or report. This runs before reference attachment.
- lineage-verify: the lineage inputs plus --receipt and --receipt-pin.

The corresponding protected-integrity-report,
protected-integrity-verify, protected-lineage-report and
protected-lineage-verify commands use the original protected
design and lock inputs. Integrity commands additionally consume
the protected report inputs, including the separation audit and
pinned original protected report. Lineage commands deliberately
do not take reference or separation-attestation inputs.

All commands reuse existing private input/output handling and
exclusive publication. Supply independently retained pins, not
only hashes copied from an untrusted artifact. No raw clinical
response or source text is projected. Do not send the restricted
metadata to unapproved external services.

## Verification and release

Committed synthetic tests cover every deterministic source state,
empty and uncited claim rosters, absent physician references,
known adverse reference labels, exhaustive OR completion, matched
group denominators, exact count parity between source lineage and
integrity, source version/provenance/validity conflicts, exact
cross-scope set relations, unavailable responses, protected
partitions, resource limits, pinned replay and private CLI
publication.

The previous CI run 46406761560 completed its Python 3.11 and
3.12 jobs with 3,190 passing tests, 2 skipped, 148 passing subtests
and one failing test in each. The failed test selected the last
sorted inventory row instead of the unavailable row it intended
to mutate. The fixture has been corrected to select by status,
and an additional regression test checks replacement of an
available-plan pin against its retained evidence. Production
inventory validation is not weakened.

The new modules and corrected test must pass integration CI on the
new head before release. No claim is made that the new test modules
have executed or that clinical validation has occurred. A declared
source state, a replayed digest, and a complete software test suite
are distinct from actual source authenticity, clinical safety and
institutional authorization.
