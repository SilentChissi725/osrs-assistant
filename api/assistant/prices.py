"""The newest prices from the price log. This program only reads the files."""

from __future__ import annotations

import json
import re
from pathlib import Path


def simple(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+()]+", " ", name.lower().replace("'", "")).split())


class Prices:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.file: Path | None = None
        self.rows: dict[int, tuple[int | None, int | None]] = {}
        self.items: dict[str, tuple[int, str, int | None]] = {}

    def _load(self) -> bool:
        files = sorted((self.folder / "latest").glob("*/*.parquet"))
        lists = sorted((self.folder / "items").glob("*.json"))
        if not files or not lists:
            return False
        if files[-1] != self.file:
            import duckdb  # It is large, thus only if a player asks for a price.

            with duckdb.connect(":memory:") as db:
                self.rows = {item: (high, low) for item, high, low in db.execute("SELECT item, high, low FROM read_parquet(?)", [str(files[-1])]).fetchall()}
            self.items = {simple(i["name"]): (i["id"], i["name"], i.get("limit")) for i in json.loads(lists[-1].read_text("utf-8")) if i.get("name")}
            self.file = files[-1]
        return True

    def find(self, name: str) -> tuple[str, int | None, int | None, int | None] | None:
        wish = simple(name)
        found = self.items.get(wish) or self.items.get(wish.rstrip("s"))
        if not found:
            words = wish.split()
            fits = [entry for key, entry in self.items.items() if words and all(w in key for w in words)]
            found = min(fits, key=lambda entry: len(entry[1]), default=None)
        if not found:
            return None
        high, low = self.rows.get(found[0], (None, None))
        return found[1], high, low, found[2]

    def exact(self, name: str) -> tuple[int, int] | None:
        """(buy now, sell now), only for the exact name."""
        if not self._load() or not (found := self.items.get(simple(name))):
            return None
        high, low = self.rows.get(found[0], (None, None))
        return (high or low, min(low or high, high or low)) if high or low else None

    def text(self, names: list[str]) -> str:
        if not self._load():
            return "The price log has no prices yet."
        lines = []
        for name in names[:15]:
            found = self.find(name)
            if not found or (found[1] is None and found[2] is None):
                lines.append(f"{name}: not on the Grand Exchange")
                continue
            title, high, low, limit = found
            lines.append(f"{title}: buy now for {high or low:,}, sell now for {low or high:,}" + (f", buy limit {limit:,}" if limit else ""))
        return "\n".join(lines)
