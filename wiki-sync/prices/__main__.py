"""Start with: python3 -m prices"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from .api import PriceApi
from .log import PriceLog
from .store import Store

FATAL_EXIT = 78  # The same number as in bot/src/supervisor.ts: do not start this program again.


def main() -> int:
    store = Store(Path(os.environ.get("PRICES_FOLDER", "/data/Prices")))
    # The contact goes in a request header. Only plain text on one line is possible there.
    contact = " ".join(os.environ.get("WIKI_CONTACT", "").encode("ascii", "ignore").decode().split())
    if not contact:
        problem = "the field 'Contact for the OSRS Wiki' is empty"
        store.write_status({"checked": int(time.time()), "newest_hour": None, "hours": 0, "missing": 0, "problem": problem})
        print(f"The price log cannot start: {problem}. Edit the container in Unraid and fill it in.", flush=True)
        return FATAL_EXIT
    log = PriceLog(PriceApi(contact, os.environ.get("APP_VERSION") or "dev"), store)
    print(f"{len(log.saved)} hours are in the price log", flush=True)
    log.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
