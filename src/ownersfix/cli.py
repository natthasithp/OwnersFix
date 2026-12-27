"""ownersfix check: exit 0 = may go in, 1 = refused, 2 = cannot judge, 3 = a person has to look. Only 0 is a yes."""
import argparse
import json
import sys

from . import __version__
from .config import Config
from .guard import UNSURE, Finding, Verdict, check


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ownersfix", description=__doc__)
    ap.add_argument("--version", action="version", version="ownersfix " + __version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="judge everything HEAD changed since it left BASE")
    c.add_argument("--repo", default=".")
    c.add_argument("--base", default="origin/main", help="the branch the fix would go into (default origin/main)")
    c.add_argument("--head", default="HEAD", help="the fix (default HEAD; then nothing may be left uncommitted)")
    c.add_argument("--config", help="settings file; without it ownersfix.toml of the base commit")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        cfg = None
        if a.config:
            with open(a.config, "rb") as fh:
                cfg = Config.load(fh.read())
        v = check(a.repo, a.base, a.head, cfg)
    except Exception as e:                                  # noqa: BLE001 - any doubt or crash is a refusal
        v = Verdict((Finding(UNSURE, "", "%s: %s" % (type(e).__name__, e)),))
    if a.json:
        print(json.dumps(v.as_dict(), indent=1))
    else:
        for f in v.findings:
            print("%-12s %s%s" % (f.kind.upper(), f.path + ": " if f.path else "", f.reason))
        print("ownersfix: %s (%d file(s), %s..%s)" % (v.status.upper(), len(v.files), v.base[:9], v.head[:9]))
    sys.stdout.flush()
    return v.exit_code


def entry():
    """a crash on the way out (a closed pipe, a full disk) must not end with 0 either"""
    code = 2
    try:
        code = main()
    except SystemExit as e:                                 # argparse: --help and --version = 0, a wrong option = 2
        code = e.code if isinstance(e.code, int) else 2
    except BaseException as e:                              # noqa: BLE001
        code = 2
        print("ownersfix: CANNOT JUDGE (%s)" % type(e).__name__, file=sys.stderr)
    sys.exit(code)


if __name__ == "__main__":      # `python -m ownersfix.cli` must judge too: doing nothing would end with 0, a yes
    entry()
