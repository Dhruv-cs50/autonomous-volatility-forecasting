"""Build one feature table in a process of its own and print its digest. Run as a script.

The child half of ``tests/test_process_isolation.py``. Nothing here is collected by pytest; it is
executed with ``[sys.executable, "-W", "error", __file__, ...]`` so that each build is the
**first** build in its process and no cross-call state can reach it from an earlier one.

Three details are deliberate.

* **``-W error`` is passed by the parent, not configured here.** ``pyproject.toml``'s
  ``filterwarnings = ["error"]`` is pytest's, and pytest is not running in this process, so
  without the flag a warning in a child would pass silently where the same warning in the suite
  is a failure.
* **This script never calls ``load_panel``.** ``conftest``'s autouse ``_forbid_holdout_unlock``
  does not exist here, so a read in this process would be unpoliced. The parent does the reading,
  under the policing, and hands the panel over as a file.
* **Nothing may be written once the build starts.** The parent gives the child an empty working
  directory, ``TMPDIR`` and ``HOME`` and a short environment allow-list, so nothing a previous
  build left behind can be read. Just before ``build_features`` this script installs an audit hook
  that raises on any write to the file system, so a build that *tries* to leave state behind (a
  cache file in the temp directory, say) fails loudly and names the path.
* **``sys.path`` is derived from ``__file__``** rather than inherited, so the child needs no
  environment from the parent and cannot accidentally import a different ``volab``.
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for entry in (str(ROOT / "src"), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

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


# Audit events that change the file system, as Python names them (``sys.audit`` event table).
REFUSED_EVENTS = frozenset(
    {
        "os.chmod",
        "os.chown",
        "os.link",
        "os.mkdir",
        "os.mkfifo",
        "os.mknod",
        "os.removexattr",
        "os.remove",
        "os.rename",
        "os.rmdir",
        "os.setxattr",
        "os.symlink",
        "os.truncate",
        "os.utime",
        "shutil.copyfile",
        "shutil.copymode",
        "shutil.copystat",
        "shutil.copytree",
        "shutil.move",
        "shutil.rmtree",
        "sqlite3.connect",
    }
)
_WRITING_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def write_refusal(event: str, args: tuple[object, ...]) -> str | None:
    """Why this audit event is a write, or ``None`` if it is allowed. Pure, so it can be tested."""
    if event == "open":
        path, mode, flags = args[0], args[1], args[2]
        if isinstance(path, int):  # an already-open descriptor, not a path being opened
            return None
        by_mode = isinstance(mode, str) and any(letter in mode for letter in "wax+")
        by_flags = isinstance(flags, int) and bool(flags & _WRITING_FLAGS)
        if by_mode or by_flags:
            return f"open for writing: {path!r} (mode {mode!r})"
        return None
    if event in REFUSED_EVENTS:
        named = [str(a) for a in args if isinstance(a, str | bytes | os.PathLike)]
        return f"{event}: {', '.join(named) or repr(args)}"
    return None


def forbid_writes(event: str, args: tuple[object, ...]) -> None:
    reason = write_refusal(event, args)
    if reason is not None:
        raise RuntimeError(f"a feature build must not write to disk, but it tried: {reason}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path, help="pickled panel written by the parent")
    parser.add_argument("cutoff", help="the evaluation cutoff, ISO date")
    parser.add_argument("side", choices=("full", "truncated"), help="which panel to build from")
    parser.add_argument(
        "--plant",
        choices=("none", "memo", "stray"),
        default="none",
        help="install E2's memoised statistic, or a build that writes a stray file",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="report the working directory, temp directory, home and environment, then stop",
    )
    arguments = parser.parse_args(argv)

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

    subject = panel if arguments.side == "full" else truncate(panel, cutoff)
    calendar = get_calendar(load_settings())
    # The first ``gettempdir()`` in a process writes a probe file to see that the directory is
    # writable. Done here so the hook does not refuse the probe, and so the path it names later is
    # the one the build chose.
    tempfile.gettempdir()
    sys.addaudithook(forbid_writes)  # after the panel is read; nothing may be written from here
    table = build_module.build_features(subject, through=cutoff, calendar=calendar)
    print(json.dumps({"rows": len(table), "columns": digest(table)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
