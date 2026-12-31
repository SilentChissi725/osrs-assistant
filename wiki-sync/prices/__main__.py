"""Start with: python3 -m prices"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from contact import FATAL_EXIT, PROBLEM, contact

from .api import PriceApi
from .log import PriceLog
from .store import Store


def main() -> int:
    store = Store(Path(os.environ.get("PRICES_FOLDER", "/data/Prices")))
    who = contact()
    if not who:
        store.write_status({"checked": int(time.time()), "newest_hour": None, "hours": 0, "missing": 0, "problem": PROBLEM})
        print(f"The price log cannot start: {PROBLEM}. Edit the container in Unraid and fill it in.", flush=True)
        return FATAL_EXIT
    log = PriceLog(PriceApi(who, os.environ.get("APP_VERSION") or "dev"), store)
    print(f"{len(log.saved)} hours are in the price log", flush=True)
    log.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
