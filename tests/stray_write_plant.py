"""A feature build that writes a file, to prove the child's write-audit hook can fail.

Not a test module. Imported only by ``tests/isolated_build.py`` for ``--plant=stray``. It stands
in for any hidden on-disk cache: ``rv_proxy`` is called by every build, so the write happens
during ``build_features``, inside the window the hook guards, and then the real computation runs
unchanged.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

import pandas as pd

STRAY_NAME = "volab_stray_cache.txt"


def stray_path() -> Path:
    """Where the plant writes: the child's own temp directory, as a real cache would."""
    return Path(tempfile.gettempdir()) / STRAY_NAME


def writing(original: Callable[..., pd.Series]) -> Callable[..., pd.Series]:
    """``original`` preceded by a stray file write."""

    def rv_proxy_that_writes(returns: pd.Series, *, window: int) -> pd.Series:
        stray_path().write_text("cached")
        return original(returns, window=window)

    return rv_proxy_that_writes
