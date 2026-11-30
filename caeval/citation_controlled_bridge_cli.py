"""Private offline bridge from native controlled citation evidence to applicability review."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_controlled_bridge as bridge
from . import citation_controlled_provenance as provenance
from . import citation_controlled_screening as screening
from . import citation_controlled_handoff as handoff


def _args(p, names):
    for name in names:
        p.add_argument("--"+name, required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="action", required=True)
    for name in ("freeze", "collect", "child-plan", "report", "verify", "provenance-report", "provenance-verify"):
        cmd = subs.add_parser(name)
        _args(cmd, ("native-plan", "native-pin", "out"))
        if name == "freeze":
            _args(cmd, ("spec",))
            continue
        _args(cmd, ("design", "design-pin", "tracepack", "trace-pin"))
        if name == "collect":
            _args(cmd, ("segments",))
            continue
        _args(cmd, ("inventory", "inventory-pin"))
        if name == "child-plan":
            _args(cmd, ("query",))
        if name in ("report", "verify"):
            _args(cmd, ("evidence",))
        if name in ("provenance-report", "provenance-verify"):
            _args(cmd, ("policy", "policy-pin", "source-proof", "execution-proofs"))
        if name in ("verify", "provenance-verify"):
            _args(cmd, ("receipt", "receipt-pin"))
    for name in ("screening-freeze", "screening-child", "screening-report", "screening-verify"):
        cmd = subs.add_parser(name)
        _args(cmd, ("native-plan", "native-pin", "design", "design-pin", "out"))
        if name == "screening-freeze":
            _args(cmd, ("evaluator-spec", "policy-spec"))
            cmd.add_argument("--presentation")
            continue
        _args(cmd, ("screening-design", "screening-pin", "tracepack", "trace-pin",
                    "inventory", "inventory-pin"))
        if name == "screening-child":
            _args(cmd, ("query",))
        else:
            _args(cmd, ("evidence", "attempt-sets"))
        if name == "screening-verify":
            _args(cmd, ("receipt", "receipt-pin"))
    cmd = subs.add_parser("handoff-freeze")
    _args(cmd, ("native-plan", "native-pin", "design", "design-pin", "spec", "out"))
    for name in ("handoff-report", "handoff-verify"):
        cmd = subs.add_parser(name)
        _args(cmd, ("native-package", "package-pin", "design", "design-pin",
                    "handoff-design", "handoff-pin", "inventory", "inventory-pin", "evidence",
                    "bridge-receipt", "bridge-receipt-pin", "native-comparison",
                    "native-comparison-pin", "provenance-proof", "screening-proof", "out"))
        if name == "handoff-verify":
            _args(cmd, ("receipt", "receipt-pin"))
    for name in ("compare-native", "verify-native-comparison"):
        cmd = subs.add_parser(name)
        _args(cmd, ("native-package", "package-pin", "design", "design-pin",
                    "inventory", "inventory-pin", "evidence", "bridge-receipt",
                    "bridge-receipt-pin", "out"))
        if name == "verify-native-comparison":
            _args(cmd, ("receipt", "receipt-pin"))
    return p


def _execute(a):
    action = a.action
    if action in ("handoff-report", "handoff-verify"):
        args = (io.read(a.native_package), a.package_pin, io.read(a.design), a.design_pin,
                io.read(a.handoff_design), a.handoff_pin, io.read(a.inventory), a.inventory_pin,
                io.read(a.evidence), io.read(a.bridge_receipt), a.bridge_receipt_pin,
                io.read(a.native_comparison), a.native_comparison_pin,
                io.read(a.provenance_proof), io.read(a.screening_proof))
        if action == "handoff-report":
            return handoff.report(*args)
        return handoff.verify(*args, io.read(a.receipt), a.receipt_pin)
    if action in ("compare-native", "verify-native-comparison"):
        args = (io.read(a.native_package), a.package_pin, io.read(a.design), a.design_pin,
                io.read(a.inventory), a.inventory_pin, io.read(a.evidence),
                io.read(a.bridge_receipt), a.bridge_receipt_pin)
        if action == "compare-native":
            return bridge.compare_native(*args)
        return bridge.verify_native_comparison(*args, io.read(a.receipt), a.receipt_pin)
    plan = io.read(a.native_plan)
    pin = a.native_pin
    if action == "freeze":
        return bridge.freeze(plan, pin, io.read(a.spec))
    if action == "handoff-freeze":
        return handoff.freeze(plan, pin, io.read(a.design), a.design_pin, io.read(a.spec))
    if action.startswith("screening-"):
        common = (plan, pin, io.read(a.design), a.design_pin)
        if action == "screening-freeze":
            presentation = None if a.presentation is None else io.read(a.presentation)
            if a.presentation is not None:
                qual.require(presentation is not None, "presentation file must contain locked roster")
            return screening.freeze(*common, io.read(a.evaluator_spec), io.read(a.policy_spec), presentation)
        args = (*common, io.read(a.screening_design), a.screening_pin, io.read(a.tracepack),
                a.trace_pin, io.read(a.inventory), a.inventory_pin)
        if action == "screening-child":
            return screening.child_design(*args, a.query)
        args = (*args, io.read(a.evidence), io.read(a.attempt_sets))
        if action == "screening-report":
            return screening.report(*args)
        return screening.verify(*args, io.read(a.receipt), a.receipt_pin)
    args = (plan, pin, io.read(a.design), a.design_pin, io.read(a.tracepack), a.trace_pin)
    if action == "collect":
        return bridge.collect(*args, io.read(a.segments))
    args = (*args, io.read(a.inventory), a.inventory_pin)
    if action == "child-plan":
        return bridge.child_plan(*args, a.query)
    if action in ("provenance-report", "provenance-verify"):
        args = (*args, io.read(a.policy), a.policy_pin, io.read(a.source_proof),
                io.read(a.execution_proofs))
        if action == "provenance-report":
            return provenance.report(*args)
        return provenance.verify(*args, io.read(a.receipt), a.receipt_pin)
    args = (*args, io.read(a.evidence))
    if action == "report":
        return bridge.report(*args)
    if action == "verify":
        return bridge.verify(*args, io.read(a.receipt), a.receipt_pin)
    raise qual.QualificationError("unknown controlled bridge command")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        io.write(a.out, result)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, RuntimeError):
        print("Controlled citation bridge refused; inspect private inputs.", file=sys.stderr)
        return 2
    if a.action == "screening-child":
        metadata = {name+"_sha256": result[name]["sha256"] for name in ("plan", "comparison", "policy")}
        if "presentation" in result:
            metadata["presentation_sha256"] = result["presentation"]["sha256"]
    else:
        metadata = {"schema": result["schema"], "sha256": result["sha256"]}
    print(json.dumps(dict(metadata, research_only=True), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
