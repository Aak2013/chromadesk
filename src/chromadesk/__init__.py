__version__ = "0.0.0"

import datetime as dt
import logging
import os
from pathlib import Path

# The log belongs next to the package, not wherever the shell happens to be.
_DEFAULT_LOG = Path(__file__).resolve().parent / (dt.date.today().strftime("%Y-%m-%d") + ".log")
logname = os.environ.get("CHROMADESK_LOG") or str(_DEFAULT_LOG)

logging.basicConfig(
    filename=logname,
    filemode="w",
    encoding="utf-8",
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("chromadesk")

log.info("initialized chromadesk")