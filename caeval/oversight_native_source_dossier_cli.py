"""Independent offline replay of a restricted native source evidence dossier.

No workspace or native session is needed. The custodian supplies all
independently retained pins, and a private read-only source evidence file.
This command does not open external clinical source text, verify a
digital signature, or establish clinical validity.
"""
import argparse
from pathlib import Path
import sys

from . import oversight_native_source_dossier as source
from . import oversight_replay_io as io
from . import oversight_institution_cli as local


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--package",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    for field in ("package-sha256","study","binding-sha256","roster-sha256","ledger-dossier-sha256","head"):
        p.add_argument("--"+field,type=local._digest_arg,required=True)
    args=p.parse_args(argv)
    try:
        # Exact private file reader and exclusive private output writer
        # are reused from the original replay workbench.
        package=io.read(args.package,max_bytes=source.MAX_BYTES+1)
        result=source.verify(package,args.package_sha256,expected_study=args.study,
            expected_binding=args.binding_sha256,expected_roster=args.roster_sha256,
            expected_dossier=args.ledger_dossier_sha256,expected_head=args.head)
        io.write(args.output,result)
        print(result["sha256"])
        return 0
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError,
            RecursionError,ArithmeticError):
        print("Restricted native source evidence replay rejected or unavailable; inspect independent pins.",
              file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
