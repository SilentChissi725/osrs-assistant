"""The wiki copy: Wiki/pages.db. Only this program writes to it."""

from __future__ import annotations

import json
import sqlite3
import zlib
from pathlib import Path
from typing import Any, Iterable

TABLES = """
CREATE TABLE IF NOT EXISTS pages (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, revision INTEGER NOT NULL, changed TEXT, text BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS redirects (name TEXT PRIMARY KEY, title TEXT NOT NULL, heading TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
"""

Page = tuple[int, str, int, str | None, str]


class Store:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.db = sqlite3.connect(folder / "pages.db", isolation_level=None)
        if self.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("the wiki copy is damaged. Delete Wiki/pages.db, then it downloads the wiki again")
        # No WAL: the folder can be on an Unraid user share (risk R7).
        self.db.executescript("PRAGMA journal_mode = DELETE; PRAGMA synchronous = FULL;" + TABLES)

    def _all_or_nothing(self, steps: Iterable[tuple[str, Any]]) -> None:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for command, rows in steps:
                self.db.executemany(command, rows)
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def save(self, pages: Iterable[Page]) -> None:
        rows = [(id, title, revision, changed, zlib.compress(text.encode())) for id, title, revision, changed, text in pages]
        self._all_or_nothing([("INSERT OR REPLACE INTO pages VALUES (?, ?, ?, ?, ?)", rows)])

    def text(self, id: int) -> str | None:
        row = self.db.execute("SELECT text FROM pages WHERE id = ?", (id,)).fetchone()
        return zlib.decompress(row[0]).decode() if row else None

    def revisions(self) -> dict[int, tuple[int, str]]:
        return {id: (revision, title) for id, revision, title in self.db.execute("SELECT id, revision, title FROM pages")}

    def count(self, table: str = "pages") -> int:
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def rename(self, titles: Iterable[tuple[int, str]]) -> None:
        self._all_or_nothing([("UPDATE pages SET title = ? WHERE id = ?", [(title, id) for id, title in titles])])

    def delete(self, ids: Iterable[int]) -> None:
        self._all_or_nothing([("DELETE FROM pages WHERE id = ?", [(id,) for id in ids])])

    def replace_redirects(self, rows: list[tuple[str, str, str | None]]) -> None:
        self._all_or_nothing([
            ("DELETE FROM redirects WHERE ?", [(1,)]),
            ("INSERT OR REPLACE INTO redirects VALUES (?, ?, ?)", rows),
        ])

    def fact(self, name: str) -> Any:
        row = self.db.execute("SELECT value FROM facts WHERE name = ?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_fact(self, name: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO facts VALUES (?, ?)", (name, json.dumps(value)))

    def write_status(self, status: dict[str, Any]) -> None:
        temporary = self.folder / "status.tmp"
        temporary.write_text(json.dumps(status), "utf-8")
        temporary.replace(self.folder / "status.json")
