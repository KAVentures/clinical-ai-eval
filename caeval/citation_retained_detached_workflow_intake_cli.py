"""Private intake of pinned source transports into the integrated dossier.

Source paths are supplied explicitly. All artifact role names are
generated from the frozen source specification. The commands never
open original clinical study inputs or call external providers.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_workflow_intake as intake
from . import citation_retained_detached_workflow as workflow
from . import citation_retained_detached_workflow_plan as plan
from . import citation_retained_study_bundle_cli as native


def _source_flags(command):
    command.add_argument("--source-spec", required=True)
    command.add_argument("--source-spec-pin", required=True)


def _transport_flags(command):
    command.add_argument("--snapshot-dir", action="append", required=True,
                         metavar="PRIVATE_EXPORT_DIR")
    command.add_argument("--native-change", nargs=2, action="append", default=[],
                         metavar=("ADJACENT_PAIR_POSITION", "PRIVATE_CHANGE_RECEIPT"))
    command.add_argument("--joint-spec")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    freeze = sub.add_parser("freeze-source")
    freeze.add_argument("--spec", required=True)
    freeze.add_argument("--out", required=True)
    derive = sub.add_parser("derive")
    _source_flags(derive)
    _transport_flags(derive)
    derive.add_argument("--out-dir", required=True)
    replay = sub.add_parser("replay-source")
    _source_flags(replay)
    _transport_flags(replay)
    replay.add_argument("--intake-index-pin", required=True)
    replay.add_argument("--retained-intake-index", help="optional independently pinned intake index header")
    replay.add_argument("--out", required=True)
    for action in ("inspect-intake", "build-dossier"):
        command = sub.add_parser(action)
        _source_flags(command)
        command.add_argument("--intake-dir", required=True)
        command.add_argument("--intake-index-pin", required=True)
        command.add_argument("--out-dir" if action == "build-dossier" else "--out", required=True)
    return p


def _positions(args, p):
    expected = {i for i, cp in enumerate(p["native_change_sha256s"], 1) if cp is not None}
    values = {}
    rows = qual.array(args.native_change, len(p["native_change_sha256s"]))
    for text, path in rows:
        try:
            position = int(text)
        except (ValueError, TypeError) as exc:
            raise qual.QualificationError("invalid native change position") from exc
        qual.require(str(position) == text and position in expected and position not in values,
                     "unknown or duplicate native change position")
        values[position] = path
    qual.require(set(values) == expected, "intake native change path roster differs")
    return values


def _source_inputs(args, source_spec, source_pin, p, *, retained_index=None):
    paths = qual.array(args.snapshot_dir, len(p["snapshot_index_sha256s"]), len(p["snapshot_index_sha256s"]))
    changes = _positions(args, p)
    qual.require((args.joint_spec is None) == (p["joint_spec_sha256"] is None),
                 "intake joint specification path availability differs")
    computation = None if args.joint_spec is None else private.read_private_file(args.joint_spec)
    intake._joint_spec(p, computation)

    def load(position, pin, validate):
        return native._read_export(paths[position], pin, validate_index=validate)

    def change(position, pin):
        return private.read_private_file(changes[position + 1])

    return intake._derive(source_spec, source_pin, load, computation, change,
                          retained_index=retained_index,
                          retained_pin=args.intake_index_pin if retained_index is not None else None)


def _read_intake(path, pin, source_spec, source_pin):
    header = {}
    check = None

    def roles(index):
        p, payload, entries = intake.index_header(index, pin, source_spec, source_pin)
        header.update(spec=p, payload=payload, entries=entries, order=intake._member_order(p))
        return list(entries)

    def order(index):
        return header["order"]

    def validate(index, role, value):
        nonlocal check
        workflow.check_member(role, value, header["entries"])
        if role == "source_spec":
            workflow.structure._same(value, source_spec, "intake packaged source spec differs")
        elif role == "plan":
            fp = intake._plan_header(header["spec"], header["payload"], header["entries"], value)
            check = plan.Preflight(fp)
        elif role != "report":
            qual.require(check is not None, "intake plan was not validated")
            check.add(role, value)
            if role == "history":
                qual.require(value["payload"]["scope"] == header["payload"]["scope"],
                             "intake history and index scopes differ")
    values = private.read_indexed_directory(path, roles, intake.LIMIT,
                                            order_for_index=order, validate_member=validate)
    check.finish()
    index = values.pop("index")
    return index, values


def _execute(args):
    if args.action == "freeze-source":
        return intake.freeze_spec(private.read_private_file(args.spec))
    pin = qual.digest(args.source_spec_pin)
    if args.action != "derive":
        qual.digest(args.intake_index_pin)
    source_spec = private.read_private_file(args.source_spec)
    p = intake.open_spec(source_spec, pin)
    if args.action in ("derive", "replay-source"):
        retained = None
        if args.action == "replay-source" and args.retained_intake_index is not None:
            retained = private.read_private_file(args.retained_intake_index)
            intake.index_header(retained, args.intake_index_pin, source_spec, pin)
        index, files = _source_inputs(args, source_spec, pin, p, retained_index=retained)
        if args.action == "derive":
            return private.publish_indexed_directory(args.out_dir, files, index, intake.LIMIT)
        return intake._replay_receipt(index, args.intake_index_pin, files)
    index, files = _read_intake(args.intake_dir, args.intake_index_pin, source_spec, pin)
    if args.action == "inspect-intake":
        return intake.inspect(index, args.intake_index_pin, source_spec, pin, files)
    dossier, members = intake.build_dossier(index, args.intake_index_pin, source_spec, pin, files)
    return private.publish_indexed_directory(args.out_dir, members, dossier, workflow.LIMIT)


def main(argv=None):
    args = parser().parse_args(argv)
    directory = args.action in ("derive", "build-dossier")
    try:
        private.check_output_available(args.out_dir if directory else args.out)
        result = _execute(args)
        if not directory:
            private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached research intake refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
