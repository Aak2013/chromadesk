"""Test package. Importing chromadesk opens a log file, so keep it in TEMP."""
import os
import tempfile

os.environ.setdefault(
    "CHROMADESK_LOG", os.path.join(tempfile.gettempdir(), "chromadesk-tests.log")
)
