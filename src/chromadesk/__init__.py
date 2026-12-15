__version__ = "0.0.0"

import datetime as dt
import logging
import os

logname = os.environ.get("CHROMADESK_LOG") or dt.date.today().strftime("%Y-%m-%d") + ".log"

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
