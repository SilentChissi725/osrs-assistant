"""The price log on disk.

Prices/hour/2026-12/31T14.parquet   one file for each hour, written one time
Prices/hour/2026-12.parquet         all hours of a finished month
Prices/latest/...                   the same, for the newest single trades
Prices/items/2026-12-31.json        the item list, a new file only if it changed

A price that is in the log is never changed. To join a month, the new file is written and compared
first. Only then the small files go away.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

HOUR = 3600
COLUMNS = {
    "hour": {"item": "INTEGER", "high": "DOUBLE", "high_volume": "BIGINT", "low": "DOUBLE", "low_volume": "BIGINT"},
    "latest": {"item": "INTEGER", "high": "BIGINT", "high_time": "BIGINT", "low": "BIGINT", "low_time": "BIGINT"},
}
# Before 30 September 2026, prices came from RuneLite users only. The volumes of the two sources differ.
SOURCE = "jagex"


class StoreError(Exception):
    pass


def month_of(start: int) -> str:
    return datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m")


def month_hours(month: str) -> range:
    first = datetime.strptime(month, "%Y-%m").replace(tzinfo=timezone.utc)
    after = first.replace(year=first.year + first.month // 12, month=first.month % 12 + 1)
    return range(int(first.timestamp()), int(after.timestamp()), HOUR)


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        for name in (*COLUMNS, "items"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        for rest in folder.rglob("*.tmp"):
            rest.unlink()
        # No database file: the data is in the Parquet files only.
        self.db = duckdb.connect(":memory:")
        self.db.execute("SET threads = 2; SET memory_limit = '1GB'")

    def _hour_file(self, table: str, start: int) -> Path:
        time = datetime.fromtimestamp(start, timezone.utc)
        return self.folder / table / time.strftime("%Y-%m") / time.strftime("%dT%H.parquet")

    def _month_file(self, table: str, month: str) -> Path:
        return self.folder / table / f"{month}.parquet"

    def has(self, table: str, start: int) -> bool:
        return self._hour_file(table, start).exists() or self._month_file(table, month_of(start)).exists()

    def hours(self, table: str) -> set[int]:
        """All hours that are in the log."""
        found: set[int] = set()
        for path in (self.folder / table).glob("*/*.parquet"):
            time = datetime.strptime(f"{path.parent.name}-{path.stem}", "%Y-%m-%dT%H")
            found.add(int(time.replace(tzinfo=timezone.utc).timestamp()))
        for path in (self.folder / table).glob("*.parquet"):
            found.update(r[0] for r in self.db.execute("SELECT DISTINCT hour FROM read_parquet(?)", [str(path)]).fetchall())
        return found

    def add(self, table: str, start: int, rows: list[tuple]) -> bool:
        """Writes one hour. An hour that is there stays as it is."""
        if start % HOUR:
            raise StoreError("not the start of an hour")
        if self.has(table, start):
            return False
        if not rows:
            raise StoreError("an hour without prices")
        path = self._hour_file(table, start)
        path.parent.mkdir(exist_ok=True)
        # One list for each column is much faster than thousands of single inserts.
        columns = ", ".join(f"unnest(?::{kind}[]) AS {name}" for name, kind in COLUMNS[table].items())
        self.db.execute(f"CREATE OR REPLACE TEMP TABLE new AS SELECT {columns}", [list(c) for c in zip(*rows)])
        self._write(f"SELECT {start}::BIGINT AS hour, *, '{SOURCE}' AS source FROM new ORDER BY item", path)
        return True

    def _write(self, query: str, path: Path) -> None:
        temporary = path.with_suffix(".tmp")
        self.db.execute(f"COPY ({query}) TO '{temporary}' (FORMAT parquet, COMPRESSION zstd)")
        with open(temporary, "rb") as file:
            os.fsync(file.fileno())
        temporary.replace(path)

    def join_month(self, table: str, month: str, complete: bool) -> bool:
        """Puts the hours of a finished month in one file. `complete`: do nothing if an hour is absent."""
        target = self._month_file(table, month)
        parts = sorted((self.folder / table / month).glob("*.parquet"))
        if not parts:
            return False
        source = f"read_parquet('{self.folder / table / month}/*.parquet')"
        if not target.exists():
            if complete and len(parts) != len(month_hours(month)):
                return False
            self._write(f"SELECT * FROM {source} ORDER BY item, hour", target)
        # EXCEPT finds each row that is in one place and not in the other.
        different = self.db.execute(
            f"SELECT count(*) FROM (FROM {source} EXCEPT ALL FROM read_parquet('{target}'))"
        ).fetchone()[0]
        counts = self.db.execute(
            f"SELECT (SELECT count(*) FROM {source}), (SELECT count(*) FROM read_parquet('{target}'))"
        ).fetchone()
        if different or counts[0] > counts[1]:
            raise StoreError(f"the file of month {month} is not the same as its hours. The hours stay")
        for part in parts:
            part.unlink()
        (self.folder / table / month).rmdir()
        return True

    def open_months(self, table: str) -> list[str]:
        """Months that still have one file for each hour."""
        return sorted(path.name for path in (self.folder / table).iterdir() if path.is_dir())

    def add_items(self, items: list[dict[str, Any]], day: str) -> bool:
        """Keeps the item list if it is different from the newest one. New and changed items show later in the market function."""
        text = json.dumps(items, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        old = sorted((self.folder / "items").glob("*.json"))
        if old and old[-1].read_text("utf-8") == text:
            return False
        path = self.folder / "items" / f"{day}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(text, "utf-8")
        temporary.replace(path)
        return True

    def write_status(self, status: dict[str, Any]) -> None:
        temporary = self.folder / "status.tmp"
        temporary.write_text(json.dumps(status), "utf-8")
        temporary.replace(self.folder / "status.json")
