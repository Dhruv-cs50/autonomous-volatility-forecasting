"""The one append every counted or audited JSON-lines ledger in this project goes through (R235),
and the one reader the counted ledgers' counters and the leaderboard share.

No ``volab`` imports, so ``volab.store`` -- the bottom of the import graph -- can use it too.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def append_text(path: Path, text: str) -> None:
    """Append ``text`` (whole newline-terminated lines) and get it onto the disk before returning.

    Creates the parent directory, and the file, if either is missing.

    **If the file does not end in a newline, a newline is written first**, in the same write as
    the new text. A process killed between the ``write`` and the ``fsync`` can leave a final line
    with no terminator, and appending straight after it glues the new record onto the fragment:
    one unparseable line that swallows the record, so a line counter counts two records as one
    and a reader that skips unparseable lines loses both. The separator puts the fragment on a
    line of its own, where :func:`read_records` skips and counts it (as do ``volab.daily``'s run
    and forecast logs; ``volab.agent.ledger`` refuses it by design), and the new record on a line
    of its own.
    The file is only ever appended to: nothing is truncated or rewritten, so the torn bytes stay
    visible to anyone reading the file. An empty file, or one already ending in a newline (the
    ordinary case), gets no separator, so a healthy file receives exactly ``text``.

    ``flush`` then ``fsync``: closing the handle would flush it to the operating system, which
    survives this process dying but not the machine dying, and a line still in a buffer is the
    cheapest way for an append-only record to be missing a line.

    **Not guaranteed:** a torn line is still a line nothing can parse, and its record is lost; the
    fix keeps it from taking the *next* record with it. The tail check is not atomic with the
    write, so two writers racing on one file are not made safe. And ``fsync`` is a request to the
    operating system, not a promise about the hardware: durability against a power cut is not
    claimed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # Binary, so the last byte is read as a byte and "\n" is not translated on the way out.
    with path.open("ab+") as handle:
        end = handle.seek(0, os.SEEK_END)
        separator = b""
        if end > 0:
            handle.seek(end - 1)
            if handle.read(1) != b"\n":
                separator = b"\n"
        handle.write(separator + text.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


def read_records(path: Path) -> tuple[list[tuple[int, dict[str, Any]]], int]:
    """Every line of ``path`` that parses as a JSON object, numbered from 1, and how many did not.

    Blank lines are neither. A non-blank line that is not JSON, or is JSON but not an object, is
    counted in the second value and otherwise skipped: that is what a write torn by a killed
    process leaves (see :func:`append_text`), and raising on it would stop every later read of an
    append-only file nobody may repair. The count is returned so a caller can print it rather
    than shrink silently. An absent file is ``([], 0)`` and is not created.
    """
    if not path.exists():
        return [], 0
    records: list[tuple[int, dict[str, Any]]] = []
    skipped = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            row = None
        if isinstance(row, dict):
            records.append((number, row))
        else:
            skipped += 1
    return records, skipped
