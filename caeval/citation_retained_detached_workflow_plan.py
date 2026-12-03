"""Frozen operator plan for the integrated detached research workflow.

The plan names independently retained metadata commitments, never file
paths, patient identifiers, provider credentials or clinical decisions.
A selected analysis cannot silently disappear from the published dossier.
Repeated snapshots retain explicit positions; no occurrence is counted
as a new independent clinical encounter.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_detached_history as history
from . import citation_retained_detached_joint_diagnostic as joint
from . import citation_retained_detached_native_revision_comparison as comparison
from . import citation_retained_detached_revision_sensitivity as sensitivity
from . import citation_retained_detached_sensitivity_history as sequence
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_history_structure as history_structure
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as export

SCHEMA = "citation-retained-detached-workflow-plan/1"
LIMIT = 192 * 1024 * 1024
MAX_JOINT_NODES = joint.MAX_TOTAL_ENUMERATION_NODES
FIELDS = ("history_sha256", "snapshot_index_sha256s", "sensitivity_sha256s",
          "native_change_sha256s", "joint_spec_sha256", "expected_checkpoint")
BOUNDARY = (
    "metadata_only", "original_scientific_replay_required",
)
FALSE_FLAGS = (
    "clinical_validation", "decision_grade", "deployment_authorized",
    "actual_provider_execution_verified", "chronological_order_independently_verified",
    "qualification_and_external_pooled", "latest_reference_selected_as_truth",
)


def _position_role(kind, position):
    qual.require(kind in ("snapshot", "sensitivity", "native_change",
                          "sensitivity_structure", "joint", "native_comparison"),
                 "unknown workflow role kind")
    qual.integer(position, 1, history.MAX_SNAPSHOTS)
    return "{}_{:02d}".format(kind, position)


def freeze(spec):
    qual.fields(spec, FIELDS, "detached workflow plan field roster differs")
    indexes = history._pins(spec["snapshot_index_sha256s"])
    qual.require(len(indexes) >= 2, "detached workflow requires at least two snapshots")
    count = len(indexes) - 1
    sensitivities = [qual.digest(x) for x in qual.array(spec["sensitivity_sha256s"], count, count)]
    changes = [None if x is None else qual.digest(x)
               for x in qual.array(spec["native_change_sha256s"], count, count)]
    # A repeated ordered pair may not refer to different sensitivity
    # receipts. A native comparison is either selected at every occurrence
    # of that pair with the same pin, or omitted at every occurrence.
    seen = {}
    for i, pin in enumerate(sensitivities):
        key = indexes[i], indexes[i + 1]
        value = pin, changes[i]
        if key in seen:
            qual.require(seen[key] == value, "repeated workflow pair has different selected commitments")
        seen[key] = value
    joint_pin = spec["joint_spec_sha256"]
    if joint_pin is not None:
        qual.digest(joint_pin)
    return qual.seal(SCHEMA, {
        "history_sha256": qual.digest(spec["history_sha256"]),
        "snapshot_index_sha256s": indexes,
        "sensitivity_sha256s": sensitivities,
        "native_change_sha256s": changes,
        "joint_spec_sha256": joint_pin,
        "expected_checkpoint": history._anchor(spec["expected_checkpoint"], len(indexes)),
        **{flag: True for flag in BOUNDARY},
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
    })


def open_plan(plan, pin):
    p = qual.open_envelope(plan, SCHEMA, pin)
    qual.fields(p, (*FIELDS, *BOUNDARY, *FALSE_FLAGS, "classification"),
                "detached workflow plan receipt fields differ")
    want = freeze({key: p[key] for key in FIELDS})
    structure._same(plan, want, "detached workflow plan does not reproduce")
    return p


def input_roles(p):
    """Return canonical generated role -> (schema, independent pin)."""
    roles = {"history": (history.REPORT, p["history_sha256"])}
    for i, pin in enumerate(p["snapshot_index_sha256s"], 1):
        roles[_position_role("snapshot", i)] = (export.INDEX, pin)
    for i, pin in enumerate(p["sensitivity_sha256s"], 1):
        roles[_position_role("sensitivity", i)] = (sensitivity.SCHEMA, pin)
    for i, pin in enumerate(p["native_change_sha256s"], 1):
        if pin is not None:
            roles[_position_role("native_change", i)] = (bundle.CHANGE, pin)
    if p["joint_spec_sha256"] is not None:
        roles["joint_spec"] = (joint.SPEC, p["joint_spec_sha256"])
    return roles


def output_roles(p):
    """Every selected analysis has a mandatory deterministic output role."""
    roles = {"history_structure": history_structure.SCHEMA,
             "sensitivity_history": sequence.SCHEMA}
    for i, pin in enumerate(p["sensitivity_sha256s"], 1):
        roles[_position_role("sensitivity_structure", i)] = structure.SCHEMA
        if p["joint_spec_sha256"] is not None:
            roles[_position_role("joint", i)] = joint.SCHEMA
        if p["native_change_sha256s"][i - 1] is not None:
            roles[_position_role("native_comparison", i)] = comparison.SCHEMA
    return roles


def pair_positions(p):
    """Return first-occurrence positions for ordered snapshot pairs."""
    first = {}
    positions = []
    indexes = p["snapshot_index_sha256s"]
    for i, key in enumerate(zip(indexes, indexes[1:]), 1):
        positions.append(first.setdefault(key, i))
    return positions


def input_order(p):
    # First check all frozen snapshot commitments, then the joint
    # resource specification, then individual scientific receipts.
    # No path is taken from an untrusted receipt.
    roles = input_roles(p)
    order = ["history"]
    order.extend(_position_role("snapshot", i)
                 for i in range(1, len(p["snapshot_index_sha256s"]) + 1))
    if "joint_spec" in roles:
        order.append("joint_spec")
    for i in range(1, len(p["sensitivity_sha256s"]) + 1):
        order.append(_position_role("sensitivity", i))
        role = _position_role("native_change", i)
        if role in roles:
            order.append(role)
    qual.require(set(order) == set(roles), "workflow input order roster differs")
    return order


class Preflight:
    """Stateful, ordered metadata check reusable by descriptor-bound IO.

    Each member is authenticated and associated before later members are
    opened. This is metadata validation, not scientific replay. The
    original native transport and raw input directory are never read.
    """
    def __init__(self, p):
        self.p = p
        self.roles = input_roles(p)
        self.order = input_order(p)
        self.position = 0
        self.values = {}
        self.total = 0
        self.history = None

    def add(self, role, value):
        qual.require(self.position < len(self.order) and role == self.order[self.position],
                     "workflow input is out of declared order")
        schema, pin = self.roles[role]
        payload = qual.open_envelope(value, schema, pin)
        self.total += len(qual.canonical(value))
        qual.require(self.total <= LIMIT, "aggregate workflow input budget exceeded")
        if role == "history":
            self._history(value, pin, payload)
        elif role.startswith("snapshot_"):
            self._snapshot(role, value, pin, payload)
        elif role == "joint_spec":
            self._joint(value, pin)
        elif role.startswith("sensitivity_"):
            self._sensitivity(role, value, pin)
        elif role.startswith("native_change_"):
            self._change(role, payload)
        else:
            raise qual.QualificationError("unknown workflow input role")
        self.values[role] = value
        self.position += 1

    def _history(self, value, pin, payload):
        history_structure.inspect(value, pin, expected_checkpoint=self.p["expected_checkpoint"])
        structure._same(payload["index_sha256s"], self.p["snapshot_index_sha256s"],
                        "workflow history index sequence differs from plan")
        self.history = payload

    def _snapshot(self, role, value, pin, payload):
        i = int(role.rsplit("_", 1)[1])
        checkpoint = self.history["checkpoints"][i - 1]["payload"]
        p, entries = export._index_header(value, pin)
        for key in ("scope", "input_manifest_sha256", "prepared_sha256"):
            qual.require(p[key] == self.history[key], "workflow index belongs to different frozen study")
        qual.require(entries["pre_reference_lock"]["native_sha256"] ==
                     self.history["pre_reference_lock_sha256"], "workflow index lock differs")
        for key in ("reference_attachment_sha256", "study_result_sha256"):
            qual.require(p[key] == checkpoint[key], "workflow index differs from retained checkpoint")
        if i > 1:
            previous = self.values[_position_role("snapshot", i - 1)]
            from . import citation_retained_detached_pair as pair
            pair.preflight_indexes(previous, self.p["snapshot_index_sha256s"][i - 2], value, pin)

    def _joint(self, value, pin):
        p = joint._spec(value, pin)
        distinct_pairs = len(set(pair_positions(self.p)))
        qual.require(p["total_enumeration_nodes"] * distinct_pairs <= MAX_JOINT_NODES,
                     "workflow total joint enumeration budget exceeded")

    def _sensitivity(self, role, value, pin):
        i = int(role.rsplit("_", 1)[1])
        payload = structure._header(value, pin, {
            "previous_index_sha256": self.p["snapshot_index_sha256s"][i - 1],
            "current_index_sha256": self.p["snapshot_index_sha256s"][i],
        })
        checkpoints = self.history["checkpoints"]
        sequence._link(payload, self.history, checkpoints[i]["payload"], checkpoints[i - 1]["payload"])

    def _change(self, role, payload):
        i = int(role.rsplit("_", 1)[1])
        for key in ("scope", "input_manifest_sha256", "prepared_sha256"):
            qual.require(payload[key] == self.history[key], "workflow native change belongs to different study")
        a = self.values[_position_role("snapshot", i)]["payload"]
        b = self.values[_position_role("snapshot", i + 1)]["payload"]
        qual.require(payload["previous_result_sha256"] == a["study_result_sha256"] and
                     payload["current_result_sha256"] == b["study_result_sha256"],
                     "workflow native change result commitments differ")
        for flag in ("previous_reference_superseded", "current_reference_selected_as_truth",
                     "clinical_validation", "decision_grade", "deployment_authorized"):
            qual.require(payload[flag] is False, "workflow native change claims unestablished authority")

    def finish(self):
        qual.require(self.position == len(self.order), "workflow input roster incomplete")
        return self.values


def preflight(p, inputs):
    qual.require(isinstance(inputs, dict) and set(inputs) == set(input_roles(p)),
                 "workflow input role roster differs")
    check = Preflight(p)
    for role in check.order:
        check.add(role, inputs[role])
    return check.finish()
