"""Decides which hours to request, and when."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable

from .api import HOUR, HourNotAvailable, PriceApi, PriceError
from .store import Store, StoreError, month_of

# The source of the prices changed on 30 September 2026. Older hours do not compare with newer hours.
FIRST_HOUR = int(datetime(2026, 10, 1, tzinfo=timezone.utc).timestamp())
PAUSE = 3  # seconds between two requests for old hours
RETRY = 600  # seconds until the next try, if the newest hour is not there
DAY = 86_400
# After this number of old hours in a row that the server does not have, wait one day.
MAX_ABSENT = 3


class PriceLog:
    def __init__(
        self,
        api: PriceApi,
        store: Store,
        first_hour: int = FIRST_HOUR,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = lambda line: print(line, flush=True),
    ) -> None:
        self.api, self.store, self.first_hour = api, store, first_hour
        self.clock, self.sleep, self.say = clock, sleep, say
        self.saved = store.hours("hour")
        self.absent: dict[int, int] = {}  # old hour: number of tries without a result
        self.fill_after = 0.0
        self.items_after = 0.0
        self.problem: str | None = None

    def newest_finished(self) -> int:
        return int(self.clock()) // HOUR * HOUR - HOUR

    def missing(self) -> list[int]:
        """Hours that are not in the log. First the hours that did not fail before, and from those the newest."""
        hours = range(self.first_hour, self.newest_finished() + 1, HOUR)
        return sorted((h for h in hours if h not in self.saved), key=lambda h: (self.absent.get(h, 0), -h))

    def _save_hour(self, start: int) -> None:
        rows = self.api.hour(start)
        if not rows:
            raise HourNotAvailable("the hour has no prices yet")
        self.store.add("hour", start, rows)
        self.saved.add(start)

    def round(self) -> float:
        """Does all work that is due. Gives the number of seconds until the next round."""
        self.problem = None
        try:
            self._current()
            self.report()  # Before the old hours, because those can take hours
            self._fill()
        except PriceError as error:
            self.problem = str(error)
            self.say(f"{error}. Next try in {RETRY // 60} minutes")
        self._join()
        self.report()
        if self.problem or self.newest_finished() not in self.saved:
            return RETRY
        # Some minutes after the hour, because the server needs time to calculate it.
        wait = self.newest_finished() + 2 * HOUR + 300 - self.clock()
        return max(wait, 1)

    def _current(self) -> None:
        now = int(self.clock())
        if now >= self.items_after:
            day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
            if self.store.add_items(self.api.items(), day):
                self.say("The item list is new or has changed")
            self.items_after = now + DAY
        this_hour = now // HOUR * HOUR
        if not self.store.has("latest", this_hour):
            rows = self.api.latest()
            if rows:
                self.store.add("latest", this_hour, rows)
        newest = self.newest_finished()
        if newest not in self.saved:
            try:
                self._save_hour(newest)
            except HourNotAvailable:
                pass  # Normal in the first minutes after the hour. The next round tries again.

    def _fill(self) -> None:
        """Requests old hours, one at a time. Stops when a new hour is due."""
        if self.clock() < self.fill_after:
            return
        newest = self.newest_finished()
        work = [hour for hour in self.missing() if hour != newest]
        if work:
            self.say(f"{len(work)} older hours are not in the log. Now I get them, with a pause between requests")
        absent = done = 0
        for hour in work:
            if self.newest_finished() != newest:
                break
            self.sleep(PAUSE)
            try:
                self._save_hour(hour)
                absent = 0
                done += 1
                if done % 100 == 0:
                    self.say(f"{done} older hours saved")
                    self.report()
            except HourNotAvailable:
                self.absent[hour] = self.absent.get(hour, 0) + 1
                absent += 1
                if absent >= MAX_ABSENT:
                    self.fill_after = self.clock() + DAY
                    self.say("The price server does not give these older hours. Next try in one day")
                    break
        if done:
            self.say(f"Saved {done} older hours. {len(self.missing())} are still absent")

    def _join(self) -> None:
        now_month = month_of(int(self.clock()))
        for table in ("hour", "latest"):
            for month in self.store.open_months(table):
                if month >= now_month:
                    continue
                try:
                    # Nobody can get an old "latest" again, so its month can have gaps.
                    if self.store.join_month(table, month, complete=table == "hour"):
                        self.say(f"{table}: {month} is finished and is now one file")
                except StoreError as error:
                    self.problem = str(error)
                    self.say(str(error))

    def report(self) -> None:
        status: dict[str, Any] = {
            "checked": int(self.clock()),
            "newest_hour": max(self.saved, default=None),
            "hours": len(self.saved),
            "missing": len(self.missing()),
            "problem": self.problem,
        }
        self.store.write_status(status)

    def run(self) -> None:
        while True:
            self.sleep(self.round())
