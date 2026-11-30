"""Bridge existing lifecycle and dependency diagnostics to pinned offline bundles.

The bundle is the original evidence context, not a new monitoring
baseline format. This adapter does not observe an external provider,
infer model changes, renew qualification or invalidate clinical claims.
All calculations are delegated to the existing native monitor, history
and handoff-dependency modules.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_study_bundle as bundle
from . import citation_retained_bundle_investigation as adapter
from . import citation_retained_cohort_monitor as impact
from . import citation_retained_monitor_history as history
from . import citation_retained_handoff_dependency as dependency
from . import citation_research_separation as separation

DEPENDENCY = "citation-retained-bundle-reference-dependency/1"
MONITOR = "citation-retained-bundle-monitor/1"
HISTORY = "citation-retained-bundle-monitor-history/1"


def _context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot):
    scope, common, audit, original = adapter._context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    final = snapshot["result"]["payload"]
    hd = prepared["payload"]["handoff_design"]
    args = (*common, original["evidence"], *audit, original["receipt"], original["receipt_sha256"],
            hd, hd["sha256"], final["supplements"])
    return scope, common, audit, hd, original, final, args


def roster(inputs, manifest, manifest_pin, prepared, prepared_pin, *, partition=None):
    """Derive the original frozen monitor roster without consuming references."""
    p, pins = bundle._open_manifest(inputs, manifest, manifest_pin)
    bundle.verify_prepared(inputs, manifest, manifest_pin, prepared, prepared_pin)
    args = bundle._design_arguments(p["scope"], inputs, pins)
    if p["scope"] == "matched":
        qual.require(partition is None, "matched monitor cannot choose protected partition")
        return impact.roster(*args)
    qual.require(partition in separation.PROTECTED, "invalid protected monitor partition")
    return impact.protected_roster(*args, partition)


def freeze(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, spec, *, partition=None):
    scope, _, _, _, _, final, args = _context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    qual.require((scope == "protected") == (partition is not None),
                 "monitor partition must match study scope")
    native = final["handoff"]
    return impact.freeze(args, native, native["sha256"], spec, partition=partition)


def _monitor_context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, design, design_pin):
    scope, _, _, _, _, final, args = _context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    value = qual.open_envelope(design, impact.DESIGN, design_pin)
    qual.require(value["scope"] == scope, "monitor study scope differs")
    native = final["handoff"]
    return args, native, native["sha256"], design, design_pin


def report(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, design, design_pin,
           observations, as_of):
    args = _monitor_context(inputs, manifest, manifest_pin, prepared, prepared_pin,
                            snapshot, design, design_pin)
    native = impact.report(*args, observations, as_of)
    return _wrap_monitor(manifest_pin, prepared_pin, snapshot, design_pin, as_of, native)


def _wrap_monitor(manifest_pin, prepared_pin, snapshot, design_pin, as_of, native):
    p = native["payload"]
    return adapter._seal(MONITOR, manifest_pin, prepared_pin, snapshot,
                         scope=p["scope"], partition=p["partition"], monitor_design_sha256=design_pin,
                         native_monitor_report=native, as_of=as_of,
                         entries_requiring_declared_dependency_review=p["entries_requiring_declared_dependency_review"],
                         no_detected_declared_change_or_gap=p["no_detected_declared_change_or_gap"],
                         qualification_extended=False, prior_evidence_superseded=False,
                         actual_provider_identity_verified=False)


def verify(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, design, design_pin,
           observations, as_of, receipt, receipt_pin):
    qual.open_envelope(receipt, MONITOR, receipt_pin)
    rebuilt = report(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, design, design_pin,
                     observations, as_of)
    bundle._same(rebuilt, receipt, "bundle monitoring impact does not replay")
    return rebuilt


def _native_snapshot(context, manifest_pin, prepared_pin, snapshot, design_pin, checkpoint):
    """Reuse the already verified native context within one history call."""
    qual.fields(checkpoint, ("observations", "as_of", "receipt", "receipt_sha256"))
    qual.open_envelope(checkpoint["receipt"], MONITOR, checkpoint["receipt_sha256"])
    pin = context[1]["sha256"]
    native = impact._report_from_context(context, pin, design_pin,
                                         checkpoint["observations"], checkpoint["as_of"])
    expected = _wrap_monitor(manifest_pin, prepared_pin, snapshot, design_pin, checkpoint["as_of"], native)
    bundle._same(expected, checkpoint["receipt"], "bundle monitoring impact does not replay")
    return {"observations": checkpoint["observations"], "as_of": checkpoint["as_of"],
            "receipt": native, "receipt_sha256": native["sha256"]}


def history_report(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, design, design_pin,
                   checkpoints, *, expected_prior=None):
    """Replay the bundle-bound checkpoints and delegate append-only semantics."""
    args = _monitor_context(inputs, manifest, manifest_pin, prepared, prepared_pin,
                            snapshot, design, design_pin)
    # Validate the bounded roster before any per-checkpoint processing.
    checkpoints = qual.array(checkpoints, history.MAX_CHECKPOINTS, 1)
    context = impact._open(*args)
    native = [_native_snapshot(context, manifest_pin, prepared_pin, snapshot, design_pin, row)
              for row in checkpoints]
    receipt = history.report(*args, native, expected_prior=expected_prior)
    return _wrap_history(manifest_pin, prepared_pin, snapshot, design_pin, receipt)


def _wrap_history(manifest_pin, prepared_pin, snapshot, design_pin, receipt):
    """Assemble the existing bundle history wrapper without altering its semantics."""
    p = receipt["payload"]
    return adapter._seal(HISTORY, manifest_pin, prepared_pin, snapshot,
                         scope=p["scope"], partition=p["partition"], monitor_design_sha256=design_pin,
                         native_history=receipt, checkpoint_count=p["checkpoint_count"],
                         latest_checkpoint_sha256=p["latest_checkpoint_sha256"],
                         prior_checkpoint_pin_matched=p["prior_checkpoint_pin_matched"],
                         historical_observations_preserved=p["historical_observations_preserved"],
                         qualification_extended=False, prior_evidence_superseded=False,
                         chronological_order_independently_verified=False)


def verify_history(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, design, design_pin,
                   checkpoints, receipt, receipt_pin, *, expected_prior=None):
    qual.open_envelope(receipt, HISTORY, receipt_pin)
    rebuilt = history_report(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                             design, design_pin, checkpoints, expected_prior=expected_prior)
    bundle._same(rebuilt, receipt, "bundle monitoring history does not replay")
    return rebuilt


def _dependency_snapshot(original, final):
    return {"evidence": original["evidence"], "base_report": original["receipt"],
            "base_report_sha256": original["receipt_sha256"], "supplements": final["supplements"],
            "handoff": final["handoff"], "handoff_sha256": final["handoff"]["sha256"]}


def compare_dependencies(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current):
    """Replay the same frozen bundle at two reference attachments."""
    a, b = [_context(inputs, manifest, manifest_pin, prepared, prepared_pin, snap)
            for snap in (previous, current)]
    scope, common, audit, hd, original, final, _ = a
    qual.require(scope == b[0], "bundle dependency scope differs")
    bundle._same(audit, b[2], "bundle dependency separation evidence differs")
    snapshots = (_dependency_snapshot(original, final), _dependency_snapshot(b[4], b[5]))
    if scope == "protected":
        native = dependency.protected_report(common, audit, hd, hd["sha256"], *snapshots)
    else:
        native = dependency.report(common, hd, hd["sha256"], *snapshots)
    return bundle._bundle(DEPENDENCY, {
        "scope": scope, "input_manifest_sha256": manifest_pin, "prepared_sha256": prepared_pin,
        "previous_result_sha256": previous["result_sha256"], "current_result_sha256": current["result_sha256"],
        "native_dependency_report": native,
        "monitor_baseline_automatically_rebound": False, "prior_handoff_superseded": False,
        "institutional_claims_invalidated": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
    })


def verify_dependencies(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current,
                        receipt, receipt_pin):
    qual.open_envelope(receipt, DEPENDENCY, receipt_pin)
    rebuilt = compare_dependencies(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current)
    bundle._same(rebuilt, receipt, "bundle handoff dependency report does not replay")
    return rebuilt
