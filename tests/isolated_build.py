"""Build one feature table in a process of its own and print its digest. Run as a script.

The child half of ``tests/test_process_isolation.py``. Nothing here is collected by pytest; it is
executed with ``[sys.executable, "-W", "error", __file__, ...]`` so that each build is the
**first** build in its process and no cross-call state can reach it from an earlier one.

Four details are deliberate.

* **``-W error`` is passed by the parent, not configured here.** ``pyproject.toml``'s
  ``filterwarnings = ["error"]`` is pytest's, and pytest is not running in this process, so
  without the flag a warning in a child would pass silently where the same warning in the suite
  is a failure.
* **This script never calls ``load_panel``.** ``conftest``'s autouse ``_forbid_holdout_unlock``
  does not exist here, so a read in this process would be unpoliced. The parent does the reading,
  under the policing, and hands the panel over as a file.
* **Nothing may be written, or started as another program, once the engine is imported.** The
  parent gives the child its own new empty working directory, ``TMPDIR``, ``HOME`` and cache
  directory and an environment with nothing from the parent, so a file a *previous build* wrote
  to those places is not there to be read. Before ``volab`` or ``pandas`` is imported this script
  installs an audit hook that, on a refused event, writes the reason to stderr and ends the
  process with exit code ``EXIT_REFUSED``. It exits rather than raises because a raised error can
  be swallowed by a broad ``except`` in the code under test, which would let a best-effort cache
  pass. Just before ``build_features`` the hook also refuses ``ctypes`` events (refusing them
  earlier breaks the imports).
* **``sys.path`` is derived from ``__file__``** rather than inherited, so the child needs no
  environment from the parent and cannot accidentally import a different ``volab``.

**What the hook does not catch.** Reads are allowed, so a read-only cache at a fixed or
package-relative path, seeded by some process that was not hooked, is not seen. Writes made by C
extensions are not seen: measured, ``pyarrow.parquet.write_table`` and ``shelve``/``dbm.ndbm``
produce no audit event. ``os.mkfifo`` and ``os.mknod`` also produced none in this Python. Code that
loads a library through ``ctypes`` before ``build_features`` starts is not seen either.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

# Audit events that change the file system or start another program, as this Python names them.
# Each name was checked by running the operation under a recording hook (``--probe-events`` does it
# again on every test run), except ``os.exec``, ``os.chown``, the ``xattr`` pair and the ``shutil``
# copy/move/remove helpers beyond ``copyfile``, which are taken from Python's audit event table.
REFUSED_EVENTS = frozenset(
    {
        "os.chflags",
        "os.chmod",
        "os.chown",
        "os.exec",
        "os.fork",
        "os.link",
        "os.mkdir",
        "os.posix_spawn",
        "os.remove",
        "os.removexattr",
        "os.rename",
        "os.rmdir",
        "os.setxattr",
        "os.spawn",
        "os.symlink",
        "os.system",
        "os.truncate",
        "os.utime",
        "shutil.copyfile",
        "shutil.copymode",
        "shutil.copystat",
        "shutil.copytree",
        "shutil.move",
        "shutil.rmtree",
        "sqlite3.connect",
        "subprocess.Popen",
    }
)
_WRITING_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

# Exit code of a child the hook ended. Distinct from 1, which is an ordinary Python failure.
EXIT_REFUSED = 86

# ``recorded``: when a list, a refusal is appended to it instead of ending the process (the probe).
# ``late``: set just before ``build_features``; ``ctypes`` events are refused from then on.
STATE: dict[str, object] = {"recorded": None, "late": False}


def write_refusal(event: str, args: tuple[object, ...], *, late: bool = False) -> str | None:
    """Why this audit event is refused, or ``None`` if it is allowed. Pure, so it can be tested."""
    if event == "open":
        path, mode, flags = args[0], args[1], args[2]
        if isinstance(path, int):  # an already-open descriptor, not a path being opened
            return None
        by_mode = isinstance(mode, str) and any(letter in mode for letter in "wax+")
        by_flags = isinstance(flags, int) and bool(flags & _WRITING_FLAGS)
        if by_mode or by_flags:
            return f"open for writing: {path!r} (mode {mode!r})"
        return None
    if event in REFUSED_EVENTS or (late and event.startswith("ctypes.")):
        named = [str(a) for a in args if isinstance(a, str | bytes | os.PathLike)]
        return f"{event}: {', '.join(named) or repr(args)}"
    return None


def forbid_writes(event: str, args: tuple[object, ...]) -> None:
    """The audit hook: say why on stderr and end the process, so no ``except`` can swallow it."""
    reason = write_refusal(event, args, late=bool(STATE["late"]))
    if reason is None:
        return
    recorded = STATE["recorded"]
    if isinstance(recorded, list):
        recorded.append(reason)
        return
    os.write(2, f"a feature build must not write to disk, but it tried: {reason}\n".encode())
    os._exit(EXIT_REFUSED)


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for entry in (str(ROOT / "src"), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

if __name__ == "__main__":
    # The first ``gettempdir()`` in a process writes a probe file to see that the directory is
    # writable. Done first so the hook does not refuse the probe, and so the path it names later
    # is the one the build chose. Then the hook goes in before the engine is imported.
    tempfile.gettempdir()
    sys.addaudithook(forbid_writes)

import pandas as pd  # noqa: E402

import volab.features.build as build_module  # noqa: E402
from volab.config import load_settings  # noqa: E402
from volab.identity import canonical_bytes  # noqa: E402
from volab.panel import truncate  # noqa: E402
from volab.sessions import get_calendar  # noqa: E402


def digest(frame: pd.DataFrame) -> dict[str, str]:
    """One sha256 per column over the same canonical bytes the suite compares with.

    Hashed rather than returned whole because this crosses a process boundary as text, and
    hashed with *the comparator's own* canonicaliser so that a digest mismatch means exactly
    what ``assert_byte_identical`` would have meant. A second reduction written for the pipe
    would be free to disagree with the one the rest of the suite uses.
    """
    return {
        str(column): hashlib.sha256(canonical_bytes(frame[column])).hexdigest()
        for column in frame.columns
    }


def probe_events() -> dict[str, bool]:
    """Run real operations in the working directory; say whether the hook refuses each.

    The refusal function sees the events Python really emits, so an event name that is misspelled
    in ``REFUSED_EVENTS`` shows up here as ``False`` where the unit tests, which hand-build their
    events, could not tell.
    """
    import ctypes
    import shutil
    import sqlite3
    import subprocess

    true = shutil.which("true")
    if true is None:
        raise SystemExit("the probe needs a 'true' executable on the default PATH")
    STATE["recorded"] = []  # nothing here may end the process, setup included
    with open("source", "w"):  # the later operations need a file to act on
        pass
    operations = {
        "open_w": lambda: open("w.txt", "w").close(),
        "open_a": lambda: open("a.txt", "a").close(),
        "open_x": lambda: open("x.txt", "x").close(),
        "mkdir": lambda: os.mkdir("d"),
        "rmdir": lambda: os.rmdir("d"),
        "rename": lambda: os.rename("a.txt", "b.txt"),
        "replace": lambda: os.replace("b.txt", "c.txt"),
        "unlink": lambda: os.unlink("c.txt"),
        "symlink": lambda: os.symlink("source", "s"),
        "link": lambda: os.link("source", "h"),
        "truncate": lambda: os.truncate("source", 0),
        "chmod": lambda: os.chmod("source", 0o600),
        "utime": lambda: os.utime("source"),
        "copyfile": lambda: shutil.copyfile("source", "copy"),
        "sqlite3": lambda: sqlite3.connect("db").close(),
        "subprocess": lambda: subprocess.run([true], check=False),
        "system": lambda: os.system(true),
        "posix_spawn": lambda: os.posix_spawn(true, [true], {}),
        "fork": lambda: os.waitpid(pid, 0) if (pid := os.fork()) else os._exit(0),
        "ctypes": lambda: ctypes.CDLL(None),  # dlopen(NULL): the program itself, on any Unix
    }
    if hasattr(os, "chflags"):  # BSD and macOS only
        operations["chflags"] = lambda: os.chflags("source", 0)
    report: dict[str, bool] = {}
    for name, operation in operations.items():
        recorded: list[str] = []
        STATE["recorded"], STATE["late"] = recorded, name == "ctypes"
        try:
            operation()
        except OSError:
            pass
        finally:
            STATE["recorded"], STATE["late"] = [], False
        report[name] = bool(recorded)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path, help="pickled panel written by the parent")
    parser.add_argument("cutoff", help="the evaluation cutoff, ISO date")
    parser.add_argument("side", choices=("full", "truncated"), help="which panel to build from")
    parser.add_argument(
        "--plant",
        choices=("none", "memo", "stray", "swallowed"),
        default="none",
        help="install E2's memoised statistic, or a build that writes a stray file (swallowed: "
        "inside a broad except that hides any error)",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="report the working directory, temp directory, home and environment, then stop",
    )
    parser.add_argument(
        "--probe-events",
        action="store_true",
        help="run real file-system and process operations and report which the hook would refuse",
    )
    arguments = parser.parse_args(argv)

    if arguments.probe_events:
        print(json.dumps(probe_events()))
        return 0

    if arguments.probe:
        print(
            json.dumps(
                {
                    "cwd": os.path.realpath(os.getcwd()),
                    "tmp": os.path.realpath(tempfile.gettempdir()),
                    "home": os.path.realpath(os.path.expanduser("~")),
                    "environment": dict(os.environ),
                }
            )
        )
        return 0

    cutoff = dt.date.fromisoformat(arguments.cutoff)
    panel = pd.read_pickle(arguments.panel)

    if arguments.plant == "memo":
        import memo_plant

        memo_plant.reset()
        build_module.rv_proxy = memo_plant.memoised_rv_proxy

    if arguments.plant == "stray":
        import stray_write_plant

        build_module.rv_proxy = stray_write_plant.writing(build_module.rv_proxy)

    if arguments.plant == "swallowed":
        import stray_write_plant

        build_module.rv_proxy = stray_write_plant.writing(build_module.rv_proxy, swallow=True)

    subject = panel if arguments.side == "full" else truncate(panel, cutoff)
    calendar = get_calendar(load_settings())
    STATE["late"] = True  # from here ``ctypes`` is refused too
    table = build_module.build_features(subject, through=cutoff, calendar=calendar)
    print(json.dumps({"rows": len(table), "columns": digest(table)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
