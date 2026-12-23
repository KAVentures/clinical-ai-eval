"""Derive the existing detached dossier input roster from pinned transports.

The operator freezes source index pins, optional change receipt pins,
an optional computation specification and an optional independent prefix
anchor before loading the private transports. History and sensitivity
receipts are freshly computed, not independently retained before intake.

No original response plans, reviewer submissions, credentials or provider
calls are involved. Source transport inspection is metadata inspection,
not original scientific replay. The existing workflow plan and report
remain the only dossier calculation contract.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_detached_history as history
from . import citation_retained_detached_history_structure as history_structure
from . import citation_retained_detached_joint_diagnostic as joint
from . import citation_retained_detached_native_revision_comparison as comparison
from . import citation_retained_detached_pair as pair
from . import citation_retained_detached_revision_sensitivity as sensitivity
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_workflow as workflow
from . import citation_retained_detached_workflow_plan as plan
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as export

SPEC = "citation-retained-detached-workflow-intake-spec/1"
REPORT = "citation-retained-detached-workflow-intake-report/1"
INDEX = "citation-retained-detached-workflow-intake-index/1"
INSPECTION = "citation-retained-detached-workflow-intake-inspection/1"
REPLAY = "citation-retained-detached-workflow-intake-replay/1"
LIMIT = workflow.LIMIT
SPEC_FIELDS = ("snapshot_index_sha256s", "native_change_sha256s", "joint_spec_sha256",
               "expected_checkpoint")
FALSE_FLAGS = (*plan.FALSE_FLAGS, "original_scientific_replay_established",
               "individual_task_assignments_reconstructed",
               "source_author_identity_authenticated",
               "derived_receipt_pins_independently_retained_before_intake")
LIMITATIONS = (
    "Source index and selected optional receipt pins were supplied by the operator.",
    "The source transports were structurally and arithmetically inspected during derivation.",
    "History and sensitivity receipts were computed during intake; their generated pins were not independently retained beforehand.",
    "Independent retention of the resulting intake index and workflow plan is a separate custody step.",
    "Metadata-only intake inspection does not freshly inspect the source transports.",
    "No original scientific replay, source identity, clinical qualification, or authorization is established.",
)


def freeze_spec(spec):
    qual.fields(spec, SPEC_FIELDS, "intake specification field roster differs")
    indexes = history._pins(spec["snapshot_index_sha256s"])
    qual.require(len(indexes) >= 2, "intake requires at least two snapshots")
    count = len(indexes) - 1
    changes = [None if pin is None else qual.digest(pin)
               for pin in qual.array(spec["native_change_sha256s"], count, count)]
    # Identical ordered pairs must carry the same optional analysis.
    seen = {}
    for key, pin in zip(zip(indexes, indexes[1:]), changes):
        if key in seen:
            qual.require(seen[key] == pin, "repeated intake pair has different native change selection")
        seen[key] = pin
    jp = spec["joint_spec_sha256"]
    if jp is not None:
        qual.digest(jp)
    return qual.seal(SPEC, {
        "snapshot_index_sha256s": indexes,
        "native_change_sha256s": changes,
        "joint_spec_sha256": jp,
        "expected_checkpoint": history._anchor(spec["expected_checkpoint"], len(indexes)),
        "research_only": True,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
    })


def open_spec(spec, pin):
    p = qual.open_envelope(spec, SPEC, pin)
    qual.fields(p, (*SPEC_FIELDS, "research_only", *FALSE_FLAGS, "classification"),
                "intake specification receipt fields differ")
    structure._same(spec, freeze_spec({key: p[key] for key in SPEC_FIELDS}),
                    "intake specification does not reproduce")
    return p


def _pairs(p):
    indexes = p["snapshot_index_sha256s"]
    seen = {}
    return [seen.setdefault(key, i) for i, key in enumerate(zip(indexes, indexes[1:]), 1)]


def _joint_spec(p, value):
    pin = p["joint_spec_sha256"]
    if pin is None:
        qual.require(value is None, "unexpected unselected intake joint specification")
        return
    limits = joint._spec(value, pin)
    qual.require(limits["total_enumeration_nodes"] * len(set(_pairs(p))) <= plan.MAX_JOINT_NODES,
                 "intake total joint enumeration budget exceeded")


def _role(kind, i):
    return plan._position_role(kind, i)


def _schemas(p):
    roles = {"source_spec": SPEC, "plan": plan.SCHEMA, "report": REPORT,
             "history": history.REPORT}
    for i, _ in enumerate(p["snapshot_index_sha256s"], 1):
        roles[_role("snapshot", i)] = export.INDEX
    for i, pin in enumerate(p["native_change_sha256s"], 1):
        roles[_role("sensitivity", i)] = sensitivity.SCHEMA
        if pin is not None:
            roles[_role("native_change", i)] = bundle.CHANGE
    if p["joint_spec_sha256"] is not None:
        roles["joint_spec"] = joint.SPEC
    return roles


def _independent_pins(p, source_pin):
    result = {"source_spec": source_pin}
    result.update({_role("snapshot", i): pin for i, pin in enumerate(p["snapshot_index_sha256s"], 1)})
    result.update({_role("native_change", i): pin for i, pin in enumerate(p["native_change_sha256s"], 1)
                   if pin is not None})
    if p["joint_spec_sha256"] is not None:
        result["joint_spec"] = p["joint_spec_sha256"]
    return result


def _member_order(p):
    roles = _schemas(p)
    order = ["source_spec", "plan", "history"]
    order.extend(_role("snapshot", i) for i in range(1, len(p["snapshot_index_sha256s"]) + 1))
    if "joint_spec" in roles:
        order.append("joint_spec")
    for i, pin in enumerate(p["native_change_sha256s"], 1):
        order.append(_role("sensitivity", i))
        if pin is not None:
            order.append(_role("native_change", i))
    order.append("report")
    qual.require(set(order) == set(roles), "intake member order differs")
    return order


class _Collector:
    """Collect generated metadata while retaining only the adjacent transport pair.

    The native history engine remains responsible for its own sequence,
    recurrence, resource and independent checkpoint validation. This
    wrapper does not replace the native loader's transport inspection.
    """
    def __init__(self, p, loader, expected_entries=None):
        self.p = p
        self.expected_entries = expected_entries
        self.loader = loader
        self.inputs = {}
        self.cache = {}
        self.previous = None
        self.total = 0

    def add(self, role, value):
        qual.require(role not in self.inputs, "duplicate intake output role")
        self.total += len(qual.canonical(value))
        qual.require(self.total <= LIMIT, "aggregate intake metadata budget exceeded")
        if self.expected_entries is not None:
            workflow.check_member(role, value, self.expected_entries)
        self.inputs[role] = value

    def load(self, position, pin, validate):
        role = _role("snapshot", position + 1)

        def preflight(index):
            validate(index)
            # The native directory reader invokes this callback on its
            # original descriptor before opening any transport members.
            if self.expected_entries is not None:
                workflow.check_member(role, index, self.expected_entries)

        index, files = self.loader(position, pin, preflight)
        self.add(role, index)
        if self.previous is not None:
            old_index, old_files = self.previous
            key = old_index["sha256"], index["sha256"]
            value = self.cache.get(key)
            if value is None:
                native_pair = pair._inspect_verified(old_index, old_files, index, files)
                value = sensitivity._from_verified(old_index, old_files, index, files, native_pair)
                self.cache[key] = value
            self.add(_role("sensitivity", position), value)
        self.previous = index, files
        return index, files

    def finish(self, result):
        self.previous = None
        self.add("history", result)
        return self.inputs


def _make_plan(p, inputs):
    return plan.freeze({
        "history_sha256": inputs["history"]["sha256"],
        "snapshot_index_sha256s": p["snapshot_index_sha256s"],
        "sensitivity_sha256s": [inputs[_role("sensitivity", i)]["sha256"]
                               for i in range(1, len(p["snapshot_index_sha256s"]))],
        "native_change_sha256s": p["native_change_sha256s"],
        "joint_spec_sha256": p["joint_spec_sha256"],
        "expected_checkpoint": p["expected_checkpoint"],
    })


def _report(p, source_pin, frozen, inputs):
    hp = inputs["history"]["payload"]
    first_positions = _pairs(p)
    rows = []
    for i, first in enumerate(first_positions, 1):
        sp = inputs[_role("sensitivity", i)]["sha256"]
        rows.append({
            "position": i,
            "first_ordered_pair_position": first,
            "previous_index_sha256": p["snapshot_index_sha256s"][i - 1],
            "current_index_sha256": p["snapshot_index_sha256s"][i],
            "derived_sensitivity_sha256": sp,
            "selected_native_change_sha256": p["native_change_sha256s"][i - 1],
        })
    return qual.seal(REPORT, {
        "source_spec_sha256": source_pin,
        "workflow_plan_sha256": frozen["sha256"],
        "scope": hp["scope"],
        "snapshot_count": hp["snapshot_count"],
        "adjacent_pair_count": len(rows),
        "distinct_ordered_pair_count": len(set(first_positions)),
        "derived_history_sha256": inputs["history"]["sha256"],
        "latest_checkpoint_sha256": hp["latest_checkpoint_sha256"],
        "derived_sensitivity_sha256s": [row["derived_sensitivity_sha256"] for row in rows],
        "by_adjacent_pair": rows,
        "selected_joint_spec_sha256": p["joint_spec_sha256"],
        "independent_checkpoint_matched": p["expected_checkpoint"] is not None,
        "source_transport_inspections_declared_at_derivation": True,
        "optional_native_exact_matrix_checks_required_at_dossier_build": any(
            pin is not None for pin in p["native_change_sha256s"]),
        "optional_joint_diagnostics_required_at_dossier_build": p["joint_spec_sha256"] is not None,
        "generated_plan_requires_independent_retention": True,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def _index(p, source_pin, files):
    schemas = _schemas(p)
    qual.require(set(files) == set(schemas), "intake package member roster differs")
    pins = _independent_pins(p, source_pin)
    entries = []
    total = 0
    for role, schema in sorted(schemas.items()):
        value = files[role]
        pin = pins.get(role, value["sha256"])
        row = workflow._entry(role, value, schema, pin)
        total += row["canonical_bytes"]
        qual.require(total <= LIMIT, "aggregate intake publication budget exceeded")
        entries.append(row)
    result = qual.seal(INDEX, {
        "source_spec_sha256": source_pin,
        "workflow_plan_sha256": files["plan"]["sha256"],
        "report_sha256": files["report"]["sha256"],
        "scope": files["history"]["payload"]["scope"],
        "entries": entries,
        "aggregate_canonical_member_bytes": total,
        "source_transport_inspections_declared_at_derivation": True,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })
    qual.require(total + len(qual.canonical(result)) <= LIMIT, "intake index and members exceed publication budget")
    return result


def _derive(spec, pin, load_verified, joint_spec, load_change, *, retained_index=None, retained_pin=None):
    """Compose the inspected native loader without retaining all transports."""
    p = open_spec(spec, pin)
    _joint_spec(p, joint_spec)
    qual.require(callable(load_verified) and callable(load_change), "invalid intake loaders")
    qual.require((retained_index is None) == (retained_pin is None),
                 "retained intake header and pin must be supplied together")
    expected_entries = None
    if retained_index is not None:
        _, _, expected_entries = index_header(retained_index, retained_pin, spec, pin)
        workflow.check_member("source_spec", spec, expected_entries)
        if joint_spec is not None:
            # This selected metadata is available before source reads.
            workflow.check_member("joint_spec", joint_spec, expected_entries)
    collector = _Collector(p, load_verified, expected_entries)
    result = history._assemble(p["snapshot_index_sha256s"], collector.load,
                               anchor=p["expected_checkpoint"])
    inputs = collector.finish(result)
    if joint_spec is not None:
        collector.add("joint_spec", joint_spec)
    # Check all transport history and independent prefix evidence before
    # opening optional native change metadata.
    cached_changes = {}
    for i, cp in enumerate(p["native_change_sha256s"], 1):
        if cp is None:
            continue
        key = p["snapshot_index_sha256s"][i - 1], p["snapshot_index_sha256s"][i]
        value = cached_changes.get(key)
        # Repeated occurrences of a selected source still read and
        # authenticate the explicitly supplied artifact. Never ignore a
        # substituted duplicate file merely because its pin was seen.
        supplied = load_change(i - 1, cp)
        qual.open_envelope(supplied, bundle.CHANGE, cp)
        if value is not None:
            structure._same(supplied, value, "repeated intake native change differs")
        else:
            cached_changes[key] = supplied
        collector.add(_role("native_change", i), supplied)
        # Associate wrapper and nested native report before any later
        # optional source is read. Exact matrix checks occur at build.
        comparison._header(
            inputs[_role("sensitivity", i)], inputs[_role("sensitivity", i)]["sha256"],
            supplied, cp, inputs[_role("snapshot", i)], p["snapshot_index_sha256s"][i - 1],
            inputs[_role("snapshot", i + 1)], p["snapshot_index_sha256s"][i])
    frozen = _make_plan(p, inputs)
    fp = plan.open_plan(frozen, frozen["sha256"])
    plan.preflight(fp, inputs)
    sequence = [(inputs[_role("sensitivity", i)], sp)
                for i, sp in enumerate(fp["sensitivity_sha256s"], 1)]
    # The same cross-snapshot and recurring-side invariants used at
    # dossier build are checked before intake publication.
    workflow.sequence.inspect(result, result["sha256"], sequence,
                              expected_checkpoint=p["expected_checkpoint"])
    report = _report(p, pin, frozen, inputs)
    files = {"source_spec": spec, "plan": frozen, "report": report, **inputs}
    if expected_entries is not None:
        workflow.check_member("plan", frozen, expected_entries)
        workflow.check_member("report", report, expected_entries)
    result = _index(p, pin, files)
    if retained_index is not None:
        structure._same(result, retained_index, "intake derivation differs from retained index")
    return result, files


def derive(spec, pin, snapshots, *, joint_spec=None, native_changes=None,
           retained_index=None, retained_pin=None):
    """Public in-memory adapter over native detached transport triples."""
    p = open_spec(spec, pin)
    pins, loader = history._memory_loader(snapshots)
    structure._same(pins, p["snapshot_index_sha256s"], "intake supplied snapshot sequence differs")
    if native_changes is None:
        native_changes = {}
    roles = {i for i, cp in enumerate(p["native_change_sha256s"]) if cp is not None}
    qual.require(isinstance(native_changes, dict) and set(native_changes) == roles and
                 all(type(i) is int for i in native_changes), "intake native change position roster differs")
    return _derive(spec, pin, loader, joint_spec, lambda position, cp: native_changes[position],
                   retained_index=retained_index, retained_pin=retained_pin)


def index_header(index, pin, source_spec, source_pin):
    p = open_spec(source_spec, source_pin)
    payload = qual.open_envelope(index, INDEX, pin)
    qual.fields(payload, ("source_spec_sha256", "workflow_plan_sha256", "report_sha256", "scope",
                          "entries", "aggregate_canonical_member_bytes",
                          "source_transport_inspections_declared_at_derivation",
                          *FALSE_FLAGS, "classification", "limitations"),
                "intake index field roster differs")
    qual.require(payload["source_spec_sha256"] == source_pin, "intake index belongs to different source spec")
    qual.require(payload["scope"] in ("matched", "protected"), "invalid intake scope")
    qual.require(payload["source_transport_inspections_declared_at_derivation"] is True,
                 "intake index omits source inspection declaration")
    for flag in FALSE_FLAGS:
        qual.require(payload[flag] is False, "intake index claims unestablished authority")
    qual.require(payload["classification"] == "restricted_research_metadata", "invalid intake classification")
    structure._same(payload["limitations"], list(LIMITATIONS), "intake index limitations differ")
    schemas = _schemas(p)
    pins = _independent_pins(p, source_pin)
    pins.update(plan=qual.digest(payload["workflow_plan_sha256"]), report=qual.digest(payload["report_sha256"]))
    entries = {}
    total = 0
    for role, row in zip(sorted(schemas), qual.array(payload["entries"], len(schemas), len(schemas))):
        qual.fields(row, ("role", "schema", "native_sha256", "canonical_bytes", "role_bound_sha256"),
                    "intake member entry fields differ")
        qual.require(row["role"] == role and row["schema"] == schemas[role], "intake member role or schema differs")
        rp = qual.digest(row["native_sha256"])
        qual.digest(row["role_bound_sha256"])
        if role in pins:
            qual.require(rp == pins[role], "intake member differs from retained commitment")
        total += qual.integer(row["canonical_bytes"], 1, qual.MAX_JSON)
        qual.require(total <= LIMIT, "aggregate intake member budget exceeded")
        entries[role] = row
    qual.require(qual.integer(payload["aggregate_canonical_member_bytes"], 1, LIMIT) == total,
                 "intake member byte denominator differs")
    qual.require(total + len(qual.canonical(index)) <= LIMIT, "intake index and members exceed publication budget")
    return p, payload, entries


def _plan_header(p, header, entries, frozen):
    fp = plan.open_plan(frozen, header["workflow_plan_sha256"])
    for key in SPEC_FIELDS:
        structure._same(fp[key], p[key], "intake packaged plan differs from frozen source selection")
    qual.require(fp["history_sha256"] == entries["history"]["native_sha256"],
                 "intake packaged plan history commitment differs")
    for i, sp in enumerate(fp["sensitivity_sha256s"], 1):
        qual.require(sp == entries[_role("sensitivity", i)]["native_sha256"],
                     "intake packaged plan sensitivity commitment differs")
    return fp


def _check_change_headers(p, inputs):
    for i, cp in enumerate(p["native_change_sha256s"], 1):
        if cp is not None:
            value = inputs[_role("sensitivity", i)]
            comparison._header(value, value["sha256"], inputs[_role("native_change", i)], cp,
                               inputs[_role("snapshot", i)], p["snapshot_index_sha256s"][i - 1],
                               inputs[_role("snapshot", i + 1)], p["snapshot_index_sha256s"][i])


def inspect(index, pin, source_spec, source_pin, files):
    """Verify the preparation package, without reopening source transports."""
    p, header, entries = index_header(index, pin, source_spec, source_pin)
    qual.require(isinstance(files, dict) and set(files) == set(entries), "intake package member roster differs")
    for role in _member_order(p):
        workflow.check_member(role, files[role], entries)
    structure._same(files["source_spec"], source_spec, "intake packaged source spec differs")
    frozen = files["plan"]
    fp = _plan_header(p, header, entries, frozen)
    inputs = {role: files[role] for role in plan.input_roles(fp)}
    structure._same(frozen, _make_plan(p, inputs), "intake derived plan does not reproduce")
    _joint_spec(p, inputs.get("joint_spec"))
    plan.preflight(fp, inputs)
    _check_change_headers(p, inputs)
    seq = [(inputs[_role("sensitivity", i)], sp) for i, sp in enumerate(fp["sensitivity_sha256s"], 1)]
    workflow.sequence.inspect(inputs["history"], fp["history_sha256"], seq,
                              expected_checkpoint=fp["expected_checkpoint"])
    report = _report(p, source_pin, frozen, inputs)
    structure._same(files["report"], report, "intake report does not reproduce")
    structure._same(index, _index(p, source_pin, files), "intake index does not reproduce")
    return qual.seal(INSPECTION, {
        "source_spec_sha256": source_pin,
        "intake_index_sha256": pin,
        "workflow_plan_sha256": frozen["sha256"],
        "report_sha256": report["sha256"],
        "scope": header["scope"],
        "member_count": len(entries),
        "metadata_preflight_and_history_reconciled": True,
        "source_transports_independently_inspected_in_this_operation": False,
        "optional_native_exact_matrix_checks_completed": False,
        "optional_joint_diagnostics_completed": False,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def build_dossier(index, pin, source_spec, source_pin, files):
    """Use the verified intake as input to the original canonical dossier."""
    inspect(index, pin, source_spec, source_pin, files)
    frozen = files["plan"]
    p = plan.open_plan(frozen, frozen["sha256"])
    return workflow.build(frozen, frozen["sha256"], {role: files[role] for role in plan.input_roles(p)})


def replay(spec, pin, snapshots, expected_index_pin, *, joint_spec=None, native_changes=None,
           retained_index=None):
    """Freshly inspect original detached transports and compare the retained intake pin."""
    expected = qual.digest(expected_index_pin)
    index, files = derive(spec, pin, snapshots, joint_spec=joint_spec, native_changes=native_changes,
                          retained_index=retained_index, retained_pin=expected if retained_index is not None else None)
    return _replay_receipt(index, expected, files)


def _replay_receipt(index, expected_index_pin, files):
    qual.require(index["sha256"] == qual.digest(expected_index_pin), "intake derivation differs from retained index")
    return qual.seal(REPLAY, {
        "intake_index_sha256": expected_index_pin,
        "source_spec_sha256": index["payload"]["source_spec_sha256"],
        "workflow_plan_sha256": files["plan"]["sha256"],
        "scope": index["payload"]["scope"],
        "source_transports_independently_inspected_in_this_operation": True,
        "intake_derivation_reproduced": True,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })
