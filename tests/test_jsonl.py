"""The one append every JSON-lines ledger goes through (R235)."""

from __future__ import annotations

import json
from pathlib import Path

from volab.jsonl import append_text, read_records


def test_an_append_after_a_torn_final_line_starts_a_line_of_its_own(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    path.write_bytes(b'{"n": 1}\n{"n": 2, "tor')

    append_text(path, '{"n": 3}\n')

    assert path.read_bytes() == b'{"n": 1}\n{"n": 2, "tor\n{"n": 3}\n'
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[-1]) == {"n": 3}


def test_a_healthy_or_empty_file_gets_no_separator(tmp_path: Path) -> None:
    path = tmp_path / "data" / "ledger.jsonl"
    append_text(path, "a\n")
    append_text(path, "b\n")
    assert path.read_bytes() == b"a\nb\n"


def test_read_records_keeps_objects_with_their_line_numbers_and_counts_the_rest(
    tmp_path: Path,
) -> None:
    path = tmp_path / "ledger.jsonl"
    path.write_text('{"n": 1}\n\n{"n": 2, "tor\n[1]\n   \n{"n": 3}\n', encoding="utf-8")

    assert read_records(path) == ([(1, {"n": 1}), (6, {"n": 3})], 2)


def test_read_records_on_an_absent_file_is_empty_and_creates_nothing(tmp_path: Path) -> None:
    assert read_records(tmp_path / "absent.jsonl") == ([], 0)
    assert list(tmp_path.iterdir()) == []
