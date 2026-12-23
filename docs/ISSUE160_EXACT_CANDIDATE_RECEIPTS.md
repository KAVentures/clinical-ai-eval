# Exact #188 historical contract observations and selected CI receipts

## Retained observations

The first dedicated dossier workflow (47425347451) successfully produced
the native unresolved source report and all five historical regression
comparisons against the frozen #188 merge checkout. Its two focused jobs
failed on the synthetic historical dependency fixture, so the overall
workflow did not pass. This separation is retained explicitly.

| Original dependency | Job | Original and successor item contexts |
| --- | ---: | ---: |
| 162 | 145364281406 | 176 |
| 163 | 145364281366 | 156 |
| 168 | 145364281555 | 278 |
| 170 | 145364281481 | 101 |
| 177 | 145364281379 | 24 |
| **Total** | | **735** |

Every group reported zero missing, additional or changed identities,
and zero comparison blockers. These are selected item contexts, not
735 unique tests across groups. The original #163 comparison includes
one consistently skipped item; a matching result does not mean every
item passed. The retained minimized projection includes exact native
report hashes, job IDs, candidate merge identity and the canonical
historical contract specification and plan hashes.

The replacement focused Python 3.12 job reported 64 passed, two
skipped and one failed. That failure used PR 123 as the invalid
historical candidate, which correctly fails the earlier constraint
that the dependency PR must precede the historical candidate. The
test now uses PR 180 (still distinct from the pinned 181, but after
the fixture dependency 162), so the intended identity check is tested
without weakening either validation.

## Historical log projection review

The new review module verifies that the observed candidate and the
retained original contract specification regenerate the exact successor
plan; every original case must appear once with a distinct job and
report identity, expected selected-file count, exact checkout and
plan, and consistent item denominators. Missing or adverse
observations cannot contribute to matching item totals. Overall
workflow success is kept separate from historical case comparisons.
All authority flags remain false.

The original complete private profiles and raw historical reports
were not retained by this workflow. The log-summary hashes are not
a replacement for those artifacts. Reproducing the projection is
metadata validation, not original execution or authenticated provider
evidence.

## Selected #188 application archives

Full CI attempt 47424311256/1 was observed with capabilities,
fixtures, smoke and wheel successful and three Python jobs still
running. The three application archives were independently observed
in the provider artifact listing; their exact IDs and archive
SHA-256 strings are frozen in
[frozen-partial-receipts-188.json](issue160/frozen-partial-receipts-188.json).
No Python archive was selected in this observation.

The dedicated receipt workflow reconstructs the same 24-dependency
source roster used by the successful #188 native consolidation.
It uses the canonical provider collector and native partial receipt
reviewer to acquire the exact attempt and verify selected archive
bytes, native checkout/source audit, application source association
and release claim consistency. New Python archives may appear in
the collection, but are excluded from this selected review. A
later complete review must independently retain all six exact
archive IDs and digests before claiming complete receipt replay.

Provider snapshot changes, additional PRs, and other observed
scope blockers are not silently resolved. The additional #189
review PR is outside the earlier #188 frozen roster; this may
produce a provider scope blocker without invalidating the exact
historical source identity. The workflow retains raw provider
exports and archives only in private temporary storage, and logs
minimized observations. It uses read-only provider credentials.

No prior full CI result, independent release approval, semantic or
clinical qualification transfers. This does not change the tested
#188 head or authorize a merge, deployment, or closure.
