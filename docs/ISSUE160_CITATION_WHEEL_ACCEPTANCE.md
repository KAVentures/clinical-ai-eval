# Clean-wheel citation workflow acceptance

Issue #160: this software acceptance complements the existing approved
offline release checks, institutional acceptance, and detached citation
checkout tests. The previous wheel rehearsal exercised the experimental
citation assessment family but not the newer retained citation source,
dossier, review and continuity interfaces.

The new runner deliberately uses the existing **synthetic** native
test fixtures and canonical source calculations from the trusted
development checkout. It writes disposable native exports and invokes
the actual installed CLI through the separate approved interpreter with
`-I -B`, outside the checkout. The installed package is never edited
or augmented with pytest or the source fixture modules. The development
environment requires the usual `.[dev]` dependencies.

It first rechecks the approved core wheelhouse and installed release
using the original offline release verifier, and requires the source
checkout HEAD to agree with the approved release's source commit.
It also probes the installed interpreter prefix, isolated import flag,
and the actual application module origins. A passing probe is not a
cryptographic attestation of installed executable bytes.

## Operator command

From the exact trusted source checkout, after building and installing the
approved wheelhouse through the existing offline release workflow:

```sh
python -m tools.issue160_citation_wheel_acceptance \
  --bundle "$APPROVED_CORE_WHEELHOUSE" \
  --approve-release "$INDEPENDENT_RELEASE_ID" \
  --installed "$CLEAN_RELEASE_INSTALL" \
  --source-commit "$RETAINED_SOURCE_COMMIT" \
  --stage-timeout 120 --confirm-trusted-wheels \
  --output "$PRIVATE_CITATION_ACCEPTANCE_RECEIPT"
```

The runner accepts no clinical input paths, provider credentials or
model configuration. It requires a trusted POSIX environment. The
output is an exclusive JSON receipt outside source and approved release
directories. Each installed command receives a sanitized environment
and a private disposable working directory. POSIX process-group cleanup
handles timeouts and leaked child processes; this is not a network
sandbox, a disk quota, or containment of untrusted executable code.

## Checks

The interface inventory is inspected and independently reproduced
through the installed command, and compared to the source result.
For each of the matched and protected synthetic scopes, the runner
creates an initial two-snapshot study dossier and then extends it to
four declared positions with repeated native index commitments.

Every phase checks source freezing, intake derivation, exact intake
member roster and values, intake inspection, independently pinned
source replay, dossier build and exact member comparison, dossier
verification, structured review and replay, overview brief and replay,
and complete brief and replay. It then verifies continuity of the
original checkpoint prefix and the distinction between new declared
positions and independent index commitments. Finally a wrong index pin
and a tampered disposable dossier member must be rejected without
publishing a receipt. Each positive installed stdout response must be
the exact permitted metadata envelope; every receipt is compared
against a source-generated expected value, not just its embedded hash.

The retained summary includes the approved release and source pins,
version, installed module name roster, interface inventory digest and
all 28 stage outcomes per synthetic scope. Refusal stages carry no
success receipt. The report does not include filesystem paths, full
review text, source case content, raw CLI logs or provider data.
A failed or incomplete rehearsal refuses and does not publish a passing
report. The validator checks the complete fixed roster and authority
boundaries; it is not evidence that a forged report was actually run.
The actual CI process and independent artifact custody remain separate.

## Regression and CI

```sh
python -m pytest -q tests_unit/test_issue160_citation_wheel_acceptance.py
```

The checkout regression suite covers exact receipt comparisons,
metadata-only stdout, scope and stage completeness, refusal behavior,
installed import origin checks, timeout cleanup, release source pins and
a real synthetic native workflow through a checkout CLI adapter. That
adapter is intentionally not claimed as installed-wheel execution.
The new wheel job step uses the separate approved core interpreter for
the actual acceptance commands, after the existing approved payload
comparison and institutional acceptance steps.

This is synthetic software acceptance, not independent source review,
clinical validity, evidence of actual hospital use, proof of network
isolation, full repository CI or deployment authorization.
