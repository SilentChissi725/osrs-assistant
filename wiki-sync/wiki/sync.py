"""Keeps the wiki copy the same as the wiki. It downloads only pages that are new or changed.

Each check compares the revision number of all pages with our copy. That needs about 75 requests, and
it also finds pages that are deleted or have a new name. A check that stops in the middle continues
later: pages that are saved have the correct revision number.
"""

from __future__ import annotations

import gzip
import json
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterator

from search.index import FORMAT, build

from .api import GROUP, WikiApi, WikiProblem
from .store import Page, Store

HOUR = 3600
# Thursday 05:00 UTC. The game update is on Wednesday, so the editors have time to change the pages.
CHECK_DAY, CHECK_HOUR = 3, 5
SAMPLE = 200


def next_check(after: float) -> float:
    start = datetime.fromtimestamp(after, timezone.utc)
    due = start.replace(hour=CHECK_HOUR, minute=0, second=0, microsecond=0) + timedelta((CHECK_DAY - start.weekday()) % 7)
    return (due if due > start else due + timedelta(7)).timestamp()


def groups(items: list[Any], size: int) -> Iterator[list[Any]]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


class WikiSync:
    def __init__(
        self,
        api: WikiApi,
        store: Store,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = lambda line: print(line, flush=True),
    ) -> None:
        self.api, self.store, self.clock, self.sleep, self.say = api, store, clock, sleep, say
        self.work: dict[str, Any] | None = None  # what the status shows during a check
        self.problem: str | None = None

    # The copy of the owner's earlier bot

    def _read_start_copy(self) -> Iterator[Page]:
        for path in sorted((self.store.folder / "start-copy" / "raw").glob("*.json.gz")):
            try:
                page = json.loads(gzip.decompress(path.read_bytes()))
                if page["wikitext"]:
                    yield int(page["page_id"]), str(page["title"]), int(page["revid"]), page.get("touched"), str(page["wikitext"])
            except (OSError, EOFError, ValueError, KeyError, TypeError):
                continue  # The check downloads this page again.

    def use_start_copy(self) -> None:
        if self.store.fact("start_copy") or self.store.count():
            return
        part: list[Page] = []
        for page in self._read_start_copy():
            part.append(page)
            if len(part) == 1000:
                self.store.save(part)
                part = []
        self.store.save(part)
        self.store.set_fact("start_copy", "read")
        if self.store.count():
            self.say(f"Read {self.store.count()} pages from the start copy")

    def _test_start_copy(self, same: list[int]) -> None:
        """Compares random pages with the wiki. If the copy is not exact, start again without it."""
        if self.store.fact("start_copy") != "read" or not same:
            return
        ids = random.sample(same, min(SAMPLE, len(same)))
        wrong = tested = 0
        revisions = self.store.revisions()
        for group in groups(ids, GROUP):
            for id, _title, revision, _changed, text in self.api.texts(group):
                if revision == revisions[id][0]:
                    tested += 1
                    wrong += text.strip() != (self.store.text(id) or "").strip()
        if wrong:
            self.say(f"{wrong} of {tested} test pages in the start copy are not exact. The full wiki is downloaded instead")
            self.store.delete(revisions)
            self.store.set_fact("start_copy", "refused")
            raise WikiProblem("the start copy was not exact, thus the full download starts")
        self.say(f"The start copy is good: {tested} random pages are the same as on the wiki")
        self.store.set_fact("start_copy", "good")

    # The check

    def check(self) -> None:
        self.work = {"step": "list", "done": 0, "all": None}
        self.report()
        listed: dict[int, tuple[int, str]] = {}
        for part in self.api.pages():
            listed.update({id: (revision, title) for id, title, revision in part})
        ours = self.store.revisions()
        if not listed or len(listed) < len(ours) * 0.9:
            # Never delete a large part of the copy because of one strange answer.
            raise WikiProblem(f"the wiki listed only {len(listed)} pages, and the copy has {len(ours)}. Nothing was changed")
        self._test_start_copy([id for id, (revision, _) in listed.items() if id in ours and ours[id][0] == revision])

        gone = [id for id in ours if id not in listed]
        renamed = [(id, title) for id, (_, title) in listed.items() if id in ours and ours[id][1] != title]
        work = [id for id, (revision, _) in listed.items() if id not in ours or ours[id][0] != revision]
        self.say(f"The wiki has {len(listed)} pages. New or changed: {len(work)}, new name: {len(renamed)}, deleted: {len(gone)}")
        self.store.delete(gone)
        self.store.rename(renamed)
        self.work = {"step": "pages", "done": 0, "all": len(work)}
        for number, group in enumerate(groups(work, GROUP), 1):
            self.store.save(self.api.texts(group))
            self.work["done"] = min(number * GROUP, len(work))
            self.report()
            if number % 40 == 0:
                self.say(f"{self.work['done']} of {len(work)} pages downloaded")

        if work:
            self.say(f"All {len(work)} pages are downloaded. Now the other names of pages")
        names = self.api.redirects()
        if len(names) < self.store.count("redirects") * 0.9:
            raise WikiProblem(f"the wiki listed only {len(names)} other names. The old ones stay")
        self.store.replace_redirects(names)
        self.store.set_fact("checked", {"time": int(self.clock()), "changed": len(work), "deleted": len(gone)})
        self.say(f"The wiki copy is up to date: {self.store.count()} pages, {len(names)} other names, {self.api.requests} requests")

    def build_search(self) -> None:
        """Makes the search data again if the pages or the program changed."""
        checked = (self.store.fact("checked") or {}).get("time")
        state = [FORMAT, checked]
        target = self.store.folder / "search.db"
        if not checked or (target.exists() and self.store.fact("search") == state):
            return
        self.work = {"step": "search", "done": 0, "all": None}
        self.report()
        facts = build(self.store.folder / "pages.db", target)
        self.store.set_fact("search", state)
        self.say(f"The search is ready: {facts['parts']} parts of {facts['pages']} pages, {facts['seconds']} s")

    def report(self) -> None:
        checked = self.store.fact("checked") or {}
        self.store.write_status({
            "pages": self.store.count(), "checked": checked.get("time"), "changed": checked.get("changed"),
            "work": self.work, "problem": self.problem, "search": (self.store.folder / "search.db").exists(),
        })

    def due(self) -> bool:
        wish = self.store.folder / "update-now"  # The bot makes this file for /wiki update.
        if wish.exists():
            wish.unlink()
            return True
        checked = self.store.fact("checked")
        return not checked or self.clock() >= next_check(checked["time"])

    def run(self) -> None:
        self.use_start_copy()
        self.build_search()
        self.work = None
        self.report()
        while True:
            if self.due() or self.problem:
                self.api.requests = 0
                try:
                    self.problem = None
                    self.check()
                    self.build_search()
                except WikiProblem as error:
                    self.problem = str(error)
                    self.say(f"The check stopped: {error}. Next try in 1 hour")
                self.work = None
                self.report()
                if self.problem:
                    self.sleep(HOUR)
                    continue
            self.sleep(60)
