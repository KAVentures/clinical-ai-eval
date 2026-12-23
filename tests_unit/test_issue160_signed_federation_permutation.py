"""Native signed federation admission-order, missing-site and recovery oracle.

Every site is an actual synthetic local study journal. Every terminal
coordinator is a fresh private SQLite database. The report represents
only scoped, minimized site receipts; no clinical validity, actual site
identity, independent patients, pooled risk or deployment is inferred.
"""
from collections import Counter
import copy
from itertools import permutations

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_shadow_federation as federation
from caeval import oversight_shadow_federation_signatures as signing
from caeval import oversight_shadow_federation_signed_store as store
from caeval import oversight_shadow_federation_store as shared
from tests_unit.test_oversight_shadow_federation import study, d, FROZEN
from tests_unit.test_oversight_shadow_federation_signatures import signed_study, signed_data


SITES = ("alpha", "beta", "gamma")
STATES = {
    "alpha": "released_registered_frame",
    "beta": "suppressed_small_cells",
    "gamma": "withheld_unreconciled_frame",
}


def head(checkpoint):
    return checkpoint["payload"]["head_sha256"]


def selected(order, pins):
    return {name: pins[name] if name in order else None for name in SITES}


def assert_report(context, result, order, receipts, pins):
    p = result["payload"]
    q = p["aggregate"]["payload"]
    assert p["federation_plan_sha256"] == context[1]
    assert p["signing_plan_sha256"] == context[3]
    assert p["independent_signed_receipt_pins"] == selected(order, pins)
    assert p["algorithm"] == "Ed25519"
    assert p["received_site_signatures_verified"] is True
    for flag in (
        "site_mac_keys_required", "site_signing_seeds_required",
        "key_ownership_independently_verified", "trusted_timestamp_verified",
        "source_replay_independently_verified_by_coordinator",
        "clinical_validation", "decision_grade", "deployment_authorized",
    ):
        assert p[flag] is False
    expected = Counter(STATES[s] if s in order else "not_received" for s in SITES)
    assert q["planned_sites"] == 3
    assert q["received_sites"] == len(order)
    assert q["all_sites_received"] is (len(order) == 3)
    assert not q["all_sites_released_counts"]
    assert q["site_state_counts"] == {state: expected[state] for state in
                                     ("not_received", *federation.RELEASE_STATES)}
    assert [r["federation_site"] for r in q["site_results"]] == list(SITES)
    for row in q["site_results"]:
        name = row["federation_site"]
        state = STATES[name] if name in order else "not_received"
        assert row["release_state"] == state
        if name in order:
            assert row["receipt_sha256"] == pins[name]["receipt_sha256"]
            body = receipts[name]["payload"]["statement"]["site_receipt"]["payload"]["body"]
            for field in ("registered_frame", "logical_registered_event_rate_range"):
                assert row[field] == body[field]
        else:
            assert row["receipt_sha256"] is None
            assert row["registered_frame"] is None
            assert row["logical_registered_event_rate_range"] is None
    for key in ("received_receipt_macs_verified",
                "local_replays_independently_verified_by_coordinator",
                "actual_clinical_comparability_verified",
                "cross_site_patient_independence_verified",
                "cross_site_statistical_inference", "public_release",
                "differential_privacy", "clinical_validation", "decision_grade",
                "deployment_authorized"):
        assert q[key] is False
    assert q["asymmetric_site_signatures_verified"] is True
    assert q["pooled_patient_or_episode_denominator"] is None
    assert q["pooled_risk_estimate"] is None
    assert signing.verify_report(*context,
        {s: receipts[s] for s in order}, selected(order, pins), result, result["sha256"])


def assert_checkpoint(context, checkpoint, order, pins, *, final=None):
    p = checkpoint["payload"]
    assert p["journal_binding_sha256"] == store.binding(context[1], context[3])
    assert p["federation_plan_sha256"] == context[1]
    assert p["signing_plan_sha256"] == context[3]
    assert p["event_count"] == len(order) + int(final is not None)
    assert p["phase"] == ("collecting" if final is None else "finalized")
    assert p["site_count"] == len(SITES)
    assert p["admitted_site_count"] == len(order)
    assert p["admitted_site_receipt_pins"] == selected(order, pins)
    assert p["final_report_sha256"] == (None if final is None else final["sha256"])
    assert p["admitted_signatures_reverified"] is True
    assert all(p[k] is False for k in ("numeric_site_results_included", "site_keys_stored",
                                       "external_checkpoint_updated", "clinical_validation",
                                       "decision_grade", "deployment_authorized"))


def assert_restricted(document, sites, seeds):
    serialized = audit._canonical(document)
    for name in SITES:
        for secret in (sites[name]["key"], seeds[name]):
            assert secret.encode("ascii") not in serialized
    for private in (b"unit-0", b"patient_group_key", b"episode_key",
                    b"restricted_episode_results", b"site_window_inventory"):
        assert private not in serialized


def finalize_order(root, context, order, receipts, pins, sites, seeds):
    path = root / "coordinator.sqlite"
    created = store.initialize(path, *context)
    assert_checkpoint(context, created, (), pins)
    assert head(created) == shared.genesis(store.binding(context[1], context[3]))
    before = created
    for i, site in enumerate(order):
        # A received site's exact envelope and underlying pin must agree.
        # A stale checkpoint and a different site's receipt are invalid.
        with pytest.raises(audit.AuditError):
            store.admit(path, *context, head(before), site, receipts[site],
                        pins[site]["signed_sha256"], d("wrong-underlying-pin"), confirmed=True)
        other = next(s for s in SITES if s != site)
        with pytest.raises(audit.AuditError):
            store.admit(path, *context, head(before), site, receipts[other],
                        pins[other]["signed_sha256"], pins[other]["receipt_sha256"], confirmed=True)
        assert store.status(path, *context, head(before)) == before
        with pytest.raises(audit.AuditError):
            store.export(path, *context, head(before), selected(order[:i], pins))
        checkpoint = store.admit(path, *context, head(before), site, receipts[site],
                                 pins[site]["signed_sha256"], pins[site]["receipt_sha256"], confirmed=True)
        assert_checkpoint(context, checkpoint, order[:i+1], pins)
        assert head(checkpoint) != head(before)
        with pytest.raises(audit.AuditError):
            store.status(path, *context, head(before))
        assert store.status(path, *context, head(checkpoint)) == checkpoint
        assert_restricted(checkpoint, sites, seeds)
        before = checkpoint
    pinmap = selected(order, pins)
    # The terminal roster must represent missing sites explicitly; an
    # available-but-unadmitted signed receipt cannot be silently included.
    wrong = copy.deepcopy(pinmap)
    victim = SITES[0]
    wrong[victim] = pins[victim] if wrong[victim] is None else None
    with pytest.raises(audit.AuditError):
        store.finalize(path, *context, head(before), wrong, confirmed=True)
    incomplete = copy.deepcopy(pinmap)
    incomplete.pop(SITES[-1])
    with pytest.raises(audit.AuditError):
        store.finalize(path, *context, head(before), incomplete, confirmed=True)
    assert store.status(path, *context, head(before)) == before
    final = store.finalize(path, *context, head(before), pinmap, confirmed=True)
    p = final["payload"]
    assert_checkpoint(context, p["checkpoint"], order, pins, final=p["report"])
    assert_report(context, p["report"], order, receipts, pins)
    final_head = head(p["checkpoint"])
    assert p["report"] == signing.aggregate(*context, {s: receipts[s] for s in order}, pinmap)
    assert store.export(path, *context, final_head, pinmap) == final
    assert store.status(path, *context, final_head) == p["checkpoint"]
    for s in SITES:
        with pytest.raises(audit.AuditError):
            store.admit(path, *context, final_head, s, receipts[s],
                        pins[s]["signed_sha256"], pins[s]["receipt_sha256"], confirmed=True)
    with pytest.raises(audit.AuditError):
        store.finalize(path, *context, final_head, pinmap, confirmed=True)
    with pytest.raises(audit.AuditError):
        store.export(path, *context, final_head, wrong)
    recovery = store.backup(path, *context, final_head, pinmap)
    assert recovery["payload"]["checkpoint"] == p["checkpoint"]
    events = recovery["payload"]["events"]
    assert len(events) == len(order) + 1
    assert [e["payload"]["kind"] for e in events] == ["admit"] * len(order) + ["finalize"]
    assert [e["payload"]["data"]["site"] for e in events[:-1]] == list(order)
    previous = head(created)
    for i, event in enumerate(events, 1):
        ep = event["payload"]
        assert ep["sequence"] == i
        assert ep["previous_sha256"] == previous
        assert ep["plan_sha256"] == store.binding(context[1], context[3])
        previous = event["sha256"]
    assert previous == final_head
    assert_restricted(recovery, sites, seeds)
    assert_restricted(final, sites, seeds)
    for name in SITES:
        for secret in (sites[name]["key"], seeds[name]):
            assert secret.encode("ascii") not in path.read_bytes()
    restored = root / "restored.sqlite"
    assert store.restore_new(restored, *context, final_head, pinmap,
                             recovery, recovery["sha256"]) == final
    assert store.export(restored, *context, final_head, pinmap) == final
    assert store.backup(restored, *context, final_head, pinmap) == recovery
    with pytest.raises(audit.AuditError):
        store.verify_backup(*context, head(before), pinmap, recovery, recovery["sha256"])
    with pytest.raises(audit.AuditError):
        store.verify_backup(*context, final_head, wrong, recovery, recovery["sha256"])
    return final, recovery


def test_all_received_site_subsets_and_admission_orders_preserve_exact_terminal_history(
        signed_study, tmp_path):
    plan, sites, seeds, roster = signed_study
    context = (plan, plan["sha256"], roster, roster["sha256"])
    receipts, pins = signed_data(signed_study)
    # All 16 ordered subsets of three sites: 1 + 3 + 6 + 6.
    reports = {}
    observed = {}
    for length in range(4):
        for order in permutations(SITES, length):
            directory = tmp_path / ("order-" + ("-".join(order) or "empty"))
            directory.mkdir(mode=0o700)
            final, recovery = finalize_order(directory, context, order, receipts, pins, sites, seeds)
            p = final["payload"]
            subset = tuple(sorted(order))
            if subset in reports:
                # The canonical aggregate is order invariant, unlike
                # the journal's independently pinned historical head.
                assert reports[subset] == p["report"]
            else:
                reports[subset] = p["report"]
            observed[order] = (head(p["checkpoint"]), recovery)
    assert len(observed) == 16
    assert len(reports) == 8
    assert len({h for h, _ in observed.values()}) == 16
    for order, (h, recovery) in observed.items():
        other = tuple(reversed(order))
        if other != order:
            other_head, _ = observed[other]
            with pytest.raises(audit.AuditError):
                store.verify_backup(*context, other_head, selected(order, pins),
                                    recovery, recovery["sha256"])


def test_later_signing_roster_cannot_reauthenticate_original_terminal_history(signed_study, tmp_path):
    plan, sites, seeds, roster = signed_study
    context = (plan, plan["sha256"], roster, roster["sha256"])
    receipts, pins = signed_data(signed_study)
    order = ("alpha",)
    final, recovery = finalize_order(tmp_path, context, order, receipts, pins, sites, seeds)
    final_head = head(final["payload"]["checkpoint"])
    public = {name: signing.public_key(seed) for name, seed in seeds.items()}
    public["gamma"] = signing.public_key(d("replacement-unreceived-site-key"))
    changed = signing.freeze(plan, plan["sha256"], {
        "frozen_at": FROZEN, "key_governance_sha256": d("keys"),
        "site_public_keys": public,
    })
    other = (plan, plan["sha256"], changed, changed["sha256"])
    # Even changing a site that supplied no receipt changes the frozen
    # public-key roster; the original signed scope is immutable.
    assert changed["sha256"] != roster["sha256"]
    with pytest.raises(audit.AuditError):
        store.verify_backup(*other, final_head, selected(order, pins), recovery, recovery["sha256"])
    with pytest.raises(audit.AuditError):
        store.export(tmp_path / "coordinator.sqlite", *other, final_head, selected(order, pins))
    assert store.export(tmp_path / "coordinator.sqlite", *context, final_head, selected(order, pins)) == final
