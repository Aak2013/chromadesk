"""Test package.

Importing chromadesk opens a log file in append-truncate mode, so point the
tests at their own file in the same directory instead of clobbering today's
real log. Kept next to the package so it is found where logs are looked for.
"""
import os
from pathlib import Path

os.environ.setdefault(
    "CHROMADESK_LOG",
    str(Path(__file__).resolve().parent.parent / "src" / "chromadesk" / "tests.log"),
)