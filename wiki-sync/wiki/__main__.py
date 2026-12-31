"""Start with: python3 -m wiki"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from contact import FATAL_EXIT, PROBLEM, contact, user_agent

from .api import WikiApi
from .store import Store
from .sync import WikiSync


def main() -> int:
    store = Store(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")))
    who = contact()
    sync = WikiSync(WikiApi(user_agent("weekly wiki copy", who)), store)
    if not who:
        sync.problem = PROBLEM
        sync.report()
        print(f"The wiki copy cannot start: {PROBLEM}. Edit the container in Unraid and fill it in.", flush=True)
        return FATAL_EXIT
    print(f"{store.count()} pages are in the wiki copy", flush=True)
    sync.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
