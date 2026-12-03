import argparse
import os
import sys

from .differ import diff_specs
from .loader import SpecError, load_spec
from .model import Severity
from .report import FORMATS


def main(argv=None):
    ap = argparse.ArgumentParser(prog="apidiff", description="Detect breaking changes between two OpenAPI specs.")
    ap.add_argument("old", help="old/baseline spec (.json/.yaml)")
    ap.add_argument("new", help="new/candidate spec (.json/.yaml)")
    ap.add_argument("-f", "--format", choices=FORMATS, default=os.environ.get("APIDIFF_FORMAT", "text"))
    ap.add_argument("--fail-on-breaking", action="store_true",
                    default=os.environ.get("APIDIFF_FAIL_ON_BREAKING", "").lower() == "true",
                    help="exit with code 1 if breaking changes are found")
    ap.add_argument("--only-breaking", action="store_true", help="hide safe/info changes")
    args = ap.parse_args(argv)
    try:
        changes = diff_specs(load_spec(args.old), load_spec(args.new))
    except SpecError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.only_breaking:
        changes = [c for c in changes if c.severity is Severity.BREAKING]
    print(FORMATS[args.format](changes))
    if args.fail_on_breaking and any(c.severity is Severity.BREAKING for c in changes):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
