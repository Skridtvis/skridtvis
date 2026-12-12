# SPDX-License-Identifier: Apache-2.0
"""The command line of the package: `python3 -m skridtvis verdict | conn | card`, and `--version`.

Every import is inside the command that uses it, so `--help`, `--version` and a library folder that is not set never
cost an import of the heavy modules. Exit codes: 0 done (for `verdict`: ok), 1 for `verdict` a model with an error,
3 for `verdict` an incomplete check, 2 the command failed or refused its input.
"""
import sys

USAGE = """usage: skridtvis <command> ...

  skridtvis verdict MODEL.ldr [--json] [--release DIR] [--schema 1]
        check a model file: exit 0 ok, 1 not ok, 3 incomplete, 2 the command failed or refused its input
  skridtvis conn release OUT_DIR [--version V]      cut a connection release
  skridtvis conn release --check DIR                check a release
  skridtvis conn points|graph|calibrate ...         the connector data of a part, a model, a folder
  skridtvis card PART                               a part's connectors in plain words
  skridtvis --version                               the package's version

Set SKRIDTVIS_LDRAW (the LDraw parts library folder) and SKRIDTVIS_SHADOW (the LDCad shadow library folder) first; see the
README."""


def _version():
    from . import __version__
    return __version__


def _fail(msg):
    print(f"skridtvis: error: {msg}", file=sys.stderr)
    return 2


def _verdict(argv):
    from . import verdict
    return verdict.main(argv)


def _libraries():
    """Both library folders set and real, or a RuntimeError saying what to set (exit 2)."""
    from . import conn, ldraw
    ldraw.check_library()
    conn.check_shadow()


def _conn(argv):
    if not (argv and argv[0] == "release" and "--check" in argv) and not (not argv or argv[0] in ("-h", "--help")):
        _libraries()       # a release check reads the release folder only; every other conn command reads both
    if argv and argv[0] == "release":
        from . import conn_release
        return conn_release.main(argv[1:])
    from . import conn
    return conn.main(argv)


def _card(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="skridtvis card", description="a part's connectors in plain words")
    ap.add_argument("part", help="an LDraw part id, for example 3001")
    args = ap.parse_args(argv)
    _libraries()
    from . import joint
    try:
        for line in joint.card(args.part):
            print(line)
    except (joint.JoinError, ValueError, OSError, RuntimeError) as e:
        return _fail(str(e))
    return 0


COMMANDS = {"verdict": _verdict, "conn": _conn, "card": _card}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE, file=sys.stdout if argv else sys.stderr)
        return 0 if argv else 2
    if argv[0] in ("--version", "-V", "version"):
        print(f"skridtvis {_version()}")
        return 0
    cmd = COMMANDS.get(argv[0])
    if cmd is None:
        return _fail(f"unknown command {argv[0]!r}; the commands are {', '.join(COMMANDS)}")
    try:
        return cmd(argv[1:])
    except RuntimeError as e:     # a library folder that is not set says what to do
        return _fail(str(e))
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as e:        # the command failed (2); 1 is kept for "the model has an error"
        return _fail(f"internal error: {type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
